#!/usr/bin/env python3
"""Opt-in ARM64 smoke/upgrade test; only ever installs com.xecoy.pvzhe.

Requires a previously absent test package, unlocked device, and two Debug
fixtures built with the same packId/signing key. Leaves the test install and
logs intact. Never uninstalls, clears data, or accesses com.winlator data.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

APP = 'com.xecoy.pvzhe'
ACTIVITY = f'{APP}/com.pvzhe.hybrid.BootActivity'
FIXTURE = b'user-modified config\n'
SAVE = b'created by smoke runner\n'


def check_apk(aapt, apk, version):
    badging = subprocess.check_output([aapt, 'dump', 'badging', str(apk)], encoding='utf-8')
    if not re.search(rf"^package: name='{re.escape(APP)}' versionCode='{version}' ", badging, re.M):
        raise ValueError(f'unexpected APK identity or version: {apk}')
    if "native-code: 'arm64-v8a'" not in badging:
        raise ValueError('expected ARM64 APK')
    with zipfile.ZipFile(apk) as z:
        manifest = json.loads(z.read('assets/packaged/pack.json'))
        marker = json.loads(z.read('assets/packaged/runtime-experiment.json'))
    if marker.get('applicationId') != APP or manifest['app']['id'] != APP:
        raise ValueError('APK is not the expected relocation experiment')
    pack_id = manifest['packId']
    if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,95}', pack_id):
        raise ValueError('invalid pack ID')
    return pack_id


def signer(apksigner, apk):
    report = subprocess.check_output([apksigner, 'verify', '--print-certs', str(apk)], encoding='utf-8')
    fingerprints = re.findall(r'^Signer #\d+ certificate SHA-256 digest: ([0-9a-fA-F]{64})$', report, re.M)
    if len(fingerprints) != 1:
        raise ValueError(f'expected one valid APK signer: {apk}')
    return fingerprints[0].lower()


def run(args):
    # Run all checks and installs against the same private copies, not mutable
    # Gradle outputs that may change after the identity check.
    with tempfile.TemporaryDirectory(prefix='pack-smoke-') as temp:
        apks = [Path(temp) / f'fixture-{version}.apk' for version in (1, 2)]
        for source, copy in zip((args.v1, args.v2), apks):
            shutil.copyfile(source, copy)
        pack_id = check_apk(args.aapt2, apks[0], 1)
        if check_apk(args.aapt2, apks[1], 2) != pack_id:
            raise ValueError('upgrade fixture has a different pack identity')
        if signer(args.apksigner, apks[0]) != signer(args.apksigner, apks[1]):
            raise ValueError('upgrade fixture has a different signing certificate')
        run_device(args, apks, pack_id)


def run_device(args, apks, pack_id):
    def adb(*parts, check=True, data=None):
        return subprocess.run([args.adb, '-s', args.serial, *parts], input=data, capture_output=True,
                              check=check, timeout=180)
    def app_read(path):
        # On Windows this adb build translates shell stdout LF to CRLF.
        # Use od to preserve file bytes while still getting v2 exit statuses.
        result = adb('shell', '-T', 'run-as', APP, 'od', '-An', '-v', '-tx1', path, check=False)
        if not result.returncode:
            result.stdout = bytes.fromhex(result.stdout.decode('ascii'))
        return result
    def force_stop():
        adb('shell', 'am', 'force-stop', APP)
    def launch():
        adb('shell', 'am', 'start', '-n', ACTIVITY)
    def install(apk, update=False):
        output = adb('install', *(['-r'] if update else []), str(apk)).stdout
        if b'Success' not in output:
            raise ValueError(f'install did not report success: {output!r}')
    def assert_contents(path, data):
        current = app_read(path)
        if current.returncode or current.stdout != data:
            raise ValueError(f'unexpected contents at {path}: {current.stdout!r}')
    def write(path, data):
        # Path is derived only from a numeric container ID and trusted constants.
        adb('shell', '-T', 'run-as', APP, 'sh', '-c', f"'cat > {path}'", data=data)
    def wait_for_marker():
        end = time.monotonic() + args.timeout
        while time.monotonic() < end:
            state = app_read(f'files/packaged/{pack_id}/installed.json')
            if not state.returncode:
                container = json.loads(state.stdout)['containerId']
                if type(container) is not int or container <= 0:
                    raise ValueError('invalid deployed container ID')
                cwd = f'files/rootfs/home/xuser-{container}/.wine/drive_c/ProgramData/PackSmoke'
                marker = app_read(cwd + '/pack-smoke.ok')
                if not marker.returncode and marker.stdout == b'PACK_SMOKE_OK\n':
                    return container, cwd
            time.sleep(2)
        raise TimeoutError('PE smoke marker did not appear')
    def remove_marker(cwd):
        adb('shell', 'run-as', APP, 'rm', '-f', cwd + '/pack-smoke.ok')
    if adb('shell', 'getprop', 'ro.product.cpu.abi').stdout.strip() != b'arm64-v8a':
        raise ValueError('test requires an ARM64 Android target')
    existing = adb('shell', 'pm', 'list', 'packages', '--user', '0', APP)
    installed = ('package:' + APP).encode() in existing.stdout.splitlines()
    if installed:
        if not getattr(args, 'retry_failed_v1', None):
            raise ValueError('test package already installed; refusing to replace it')
        # Recover only from an exact previously installed v1, not a user's game
        # sharing the test ID. Never clear test data or uninstall the package.
        path = adb('shell', 'pm', 'path', '--user', '0', APP).stdout.decode().strip()
        if not re.fullmatch(r'package:/data/app/[^\s]+/base\.apk', path):
            raise ValueError('expected a single installed experiment APK')
        import hashlib
        actual = adb('shell', 'sha256sum', path.removeprefix('package:')).stdout.split()[0]
        with args.retry_failed_v1.open('rb') as old:
            expected = hashlib.file_digest(old, 'sha256').hexdigest().encode()
        if actual != expected:
            raise ValueError('installed APK does not match the failed v1 fixture')
    args.evidence.mkdir(exist_ok=False)
    try:
        install(apks[0], update=installed)
        launch()
        container, cwd = wait_for_marker()
        assert_contents(cwd + '/payload.txt', b'Packager C overlay probe v1\n')
        assert_contents(cwd + '/mutable.txt', b'factory v1\n')
        force_stop()
        remove_marker(cwd)
        write(cwd + '/mutable.txt', FIXTURE)
        write(cwd + '/user-save.dat', SAVE)
        launch()
        if wait_for_marker()[0] != container:
            raise ValueError('container changed across restart or upgrade')
        assert_contents(cwd + '/mutable.txt', FIXTURE)
        force_stop()
        remove_marker(cwd)
        install(apks[1], update=True)
        launch()
        if wait_for_marker()[0] != container:
            raise ValueError('container changed across restart or upgrade')
        assert_contents(cwd + '/payload.txt', b'Packager C overlay probe v2\n')
        assert_contents(cwd + '/mutable.txt', FIXTURE)
        assert_contents(cwd + '/user-save.dat', SAVE)
        (args.evidence / 'result.json').write_text(json.dumps({'coldStart': True, 'restart': True, 'upgrade': True,
                                                             'containerId': container, 'packId': pack_id}, indent=2))
        print('PASS cold start, restart, upgraded factory file, preserved modified file and untracked save')
    finally:
        (args.evidence / 'logcat.txt').write_bytes(adb('logcat', '-d', '-t', '1600', check=False).stdout)
        (args.evidence / 'screen.png').write_bytes(adb('exec-out', 'screencap', '-p', check=False).stdout)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--serial', required=True)
    p.add_argument('--adb', default='adb')
    p.add_argument('--aapt2', default='aapt2')
    p.add_argument('--apksigner', default='apksigner.bat' if os.name == 'nt' else 'apksigner')
    p.add_argument('--retry-failed-v1', type=Path, help='exact old APK currently installed; preserve its data')
    p.add_argument('--v1', type=Path, required=True)
    p.add_argument('--v2', type=Path, required=True)
    p.add_argument('--evidence', type=Path, required=True)
    p.add_argument('--timeout', type=int, default=150)
    args = p.parse_args()
    try:
        run(args)
    except (OSError, ValueError, KeyError, TimeoutError, subprocess.SubprocessError) as e:
        p.exit(1, f'verify-device: {e}\n')


if __name__ == '__main__':
    main()
