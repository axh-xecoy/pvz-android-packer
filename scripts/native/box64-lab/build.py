"""Build static benchmark binaries and stage only the required runtime files."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ASSETS = ROOT / 'winlator/app/src/main/assets'


def stage(out, name, wanted):
    path = ASSETS / (name + '.tzst')
    with subprocess.Popen(['zstd', '-dcq', path], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode='r|') as archive:
            for item in archive:
                if item.name not in wanted or not item.isfile():
                    continue
                data = archive.extractfile(item).read()
                (out / Path(item.name).name).write_bytes(data)
                print(Path(item.name).name, hashlib.sha256(data).hexdigest())
                wanted.remove(item.name)
        proc.stdout.read()
        if proc.wait() or wanted:
            raise RuntimeError(f'Incomplete runtime {path}: {wanted}')


def build(tools, out, width=False):
    out.mkdir(parents=True, exist_ok=True)
    targets = [('x86_64', 'guest')]
    if not width:
        targets.append(('aarch64', 'native'))
    for arch, name in targets:
        compiler = [tools / 'clang', '--target=' + arch + '-linux-gnu',
                    '-fno-pic', '-ffreestanding', '-fno-stack-protector', '-c']
        obj = out / (name + '.o')
        harness = out / (name + '-harness.o')
        if width:
            compiler.append('-DWIDTH')
        subprocess.run([*compiler, '-Wall', '-Wextra', '-Werror', '-O2', HERE / 'harness.c',
                        '-o', harness], check=True)
        if name == 'guest':
            assembly = 'width.asm' if width else 'guest.asm'
            subprocess.run(['nasm', '-felf64', HERE / assembly, '-o', obj], check=True)
        else:
            subprocess.run([*compiler, HERE / 'native.S', '-o', obj], check=True)
        subprocess.run([tools / 'ld.lld', '-static', '-z', 'noexecstack', '-z',
                        'max-page-size=16384', obj, harness, '-o', out / name], check=True)
    stage(out, 'rootfs', {'./usr/lib/' + s for s in
                          ('ld-linux-aarch64.so.1', 'libc.so.6', 'libm.so.6', 'libresolv.so.2')})
    stage(out, 'box64/box64-0.4.4', {'./usr/local/bin/box64'})


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('llvm_bin', type=Path)
    parser.add_argument('--out', type=Path, default=ROOT / 'tmp/boxbench')
    args = parser.parse_args()
    build(args.llvm_bin, args.out)
    build(args.llvm_bin, args.out / 'width', width=True)
