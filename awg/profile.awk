# Read one profile from stdin. Only awg setconf reads the private output.
# Never turn configuration text into shell commands or pass secrets in argv.
function fail() { bad = 1; exit 1 }
function integer(s, lo, hi) { return s ~ /^[0-9]+$/ && s+0 >= lo && s+0 <= hi }
function trim(s) { sub(/^[ \t]+/, "", s); sub(/[ \t]+$/, "", s); return s }
function ipv4(s,    i, a, v) {
    if (split(s, a, "[.]") != 4) fail()
    for (i = 1; i <= 4; i++) {
        if (!integer(a[i], 0, 255) || a[i] ~ /^0[0-9]/) fail()
        v = v * 256 + a[i]
    }
    return v
}
# BusyBox pow(2, 7) may produce 128.00000000000006, breaking /25 alignment.
function span_for(prefix) { return int(2 ^ (32 - prefix) + 0.5) }
function source(s,    a, first, size) {
    if (split(s, a, "/") != 2 || !integer(a[2], 1, 32)) fail()
    first = ipv4(a[1]); size = span_for(a[2])
    if (first % size || first < 16777216 || first >= 3758096384 || int(first / 16777216) == 127) fail()
    low = first; high = first + size - 1
    if (mode == "source") printf "%.0f %.0f\n", low, high
}
function networks(s, address,    i, n, values, v, a, v6) {
    n = split(s, values, ",")
    for (i = 1; i <= n; i++) {
        v = trim(values[i]); v6 = index(v, ":") > 0
        if (split(v, a, "/") != 2 || !integer(a[2], address, v6 ? 128 : 32)) fail()
        if (!v6) ipv4(a[1])
        else if (a[1] !~ /^[0-9a-fA-F:.]+$/) fail()
        if (address) {
            print v > "addr"
            if (!v6) addr4 = 1
        } else if (!v6 && !routes[v]++) print v > "routes"
    }
}
function finish() {
    if (section == 1 && (!have["address"] || !have["privatekey"])) fail()
    if (section > 1 && (!have["endpoint"] || !have["allowedips"] || !have["publickey"])) fail()
}
BEGIN {
    if (mode == "source") { source(src); exit }
    if (mode == "ingress") source(src)
    mtu = 1420
    interface_keys = " address mtu dns privatekey listenport jc jmin jmax s1 s2 s3 s4 h1 h2 h3 h4 i1 i2 i3 i4 i5 headerprotectionkey contentpaddingaddition rekeyaftertime rekeytimeout rejectaftertime keepalivetimeout maxhandshakeattempts randomtrailers disablecookies "
    peer_keys = " publickey endpoint allowedips presharedkey persistentkeepalive advancedsecurity "
}
# Prefer the most specific directly attached network, never the default gateway.
mode == "ingress" {
    if ($1 ~ /^[0-9.]+\/[0-9]+$/ && $2 == "dev" && / scope link( |$)/ &&
        $3 ~ /^[a-zA-Z0-9_.-]+$/ && $3 !~ /^(lo$|lvawg|wan$)/) {
        split($1, prefix, "/")
        base = ipv4(prefix[1]); span = span_for(prefix[2])
        if (prefix[2]+0 > best && base <= low && base + span > high) {
            best = prefix[2]+0; device = $3
        }
    }
    next
}
{
    sub(/\r$/, ""); size += length($0)+1
    if (size > 4098 || $0 ~ /[^ -~]/) fail()
    sub(/#.*/, ""); line = trim($0)
    if (!length(line)) next
    if (tolower(line) == "[interface]" || tolower(line) == "[peer]") {
        if ((tolower(line) == "[interface]") != (section == 0)) fail()
        finish(); section++; delete have
        print line
        next
    }
    pos = index(line, "=")
    if (!section || pos < 2) fail()
    key = tolower(trim(substr(line, 1, pos-1))); value = trim(substr(line, pos+1))
    if (key !~ /^[a-z0-9]+$/ || !length(value) || !index(section == 1 ? interface_keys : peer_keys, " " key " ")) fail()
    if (have[key]++ && key != "address" && key != "allowedips" && key != "dns") fail()
    if (key == "dns") next
    if (key == "mtu") { if (!integer(value, 1280, 9000)) fail(); mtu = value; next }
    if (key == "address") { networks(value, 1); next }
    if (key == "allowedips") networks(value, 0)
    if (key == "publickey" && peers[value]++) fail()
    if (key == "privatekey" || key == "publickey" || key == "presharedkey") {
        if (length(value) != 44 || value !~ /^[a-zA-Z0-9+\/]+[AEIMQUYcgkosw048]=$/ || value ~ /^A+=$/) fail()
    }
    print line
}
END {
    if (bad) exit 1
    if (mode == "ingress" && device != "") print device
    if (mode == "") {
        if (section < 2 || (src != "" && !addr4)) exit 1
        finish(); print mtu > "mtu"
    }
}
