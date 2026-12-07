#!/usr/bin/env python3
"""Create an uninstalled exact-length display-string ELF candidate."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct

OLD = b'DualSense BT Speaker\0'
NEW = b'Edge Headphones (BT)\0'
INTERNAL = b'ds5_edge_research_only\0'
BASE_SHA = '0cf398eff1239162a00308c41c99a7f668d22dee89ccf353111ba197e9e6d6d3'


def sha(data): return hashlib.sha256(data).hexdigest()


def checked_candidate(data, expected_sha):
    if expected_sha != BASE_SHA: raise ValueError('Unsupported sender base')
    if sha(data) != expected_sha: raise ValueError('Input ELF hash differs')
    if len(OLD) != len(NEW): raise ValueError('Replacement length differs')
    if len(data) < 64: raise ValueError('Short ELF')
    header = struct.unpack_from('<16sHHIQQQIHHHHHH', data)
    ident = header[0]
    if ident[:6] != b'\x7fELF\x02\x01' or header[2] != 62:
        raise ValueError('Expected little-endian x86-64 ELF')
    shoff, shentsize, shnum, names_index = header[6], header[11], header[12], header[13]
    if shentsize != 64 or shnum == 0 or names_index >= shnum or shoff + shnum * shentsize > len(data):
        raise ValueError('Invalid section table')
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, shoff + n * shentsize) for n in range(shnum)]
    name_section = sections[names_index]
    names_start, names_len = name_section[4], name_section[5]
    if names_start + names_len > len(data): raise ValueError('Invalid section names')
    names = data[names_start:names_start + names_len]
    found = []
    for section in sections:
        index = section[0]
        if index >= len(names): raise ValueError('Invalid section name')
        end = names.find(b'\0', index)
        if end < 0: raise ValueError('Unterminated section name')
        if names[index:end] == b'.rodata': found.append(section)
    if len(found) != 1: raise ValueError('Expected one .rodata')
    ro = found[0]
    if ro[1] != 1 or (ro[2] & 7) != 2 or ro[4] + ro[5] > len(data):
        raise ValueError('Unexpected .rodata type, flags, or bounds')
    if data.count(OLD) != 1 or data.count(INTERNAL) != 1 or NEW in data:
        raise ValueError('Expected unique old and internal strings')
    offset = data.index(OLD)
    if not ro[4] <= offset or offset + len(OLD) > ro[4] + ro[5]:
        raise ValueError('Label outside .rodata')
    result = data[:offset] + NEW + data[offset + len(OLD):]
    if len(result) != len(data) or result.count(INTERNAL) != 1:
        raise ValueError('Unexpected resulting ELF')
    changed = [i for i, (a, b) in enumerate(zip(data, result)) if a != b]
    if not changed or min(changed) < offset or max(changed) >= offset + len(OLD) - 1:
        raise ValueError('Unexpected changed bytes')
    return result, {'input_sha256': sha(data), 'candidate_sha256': sha(result),
                    'old': OLD[:-1].decode(), 'new': NEW[:-1].decode(),
                    'label_offset': offset, 'label_bytes': len(OLD) - 1,
                    'changed_count': len(changed), 'changed_offsets': changed,
                    'section': '.rodata', 'size_unchanged': True}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', required=True, type=Path)
    p.add_argument('--expect-sha', required=True)
    p.add_argument('--output', required=True, type=Path)
    a = p.parse_args()
    candidate, report = checked_candidate(a.input.read_bytes(), a.expect_sha)
    fd = os.open(a.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o700)
    with os.fdopen(fd, 'wb') as out: out.write(candidate)
    print(json.dumps(report, indent=2))


if __name__ == '__main__': main()
