#!/usr/bin/env python3
"""Prepare reviewed config templates from pinned Winlator archive members.

Does not patch ELF, modify input archives, or enable an alternate application ID.
Templates use the absolute runtime root, supplied on Android by Context, not an
assumed /data/user/0 path. The resulting ZIP is a build input, not an APK.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile
import zipfile

PREFIX = b'/data/data/com.winlator/files/rootfs'
TOKEN = b'@WINLATOR_ROOTFS@'
LIMIT = 2 * 1024 * 1024
CONFIGS = {
    'rootfs.tzst': {
        'etc/fonts/fonts.conf': 'xml',
        'etc/pulse/client.conf': 'text',
        'usr/share/alsa/alsa.conf': 'text',
        'usr/share/X11/locale/pt_BR.UTF-8/Compose': 'text',
        'usr/share/X11/locale/ru_RU.UTF-8/Compose': 'text',
    },
    'graphics_driver/turnip-26.2.0.tzst': {
        'usr/share/vulkan/icd.d/freedreno_icd.aarch64.json': 'icd',
    },
    'graphics_driver/vortek-2.1.tzst': {
        'usr/share/vulkan/icd.d/vortek_icd.aarch64.json': 'icd',
    },
}


def replace_config(data, kind):
    if len(data) > LIMIT or b'\0' in data or TOKEN in data:
        raise ValueError('not a supported pristine configuration')
    data.decode('utf-8')
    if kind == 'icd':
        doc = json.loads(data)
        path = doc.get('ICD', {}).get('library_path')
        if not isinstance(path, str) or not path.startswith(PREFIX.decode() + '/') or data.count(PREFIX + b'/') != 1:
            raise ValueError('unexpected Vulkan ICD library path')
    if PREFIX + b'/' not in data:
        raise ValueError('original runtime prefix missing')
    return data.replace(PREFIX + b'/', TOKEN + b'/')


def render_config(template, actual_root):
    """Reference renderer; paths are safe unescaped in all reviewed formats."""
    pattern = r'/data/(?:data|user/[0-9]+|user_de/[0-9]+)/[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+/files/rootfs'
    if len(actual_root) > 1024 or not re.fullmatch(pattern, actual_root):
        raise ValueError('expected Android private rootfs directory from Context')
    if TOKEN + b'/' not in template or PREFIX + b'/' in template:
        raise ValueError('invalid tokenized config')
    return template.replace(TOKEN + b'/', actual_root.encode('ascii') + b'/')


def read_configs(archive, wanted, zstd):
    entries = {}
    with subprocess.Popen([zstd, '-qdc', '--', str(archive)], stdout=subprocess.PIPE) as process:
        assert process.stdout is not None
        try:
            with tarfile.open(fileobj=process.stdout, mode='r|') as tar:
                for member in tar:
                    name = member.name.removeprefix('./')
                    if name not in wanted:
                        continue
                    if name in entries or not member.isfile() or member.size > LIMIT:
                        raise ValueError(f'{archive}: unexpected member type/size/duplicate: {name}')
                    with tar.extractfile(member) as stream:
                        data = stream.read(LIMIT + 1)
                    entries[name] = (data, replace_config(data, wanted[name]))
            while process.stdout.read(65536):
                pass
        except BaseException:
            process.kill()
            raise
        if process.wait():
            raise ValueError(f'failed to decompress {archive}')
    if entries.keys() != wanted.keys():
        raise ValueError(f'{archive}: missing configs: {sorted(wanted.keys() - entries.keys())}')
    return entries


def prepare(assets, output, zstd):
    rows, templates = [], {}
    for archive, wanted in sorted(CONFIGS.items()):
        entries = read_configs(assets / archive, wanted, zstd)
        for path, (original, template) in sorted(entries.items()):
            digest = hashlib.sha256(template).hexdigest()
            templates[digest] = template
            rows.append({'archive': archive, 'path': path, 'originalSha256': hashlib.sha256(original).hexdigest(),
                         'templateSha256': digest})
    # Gather and validate all inputs before creating the output. Use fixed ZIP metadata.
    with zipfile.ZipFile(output, 'x') as pack:
        pack.writestr(zipfile.ZipInfo('runtime-configs.json'), json.dumps({'schemaVersion': 1, 'files': rows}, indent=2) + '\n')
        for digest, data in sorted(templates.items()):
            pack.writestr(zipfile.ZipInfo('templates/' + digest), data)
    return len(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('assets', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--zstd', default='zstd')
    a = p.parse_args()
    try:
        count = prepare(a.assets, a.output, a.zstd)
    except (OSError, ValueError, tarfile.TarError) as exc:
        p.exit(1, f'prepare-runtime-configs: {exc}\n')
    print(f'Prepared {count} config templates: {a.output}')


if __name__ == '__main__':
    main()
