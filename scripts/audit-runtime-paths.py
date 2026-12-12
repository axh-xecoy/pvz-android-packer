#!/usr/bin/env python3
"""Read-only Android package-path audit for an asset tree or an APK.

Requires Python 3.9+ and zstd CLI for .tzst/.tar.zst members. Results are
literal-path evidence, not a claim that a binary can (or cannot) relocate.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import threading
import zipfile


PACKAGE = rb'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+'
PREFIX = (
    rb'/(?:data/(?:data|user/\d+|user_de/\d+)'
    rb'|mnt/expand/[A-Fa-f0-9-]+/(?:user|user_de)/\d+'
    rb'|(?:sdcard|storage/emulated/\d+|storage/self/primary)/Android/(?:data|obb|media))/'
)
PATH_TAIL = rb'(?:/[^\x00-\x20\x7f-\xff\x22\x27<>:;,|\[\]{}]*)?'
PACKAGE_BOUNDARY = rb'(?![A-Za-z0-9_./-])'
PATH_PATTERN = re.compile(PREFIX + b'(' + PACKAGE + b')(?=/|' + PACKAGE_BOUNDARY + b')' + PATH_TAIL)
UTF16_PREFIXES = tuple((enc, re.compile(b'|'.join(re.escape(s.encode(enc)) for s in
                         ('/data/', '/mnt/expand/', '/sdcard/', '/storage/'))))
                       for enc in ('utf-16-le', 'utf-16-be'))
DYNAMIC_TAGS = {1: 'ELF DT_NEEDED', 15: 'ELF DT_RPATH', 29: 'ELF DT_RUNPATH'}


def package_paths(data):
    """Yield offset, app ID and matched path, including UTF-16 literal paths."""
    for match in PATH_PATTERN.finditer(data):
        yield match.start(), match[1].decode('ascii'), match[0].decode('ascii')
    wide_findings = {}
    for encoding, heads in UTF16_PREFIXES:
        step = 1 if encoding.endswith('le') else -1
        # Only try offsets resembling an Android path start, regardless of alignment.
        for match in heads.finditer(data):
            start = match.start()
            pos = start
            chars = bytearray()
            while pos + 1 < len(data):
                lo, hi = data[pos:pos + 2][::step]
                if hi or not 0x21 <= lo <= 0x7E:
                    break
                chars.append(lo)
                pos += 2
            path = PATH_PATTERN.match(chars)
            if path:
                wide_findings[start] = (encoding, path[1].decode('ascii'), path[0].decode('ascii'))
    # Trailing/leading NULs can make the same UTF-16 text match the opposite
    # byte order one byte away. Keep the longest interpretation of that span.
    for offset, (encoding, package, path) in sorted(wide_findings.items()):
        for neighbor in (offset - 1, offset + 1):
            other = wide_findings.get(neighbor)
            if other and other[0] != encoding and other[1] == package and other[2].startswith(path):
                if len(other[2]) > len(path) or neighbor < offset:
                    break
        else:
            yield offset, package, path


def elf_strings(data):
    """Yield (kind, offset, bytes) for ELF interpreter and dynamic path/name tags."""
    if not data.startswith(b'\x7fELF'):
        return
    if len(data) < 16 or data[4] not in (1, 2) or data[5] not in (1, 2):
        raise ValueError('unsupported or incomplete ELF identification')
    is64 = data[4] == 2
    endian = '<' if data[5] == 1 else '>'
    eh = struct.Struct(endian + ('HHIQQQIHHHHHH' if is64 else 'HHIIIIIHHHHHH'))
    ph = struct.Struct(endian + ('IIQQQQQQ' if is64 else 'IIIIIIII'))
    dy = struct.Struct(endian + ('qQ' if is64 else 'iI'))
    header = eh.unpack_from(data, 16)
    phoff, phsize, phnum = header[4], header[8], header[9]
    if phnum == 0xffff:  # PN_XNUM: actual count is sh_info of section header 0.
        section = struct.Struct(endian + ('IIQQQQIIQQ' if is64 else 'IIIIIIIIII'))
        phnum = section.unpack_from(data, header[5])[7]
    if phnum and (phsize < ph.size or phoff + phsize * phnum > len(data)):
        raise ValueError('ELF program headers out of bounds')
    segments = []
    for i in range(phnum):
        fields = ph.unpack_from(data, phoff + i * phsize)
        if is64:
            kind, _, offset, addr, _, size, _, _ = fields
        else:
            kind, offset, addr, _, size, _, _, _ = fields
        if size and offset + size > len(data):
            raise ValueError('ELF segment out of bounds')
        segments.append((kind, offset, addr, size))

    for kind, offset, _, size in segments:
        if kind == 3:  # PT_INTERP
            yield 'ELF PT_INTERP', offset, data[offset:offset + size].split(b'\0', 1)[0]
        if kind != 2:  # PT_DYNAMIC
            continue
        tags = []
        for pos in range(offset, offset + size - dy.size + 1, dy.size):
            tag, value = dy.unpack_from(data, pos)
            if tag == 0:
                break
            tags.append((tag, value))
        wanted = [(DYNAMIC_TAGS[tag], value) for tag, value in tags if tag in DYNAMIC_TAGS]
        if not wanted:
            continue
        tag_values = dict(tags)
        addr, limit = tag_values.get(5), tag_values.get(10)  # DT_STRTAB/DT_STRSZ
        if addr is None or limit is None:
            raise ValueError('ELF dynamic string table missing')
        for segment_type, start, vaddr, size in segments:
            if segment_type == 1 and vaddr <= addr < vaddr + size and addr + limit <= vaddr + size:
                start += addr - vaddr
                break
        else:
            raise ValueError('ELF dynamic string table out of bounds')
        for label, value in wanted:
            begin = start + value
            end = data.find(b'\0', begin, start + limit)
            if value >= limit or end == -1:
                raise ValueError('ELF dynamic string out of bounds')
            yield label, begin, data[begin:end]


def is_text(data):
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return True
    sample = data[:8192]
    return not any(c < 32 and c not in (9, 10, 12, 13) for c in sample)


class Audit:
    def __init__(self, zstd):
        self.zstd = zstd
        self.findings = []
        self.files = 0
        self.archives = 0

    def report(self, label, kind, data, typed=None, base=0):
        for offset, package, path in package_paths(data):
            key = (base + offset, package, path)
            if typed is not None:
                if kind.startswith('ELF '):
                    typed.add(key)
                elif key in typed:
                    continue
            self.findings.append({'file': label, 'kind': kind, 'package': package, 'path': path})

    def file(self, label, source, depth=0):
        if depth > 8:
            raise ValueError(f'{label}: nested archive depth exceeds 8')
        if label.lower().endswith(('.tzst', '.tar.zst')):
            self.zstd_tar(label, source, depth)
        elif label.lower().endswith(('.tar', '.tar.gz', '.tgz', '.tar.xz', '.txz', '.tar.bz2', '.tbz2')):
            self.tar(label, source, depth)
        else:
            self.files += 1
            data = source.read()
            typed = set()
            try:
                for kind, offset, value in elf_strings(data):
                    self.report(label, kind, value, typed, offset)
            except (ValueError, struct.error) as error:
                raise ValueError(f'{label}: {error}') from error
            kind = 'text' if is_text(data) else 'opaque payload'
            self.report(label, kind, data, typed)

    def tar(self, label, source, depth):
        self.archives += 1
        with tarfile.open(fileobj=source, mode='r|*') as archive:
            for member in archive:
                child = f'{label}!{member.name}'
                if member.issym() or member.islnk():
                    self.report(child, 'symlink' if member.issym() else 'hardlink', os.fsencode(member.linkname))
                elif member.isfile():
                    with archive.extractfile(member) as item:
                        self.file(child, item, depth + 1)
            # Consume trailing compression output before waiting for the decompressor.
            while source.read(1024 * 1024):
                pass

    def zstd_tar(self, label, source, depth):
        executable = shutil.which(self.zstd)
        if not executable:
            raise ValueError(f'{label}: zstd CLI not found; install it or pass --zstd')
        errors = []
        with subprocess.Popen([executable, '-dqc'], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            def feed():
                try:
                    with proc.stdin:
                        shutil.copyfileobj(source, proc.stdin, length=1024 * 1024)
                except Exception as error:
                    errors.append(error)

            feeder = threading.Thread(target=feed)
            feeder.start()
            try:
                with proc.stdout:
                    self.tar(label, proc.stdout, depth)
            except BaseException:
                proc.kill()
                raise
            finally:
                feeder.join()
            if proc.wait() or errors:
                raise ValueError(f'{label}: zstd decompression failed' + (f': {errors[0]}' if errors else ''))

    def scan(self, target):
        if target.is_dir():
            for path in sorted(target.rglob('*')):
                label = path.relative_to(target).as_posix()
                if path.is_symlink():
                    self.report(label, 'symlink', os.fsencode(os.readlink(path)))
                elif path.is_file():
                    with path.open('rb') as source:
                        self.file(label, source)
        else:
            self.archives += 1
            with zipfile.ZipFile(target) as apk:
                for member in sorted(apk.infolist(), key=lambda m: m.filename):
                    if member.is_dir():
                        continue
                    with apk.open(member) as source:
                        if (member.external_attr >> 16) & 0o170000 == 0o120000:
                            self.report(member.filename, 'symlink', source.read())
                        else:
                            self.file(member.filename, source)
        # Collapse repeats within a file, but keep distinct ELF contexts.
        self.findings = [dict(zip(('file', 'kind', 'package', 'path'), finding)) for finding in
                         sorted({(f['file'], f['kind'], f['package'], f['path']) for f in self.findings})]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='asset directory or APK')
    parser.add_argument('--zstd', default='zstd', help='zstd CLI executable name or path')
    parser.add_argument('--json', action='store_true', help='emit machine-readable output')
    parser.add_argument('--allow-package', action='append', default=[], metavar='ID',
                        help='allow this exact package when checking --fail-on-foreign; repeatable')
    parser.add_argument('--fail-on-foreign', action='store_true',
                        help='exit 1 if any observed Android package path is not explicitly allowed')
    args = parser.parse_args(argv)
    for package in args.allow_package:
        if re.fullmatch(PACKAGE.decode('ascii'), package) is None:
            parser.error(f'invalid --allow-package value: {package!r}')
    audit = Audit(args.zstd)
    try:
        audit.scan(args.input)
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile, EOFError) as error:
        print(f'audit unsuccessful: {error}', file=sys.stderr)
        return 2
    foreign = sorted({f['package'] for f in audit.findings} - set(args.allow_package))
    if args.json:
        print(json.dumps({'files': audit.files, 'archives': audit.archives, 'foreign_packages': foreign,
                          'findings': audit.findings}, indent=2))
    else:
        for item in audit.findings:
            print('{file}\t{kind}\t{package}\t{path}'.format(**item))
        print(f'{audit.files} files in scope, {audit.archives} archives, {len(audit.findings)} distinct findings',
              file=sys.stderr)
        if args.fail_on_foreign and foreign:
            print('foreign package IDs: ' + ', '.join(foreign), file=sys.stderr)
    return int(args.fail_on_foreign and bool(foreign))


if __name__ == '__main__':
    sys.exit(main())
