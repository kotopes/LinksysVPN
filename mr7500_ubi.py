"""Read the factory layout used by the MR7500 r67173 NAND image."""

import struct
import zlib
from pathlib import Path

FIT_SIZE = 8 << 20
PEB = 128 << 10
PAGE = 2048
LEB = PEB - 2 * PAGE
LAYOUT_VOLUME = 0x7FFFEFFF


def check_crc(record, label):
    crc, = struct.unpack_from('>I', record, len(record) - 4)
    if crc != zlib.crc32(record[:-4]) ^ 0xffffffff:
        raise ValueError(f'Bad UBI CRC: {label}')


def check_layout(table, count):
    for index in range(128):
        record = table[index * 172:(index + 1) * 172]
        check_crc(record, f'volume record {index}')
        reserved, alignment, padding, kind, updating, size = struct.unpack_from('>IIIBBH', record)
        if index > 1:
            if reserved:
                raise ValueError(f'Unexpected volume {index}')
            continue
        name = record[16:16 + size]
        flags = record[144]
        expected = (b'rootfs', count, 0) if index == 0 else (b'rootfs_data', 9, 1)
        if (name, reserved, flags) != expected or (alignment, padding, kind, updating) != (1, 0, 1, 0):
            raise ValueError(f'Unexpected volume layout: {name!r}')


def extract_rootfs(image: Path, destination: Path):
    # Two layout PEBs, a contiguous dynamic rootfs, then one Linksys trailer page.
    blocks, remainder = divmod(image.stat().st_size - FIT_SIZE - PAGE, PEB)
    if remainder or blocks < 3:
        raise ValueError('Invalid MR7500 factory image length')
    table = sequence = None
    with image.open('rb') as src, destination.open('xb') as out:
        src.seek(FIT_SIZE)
        for index in range(blocks):
            block = src.read(PEB)
            ec, vid = block[:64], block[PAGE:PAGE + 64]
            if len(block) != PEB or ec[:5] != b'UBI#\x01' or vid[:6] != b'UBI!\x01\x01':
                raise ValueError(f'Invalid UBI headers at PEB {index}')
            check_crc(ec, f'EC {index}')
            check_crc(vid, f'VID {index}')
            vid_offset, data_offset, seq = struct.unpack_from('>III', ec, 16)
            if sequence is None:
                sequence = seq
            if (vid_offset, data_offset, seq) != (PAGE, 2 * PAGE, sequence):
                raise ValueError(f'Inconsistent geometry or sequence at PEB {index}')
            expected = (LAYOUT_VOLUME, index) if index < 2 else (0, index - 2)
            if struct.unpack_from('>II', vid, 8) != expected:
                raise ValueError(f'Unexpected volume or LEB at PEB {index}')
            data = memoryview(block)[data_offset:]
            if index == 0:
                table = data[:128 * 172]
                check_layout(table, blocks - 2)
            elif index == 1:
                if data[:len(table)] != table:
                    raise ValueError('UBI layout copies differ')
            else:
                if index == 2:
                    remaining, = struct.unpack_from('<Q', data, 40)
                    if data[:4] != b'hsqs' or not (blocks - 3) * LEB < remaining <= (blocks - 2) * LEB:
                        raise ValueError('SquashFS length inconsistent with rootfs volume')
                remaining -= out.write(data[:remaining])
        if remaining:
            raise ValueError('Incomplete SquashFS')
