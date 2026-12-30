"""Install the DD-WRT extension files into the WireGuard package staging tree."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SLOTS = range(1, 5)
CONFIG = Path('etc/config')
HOOKS = ('startup', 'wanup', 'firewall')
FILES = {CONFIG / ('lvawg.' + suffix) for suffix in (*HOOKS, 'awk', 'webvpn', 'nvramconfig', 'apply')}


def source(name):
    return (HERE / name).read_text(encoding='utf-8')


def webvpn():
    slot = source('slot.html')
    panels = ''.join(slot.replace('@N@', str(i)) for i in SLOTS)
    return (source('panel.html').replace('@SLOTS@', panels) +
            '<script type="text/javascript">\n//<![CDATA[\n' + source('profile.js') + '\n' +
            source('panel.js') + '\n//]]>\n</script>\n')


def nvramconfig():
    # Runtime status is not a writable form field. A missing _conf on POST
    # preserves a stored private key without sending it back to the browser.
    for i in SLOTS:
        for suffix in ('on', 'saved', 'src', 'conf'):
            validator = '"CHOICE" "2" "0" "1"' if suffix in ('on', 'saved') else '"NULL"'
            yield f'"lvawg{i}_{suffix}" "AmneziaWG {i} {suffix}" {validator} "FALSE" "0"\n'


def install(package):
    def put(path, data, mode=0o644):
        dest = package / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data.encode('utf-8'))
        dest.chmod(mode)

    put(CONFIG / 'lvawg.webvpn', webvpn())
    put(CONFIG / 'lvawg.nvramconfig', ''.join(nvramconfig()))
    put(CONFIG / 'lvawg.awk', source('profile.awk'))
    put(CONFIG / 'lvawg.apply', source('apply.sh'), 0o755)
    for event in HOOKS:
        put(CONFIG / ('lvawg.' + event), '#!/bin/sh\nexec /etc/config/lvawg.apply\n', 0o755)


if __name__ == '__main__':
    install(Path(sys.argv[1]))
