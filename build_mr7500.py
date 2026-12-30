"""Build a local MR7500 hybrid factory image from DD-WRT r67173, not a webflash file."""

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from awg.install import FILES as AWG_UI
from mr7500_ubi import FIT_SIZE, PAGE, extract_rootfs

BASE_SHA256 = 'b501394b99b3388af32387ef89b765e0b564a5031b209c5b5c6a61358f684a13'
MODULES = Path('lib/modules/6.12.123')
MAX_SIZE = 0x5200000 - (1 << 20)  # Leave the last MiB clear even in the second slot.


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def link_header(path):
    crc = int(output('cksum', path).split()[0])
    return b'.LINKSYS.01000409MR7500         %08X0       K0000000F0246434' % crc


def add_components(root, packages):
    modules = root / MODULES
    dep = modules / 'modules.dep'
    lines = dep.read_text().splitlines()
    # DD-WRT's BusyBox uses flat filenames with transitive dependencies, not depmod.bin.
    deps = {line.split(':')[0].replace('-', '_'): line.replace(':', '').split()
            for line in lines if ':' in line}
    vermagic = output('modinfo', '-F', 'vermagic', modules / 'wireguard.ko')
    for package, name in [('qca-nss', 'ecm'), ('wireguard', 'amneziawg')]:
        src = packages / package / MODULES / (name + '.ko')
        if (output('modinfo', '-F', 'name', src) != name or
                output('modinfo', '-F', 'vermagic', src) != vermagic or
                'AArch64' not in output('readelf', '-h', src)):
            raise ValueError(f'Wrong module or ABI: {src}')
        required = output('modinfo', '-F', 'depends', src).split(',')
        if name == 'ecm' and required != ['qca-nss-drv-ipq60xx']:
            raise ValueError('Expected NSS-only ECM for IPQ6018')
        files = dict.fromkeys(f for lib in required for f in deps[lib.replace('-', '_') + '.ko'])
        for file in files:
            if not (modules / file).is_file():
                raise ValueError(f'Missing dependency: {file}')
        lines.append(f'{src.name}: ' + ' '.join(files))
        shutil.copy2(src, modules / src.name)
    dep.write_text('\n'.join(lines) + '\n')
    awg = Path('usr/bin/awg')
    shutil.copy2(packages / 'wireguard' / awg, root / awg)
    if not os.access(root / awg, os.X_OK) or 'AArch64' not in output('readelf', '-h', root / awg):
        raise ValueError('Expected an executable ARM64 awg')
    for path in AWG_UI:
        if (root / path).exists() or (root / path).is_symlink():
            raise ValueError(f'Refusing to replace existing DD-WRT extension: {path}')
        shutil.copy2(packages / 'wireguard' / path, root / path)


def tree(root):
    result = {}
    for path in root.rglob('*'):
        mode = path.lstat().st_mode
        data = None
        if stat.S_ISLNK(mode):
            data = os.readlink(path)
        elif stat.S_ISREG(mode):
            data = digest(path)
        result[path.relative_to(root)] = (mode, data)
    return result


def unpack(image, work):
    fs = work / 'root.sqfs'
    root = work / 'root'
    extract_rootfs(image, fs)
    subprocess.run(['unsquashfs', '-processors', '6', '-strict-errors', '-no-progress',
                    '-d', root, fs], check=True)
    return root


def build(base, packages, target, work):
    if digest(base) != BASE_SHA256:
        raise ValueError('Not the verified MR7500 r67173 factory-to-ddwrt.img')
    root = unpack(base, work)
    original = tree(root)
    add_components(root, packages)
    fs, ubi = work / 'hybrid.sqfs', work / 'root.ubi'
    subprocess.run(['mksquashfs', root, fs, '-comp', 'xz', '-b', '262144', '-sort', 'tools/sort.txt',
                    '-all-root', '-no-xattrs', '-noappend', '-no-progress', '-processors', '6'], check=True)
    subprocess.run(['tools/qcom/ubinize-image.sh', '--rootfs', fs, ubi, '-p', '128KiB', '-m', '2048'],
                   check=True)
    image = work / 'factory.img'
    with image.open('xb') as dest:
        subprocess.run(['head', '-c', str(FIT_SIZE), base], stdout=dest, check=True)
        with ubi.open('rb') as data:
            shutil.copyfileobj(data, dest)
        dest.write(b'\xff' * (PAGE - 256))
    header = link_header(image)
    with image.open('ab') as dest:
        dest.write(header + bytes(192))
    if len(header) != 64 or image.stat().st_size > MAX_SIZE:
        raise ValueError('Invalid Linksys header or image too large for MR7500')
    subprocess.run(['cmp', '-n', str(FIT_SIZE), base, image], check=True)
    check = work / 'check'
    check.mkdir()
    actual = tree(unpack(image, check))
    # Only compare bytes_used; UBI need not preserve trailing SquashFS padding.
    readback = check / 'root.sqfs'
    subprocess.run(['cmp', '-n', str(readback.stat().st_size), fs, readback], check=True)
    changes = {path for path in original.keys() | actual.keys() if original.get(path) != actual.get(path)}
    expected = {MODULES / 'ecm.ko', MODULES / 'amneziawg.ko', MODULES / 'modules.dep', Path('usr/bin/awg')}
    if changes != expected | AWG_UI:
        raise ValueError(f'Unexpected filesystem changes: {changes}')
    for path in changes:
        if actual[path] != ((root / path).stat().st_mode, digest(root / path)):
            raise ValueError(f'Root filesystem readback mismatch: {path}')
    image.replace(target)
    print(f'{digest(target)}  {target.name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('packages', type=Path)
    parser.add_argument('target', type=Path)
    args = parser.parse_args()
    if args.base.resolve() == args.target.resolve():
        parser.error('Output must not replace the original firmware')
    args.target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.target.parent.resolve()) as tmp:
        build(args.base, args.packages, args.target, Path(tmp))
