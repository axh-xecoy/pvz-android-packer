#!/usr/bin/env python3
"""Build an experimental same-width relocation of a pinned Winlator runtime.

Never installs, never modifies source archives, and never enables an app ID.
Only run the candidate after the app has created its private alias and the
runtime has passed independent boot and graphics tests. No arbitrary inputs.
"""
import argparse
from collections import Counter
import copy
import hashlib
import io
from itertools import zip_longest
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

OLD = '/data/data/com.winlator/files/rootfs'
ENCODINGS = ('ascii', 'utf-16le', 'utf-16be')
PINNED = {
    'rootfs.tzst': 'aeea2938cc63b0708cb2da999b5a0e3915229b6ab4eac13de061c87f34ffc1dc',
    'rootfs_patches.tzst': '49ab7a5158ef7ccff5ae96dfd539df48483454ed11c0d6788a4f95e0104c864a',
    'container_pattern.tzst': '8ae3a4fee33e86da26826395650bb07c6f49ce94629ea4b9442bc633b6b8ca33',
    'box64/box64-0.4.4.tzst': 'e1a34fed50bb38ef7fbf51ad5e5b9a76ec4c8178f9cfb4b9f6def0497f2f446c',
    'graphics_driver/gladio-1.1.tzst': '925a492ca58d4670271aabe6c6aaeef0df1e22932955025afb3fe23f26442ac3',
    'graphics_driver/vortek-2.1.tzst': '505e5089371d8698184a3722d8672628b8ef1aa0a201efa6bf1f8d6163cc08cf',
    'graphics_driver/turnip-26.2.0.tzst': '1e5bd643d64b450960ea3208cc96599a4de577f178e9ba0843b1c37083ce50d2',
    'graphics_driver/virgl-23.1.9.tzst': '614b1edc8e47c57b2cbb2d96f9c7ab5f5b1a89038de618a58b2faf9c64380e09',
}


def alias_for(package):
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+', package):
        raise ValueError('invalid Android application ID')
    data_path = f'/data/data/{package}/'
    room = len(OLD) - len(data_path)
    if not 1 <= room <= 255 or package == 'com.winlator':
        raise ValueError('experimental alias needs at least one byte and a non-legacy application ID')
    # Leave Android's actual files/, caches and database directories unchanged.
    return data_path + 'r' + '_' * (room - 1)


def digest(path):
    sha = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            sha.update(chunk)
    return sha.hexdigest()


def patch_bytes(data, alias):
    counts = Counter()
    spans = []
    for encoding in ENCODINGS:
        old = OLD.encode(encoding)
        new = alias.encode(encoding)
        if len(old) != len(new):
            raise ValueError('relocation must preserve byte width')
        # The component following the root or the terminating NUL must be present;
        # do not alter unrelated strings like /files/rootfs-backup.
        pattern = re.compile(re.escape(old) + rb'(?=' + re.escape('/'.encode(encoding)) + b'|' + re.escape('\0'.encode(encoding)) + b'|$)')
        for match in pattern.finditer(data):
            spans.append((match.start(), match.end(), new, encoding))
    if not spans:
        return data, counts
    patched = bytearray(data)
    writes = {}
    seen_edits = set()
    for start, end, prefix, encoding in sorted(spans):
        edits = tuple((i, new) for i, new in enumerate(prefix, start) if new != data[i])
        # A UTF-16 literal and its byte-shifted opposite-endian match can
        # denote the same changes. Permit that, but never conflicting writes.
        for i, new in enumerate(prefix, start):
            if i in writes and writes[i] != new:
                raise ValueError('conflicting embedded path encodings')
            writes[i] = new
        if edits not in seen_edits:
            counts[encoding] += 1
            seen_edits.add(edits)
    for i, new in writes.items():
        patched[i] = new
    return bytes(patched), counts


def repack(source, staged, alias, zstd, work):
    # Retain archive member order and metadata. Never extract files or links.
    original_tar, updated_tar = work / 'original.tar', work / 'updated.tar'
    subprocess.run([zstd, '-qdf', str(source), '-o', str(original_tar)], check=True)
    changed = []
    with tarfile.open(original_tar, 'r:') as src, tarfile.open(updated_tar, 'w', format=tarfile.PAX_FORMAT) as dst:
        for original in src:
            entry = copy.copy(original)
            entry.pax_headers = original.pax_headers.copy()
            if entry.isfile():
                with src.extractfile(original) as f:
                    data = f.read()
                replacement, counts = patch_bytes(data, alias)
                if counts:
                    changed.append({'member': entry.name, 'counts': dict(counts),
                                    'before': hashlib.sha256(data).hexdigest(),
                                    'after': hashlib.sha256(replacement).hexdigest()})
                dst.addfile(entry, io.BytesIO(replacement))
            else:
                if entry.issym() and (entry.linkname == OLD or entry.linkname.startswith(OLD + '/')):
                    entry.linkname = alias + entry.linkname[len(OLD):]
                    entry.pax_headers.pop('linkpath', None)
                    changed.append({'member': entry.name, 'linkBefore': original.linkname, 'linkAfter': entry.linkname})
                dst.addfile(entry)
    if not changed:
        raise ValueError(f'no changes for pinned archive {source}')
    subprocess.run([zstd, '-q', '-3', '-f', str(updated_tar), '-o', str(staged)], check=True)
    return changed


def stage(assets, output, package, zstd):
    alias = alias_for(package)
    if output.exists() or output.resolve().is_relative_to(assets.resolve()):
        raise ValueError('output must be a new directory outside the source assets')
    for path, expected in PINNED.items():
        current = digest(assets / path)
        if current != expected:
            raise ValueError(f'unsupported runtime input at {path}: {current}')
    rows = []
    with tempfile.TemporaryDirectory(prefix='runtime-relocation-', dir=output.parent) as tmp:
        work = Path(tmp)
        candidate = work / 'candidate'
        candidate.mkdir()
        out_assets = candidate / 'assets'
        out_assets.mkdir()
        # Produce all other standard assets as byte-for-byte copies. A packer
        # must never merge these with the default archive versions.
        shutil.copytree(assets, out_assets, dirs_exist_ok=True, ignore=lambda d, names: [n for n in names if (Path(d) / n).relative_to(assets).as_posix() in PINNED])
        for path, expected in PINNED.items():
            staged = out_assets / path
            staged.parent.mkdir(parents=True, exist_ok=True)
            changes = repack(assets / path, staged, alias, zstd, work)
            rows.append({'asset': path, 'sourceSha256': expected, 'outputSha256': digest(staged), 'changes': changes})
        report = {'schemaVersion': 1, 'status': 'unverified-runtime-candidate', 'applicationId': package,
                  'scope': 'Android primary user with /data/data alias', 'legacyRuntimeRoot': OLD,
                  'expectedRuntimeAlias': alias, 'aliasTargetRelative': 'files/rootfs', 'archives': rows}
        (candidate / 'relocation.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        if output.exists():
            raise ValueError('output path created by another process')
        candidate.rename(output)
    return len(rows), alias


def verify_candidate(assets, output, package, zstd):
    """Prove the asset tree differs only by the pinned relocation transformation."""
    alias = alias_for(package)
    relocated = output / 'assets'

    def file_map(root):
        result = {}
        for p in root.rglob('*'):
            if p.is_symlink() or getattr(p.lstat(), 'st_file_attributes', 0) & 0x400:
                raise ValueError(f'unexpected link in runtime asset tree: {p}')
            if p.is_file():
                result[p.relative_to(root).as_posix()] = p
            elif not p.is_dir():
                raise ValueError(f'unexpected runtime asset type: {p}')
        return result

    old_files, new_files = file_map(assets), file_map(relocated)
    if not PINNED.keys() <= old_files.keys() or old_files.keys() != new_files.keys():
        raise ValueError('candidate has missing or unexpected runtime assets')
    members = 0
    with tempfile.TemporaryDirectory(prefix='runtime-verify-') as tmp:
        old_tar, new_tar = Path(tmp) / 'old.tar', Path(tmp) / 'new.tar'
        for path in sorted(old_files):
            before, after = old_files[path], new_files[path]
            original_digest = digest(before)
            if path not in PINNED:
                if original_digest != digest(after):
                    raise ValueError(f'non-relocated asset changed: {path}')
                continue
            if original_digest != PINNED[path]:
                raise ValueError(f'unpinned original changed: {path}')
            for source, dest in ((before, old_tar), (after, new_tar)):
                subprocess.run([zstd, '-qdf', str(source), '-o', str(dest)], check=True)
            with tarfile.open(old_tar, 'r:') as old, tarfile.open(new_tar, 'r:') as new:
                for a, b in zip_longest(old, new):
                    if a is None or b is None:
                        raise ValueError(f'relocated tar member count differs: {path}')
                    members += 1
                    link = a.linkname
                    if a.issym() and (link == OLD or link.startswith(OLD + '/')):
                        link = alias + link[len(OLD):]
                    fields = ('name', 'type', 'uid', 'gid', 'uname', 'gname', 'mtime', 'size', 'devmajor', 'devminor', 'sparse')
                    pax_a = {k: v for k, v in a.pax_headers.items() if k not in ('path', 'linkpath', 'size', 'uid', 'gid', 'uname', 'gname', 'mtime')}
                    pax_b = {k: v for k, v in b.pax_headers.items() if k not in ('path', 'linkpath', 'size', 'uid', 'gid', 'uname', 'gname', 'mtime')}
                    different = [(k, getattr(a, k), getattr(b, k)) for k in fields if getattr(a, k) != getattr(b, k)]
                    # GNU tar sometimes duplicates file-type bits in mode; tarfile
                    # normalizes them. File type above and chmod bits both must match.
                    if (a.mode & 0o7777) != (b.mode & 0o7777):
                        different.append(('permissions', oct(a.mode), oct(b.mode)))
                    if link != b.linkname:
                        different.append(('linkname', link, b.linkname))
                    if pax_a != pax_b:
                        different.append(('pax', pax_a, pax_b))
                    if different:
                        raise ValueError(f'relocated tar metadata differs: {path}!{a.name}: {different}')
                    if a.isfile():
                        with old.extractfile(a) as aa, new.extractfile(b) as bb:
                            expected, _ = patch_bytes(aa.read(), alias)
                            if expected != bb.read():
                                raise ValueError(f'unexpected relocated member bytes: {path}!{a.name}')
    return len(old_files), members


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assets', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--application-id', required=True)
    parser.add_argument('--zstd', default='zstd')
    parser.add_argument('--verify-existing', action='store_true', help='compare candidate tree and tar members without writing to it')
    args = parser.parse_args()
    try:
        if args.verify_existing:
            assets, members = verify_candidate(args.assets, args.output, args.application_id, args.zstd)
            print(f'Verified {assets} assets and {members} relocated archive members (static only)')
            return
        count, alias = stage(args.assets, args.output, args.application_id, args.zstd)
    except (OSError, ValueError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'stage-runtime-relocation: {exc}\n')
    print(f'Staged {count} archives (NOT runtime-tested): {alias}')


if __name__ == '__main__':
    main()
