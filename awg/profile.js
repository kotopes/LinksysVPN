(function () {
    'use strict';
    const iface = 'Address MTU DNS PrivateKey ListenPort Jc Jmin Jmax S1 S2 S3 S4 H1 H2 H3 H4 I1 I2 I3 I4 I5 HeaderProtectionKey ContentPaddingAddition RekeyAfterTime RekeyTimeout RejectAfterTime KeepaliveTimeout MaxHandshakeAttempts RandomTrailers DisableCookies';
    const peer = 'PublicKey PresharedKey Endpoint AllowedIPs PersistentKeepalive AdvancedSecurity';
    const names = new Map((iface + ' ' + peer).split(' ').map(k => [k.toLowerCase(), k]));
    const number = (s, low, high) => /^\d+$/.test(s) && +s >= low && +s <= high;
    function ip4(s) {
        const p = s.split('.');
        return p.length === 4 && p.every(x => number(x, 0, 255) && String(+x) === x);
    }
    function ip6(s) {
        if (!s.includes(':') || !/^[0-9a-f:.]+$/i.test(s)) return false;
        try { return !!new URL('http://[' + s + ']/').hostname; } catch (_) { return false; }
    }
    function cidr(s, address) {
        const parts = s.trim().split('/');
        const bits = ip4(parts[0]) ? 32 : ip6(parts[0]) ? 128 : 0;
        return bits && parts.length === 2 && number(parts[1], address ? 1 : 0, bits);
    }
    function endpoint(s) {
        const match = /^(\[[^\]]+\]|[^:]+):(\d+)$/.exec(s);
        if (!match || !number(match[2], 1, 65535)) return false;
        const host = match[1];
        if (host.startsWith('[')) return ip6(host.slice(1, -1));
        if (/^[\d.]+$/.test(host)) return ip4(host);
        return host.length <= 253 && host.split('.').every(x => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(x));
    }
    function valid(key, value) {
        if (!value || /[^\x20-\x7e]/.test(value)) return false;
        if (key === 'Address' || key === 'AllowedIPs') return value.split(',').every(v => cidr(v, key === 'Address'));
        if (key === 'Endpoint') return endpoint(value);
        if (['PrivateKey', 'PresharedKey', 'PublicKey'].includes(key)) {
            return /^[a-zA-Z0-9+/]{42}[AEIMQUYcgkosw048]=$/.test(value) && !/^A{43}=$/.test(value);
        }
        if (key === 'MTU') return number(value, 1280, 9000);
        if (/^(ListenPort|Jc|Jmin|Jmax|S[1-4])$/.test(key)) return number(value, 0, 65535);
        if (key === 'PersistentKeepalive') return value === 'off' || number(value, 0, 65535);
        if (/^H[1-4]$/.test(key)) {
            const range = value.split('-');
            return range.length <= 2 && range.every(x => number(x, 0, 4294967295)) &&
                (range.length === 1 || +range[0] <= +range[1]);
        }
        // The installed awg parser validates the version-specific 3.1 options.
        return true;
    }
    window.lvCheckProfile = function (text) {
        const lines = [], peers = new Set();
        let group = '', section, dns = false;
        function complete() {
            if (!group) return;
            const required = group === 'Interface' ? ['PrivateKey', 'Address'] : ['PublicKey', 'Endpoint', 'AllowedIPs'];
            for (const field of required) {
                if (!section[field]) throw new Error('В [' + group + '] отсутствует ' + field + '.');
            }
            if (group === 'Peer') {
                if (peers.has(section.PublicKey)) throw new Error('Повторяется публичный ключ пира.');
                peers.add(section.PublicKey);
            } else if (+section.Jmin > +section.Jmax) throw new Error('Jmin больше Jmax.');
        }
        text.replace(/^\uFEFF/, '').split(/\r\n?|\n/).forEach((raw, i) => {
            const line = raw.split('#', 1)[0].trim();
            if (!line) return;
            const error = msg => { throw new Error('Строка ' + (i + 1) + ': ' + msg); };
            if (/^\[(Interface|Peer)\]$/i.test(line)) {
                complete();
                const first = /^\[Interface\]$/i.test(line);
                if (first !== !group) error('Нужен один [Interface], затем [Peer].');
                group = first ? 'Interface' : 'Peer';
                section = Object.create(null);
                lines.push('[' + group + ']');
                return;
            }
            const pos = line.indexOf('=');
            const key = names.get(line.slice(0, pos).trim().toLowerCase());
            if (!group || pos < 1 || !key || !(group === 'Interface' ? iface : peer).split(' ').includes(key)) {
                error('Недопустимая директива. Команды и управление таблицами не поддерживаются.');
            }
            if (section[key] && !['Address', 'AllowedIPs', 'DNS'].includes(key)) error('Дублируется ' + key + '.');
            const value = line.slice(pos + 1).trim();
            if (!valid(key, value)) error('Проверьте ' + key + '.');
            if (key === 'DNS') dns = true;
            section[key] = value;
            lines.push(key + ' = ' + value);
        });
        complete();
        if (!peers.size) throw new Error('Нужны [Interface] и хотя бы один [Peer].');
        const config = lines.join('\n');
        if (config.length > 4096) throw new Error('После удаления комментариев профиль должен занимать не более 4096 байт.');
        return {config, dns, peers: peers.size};
    };
})();
