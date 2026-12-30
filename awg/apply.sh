#!/bin/sh
# Called by DD-WRT at startup, WAN up and after VPN Apply rebuilds the firewall.
# Keep the profiles out of process arguments, syslog and persistent files.
umask 077
export LC_ALL=C WG_ENDPOINT_RESOLUTION_RETRIES=0
parser=${0%/*}/lvawg.awk
ipv6=0
if [ -r /proc/sys/net/ipv6/conf/all/disable_ipv6 ] && [ "$(cat /proc/sys/net/ipv6/conf/all/disable_ipv6)" = 0 ]; then ipv6=1; fi
state=/tmp/linksysvpn-awg
mkdir -p "$state" || exit 1
cd "$state" || exit 1
mkdir applying 2>/dev/null || exit 0
trap 'rm -f applying/*; rmdir applying' EXIT
trap 'exit 1' HUP INT TERM

status() {
    [ "$(nvram get "${dev}_status")" = "$1" ] || nvram set "${dev}_status=$1"
}

rule() {
    action=$1; chain=$2; table=$3; shift 3
    if [ "$action" = drop ]; then
        iptables -t "$table" -D "$chain" "$@" 2>/dev/null || :
    elif ! iptables -t "$table" -C "$chain" "$@" 2>/dev/null; then
        iptables -t "$table" -I "$chain" "$@"
    fi
}

firewall() {
    rule "$1" POSTROUTING nat -s "$2" -o "$dev" -j MASQUERADE &&
    rule "$1" FORWARD filter -i "$3" -s "$2" -o "$dev" -j ACCEPT &&
    rule "$1" FORWARD filter -i "$dev" -o "$3" -d "$2" -m state --state ESTABLISHED,RELATED -j ACCEPT
}

# Only undo state that this service owns. Deleting the device removes its routes.
stop_slot() {
    [ -f "$dev.owned" ] || return 0
    if [ -s "$dev.policy" ]; then
        read -r oldsrc oldif < "$dev.policy"
        ip -4 rule del pref "$pref" from "$oldsrc" iif "$oldif" table "$tid" 2>/dev/null || :
        ip -4 rule del pref "$localpref" from "$oldsrc" iif "$oldif" table main suppress_prefixlength 0 2>/dev/null || :
        firewall drop "$oldsrc" "$oldif"
    fi
    if [ -d "/sys/class/net/$dev" ]; then ip link del "$dev" || return 1; fi
    rm -f "$dev.policy" "$dev.owned" "$dev.digest"
}

start_slot() {
    modprobe amneziawg || return 1
    ip link add "$dev" type amneziawg || return 1
    : > "$dev.owned"
    awg setconf "$dev" applying/wg 2>/dev/null || return 1
    assigned=0
    while read -r addr; do
        case "$addr" in *:*) [ "$ipv6" = 1 ] || continue;; esac
        ip addr add "$addr" dev "$dev" noprefixroute || return 1
        assigned=1
    done < applying/addr
    [ "$assigned" = 1 ] && ip link set "$dev" mtu "$(cat applying/mtu)" up || return 1
    [ -n "$src" ] || return 0
    reason=routing
    while read -r net; do
        ip -4 route add "$net" dev "$dev" table "$tid" || return 1
    done < applying/routes
    printf '%s %s\n' "$src" "$ingress" > "$dev.policy" || return 1
    # Prefer existing connected/non-default destinations. Router-originated
    # traffic, including the outer UDP transport, never matches this iif.
    firewall add "$src" "$ingress" &&
    ip -4 rule add pref "$localpref" from "$src" iif "$ingress" table main suppress_prefixlength 0 &&
    ip -4 rule add pref "$pref" from "$src" iif "$ingress" table "$tid"
}

apply_slot() {
    if [ "$(nvram get "${dev}_on")" != 1 ]; then
        stop_slot || { status failed; return; }
        [ -z "$(nvram get "${dev}_status")" ] || status off
        return
    fi
    src=$(nvram get "${dev}_src")
    ingress=
    if [ -n "$src" ]; then
        [ -s "applying/$dev.range" ] || { stop_slot; status invalid; return; }
        if [ -f "applying/$dev.overlap" ]; then stop_slot; status conflict; return; fi
        ingress=$(ip -4 route show table main | awk -v mode=ingress -v src="$src" -f "$parser")
        if [ -z "$ingress" ] || [ "$ingress" = "$(nvram get wan_iface)" ]; then
            stop_slot; status routing; return
        fi
    fi
    rm -f applying/addr applying/routes applying/mtu
    if ! (cd applying && nvram get "${dev}_conf" | awk -v src="$src" -f "$parser" > wg) ||
       { [ -n "$src" ] && [ ! -s applying/routes ]; }; then
        stop_slot; status invalid; return
    fi
    # Repeated firewall events must not reset a live tunnel or its handshake.
    fingerprint=$({ cat applying/wg applying/addr applying/mtu; echo "$src $ingress $ipv6"; } | md5sum)
    if [ -d "/sys/class/net/$dev" ] && [ -f "$dev.digest" ] && [ "$(cat "$dev.digest")" = "$fingerprint" ]; then
        if [ -n "$src" ] && ! firewall add "$src" "$ingress"; then status routing; else status up; fi
        return
    fi
    stop_slot || { status failed; return; }
    if [ -d "/sys/class/net/$dev" ] || { [ -n "$src" ] && {
        [ -n "$(ip -4 route show table "$tid" 2>/dev/null)" ] ||
        ip -4 rule show | grep -Eq "^($pref|$localpref):|lookup $tid( |$)";
    }; }; then status conflict; return; fi
    reason=failed
    if start_slot; then
        printf '%s\n' "$fingerprint" > "$dev.digest"
        status up
    else
        stop_slot; status "$reason"
    fi
}

# Validate all selected networks first, so overlapping clients cannot win by order.
for i in 1 2 3 4; do
    dev=lvawg$i
    [ "$(nvram get "${dev}_on")" = 1 ] || continue
    src=$(nvram get "${dev}_src")
    [ -n "$src" ] || continue
    case "$src" in *[!0-9./]*) continue;; esac
    awk -v mode=source -v src="$src" -f "$parser" </dev/null > "applying/$dev.range" || continue
    read -r low high < "applying/$dev.range"
    for previous in applying/*.range; do
        [ "$previous" != "applying/$dev.range" ] && [ -s "$previous" ] || continue
        read -r start end < "$previous"
        if [ "$low" -le "$end" ] && [ "$start" -le "$high" ]; then
            : > "${previous%.range}.overlap"; : > "applying/$dev.overlap"
        fi
    done
done
for i in 1 2 3 4; do
    dev=lvawg$i; tid=$((900+i)); pref=$((20100+i)); localpref=$((20090+i))
    apply_slot
done
