"""Build the isolated dual-ABI Box64 and the three headless probes, never the APK."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

from build_variants import HERE, prepare, run, toolchain


def probes(tools, root, out):
    cc, ld = tools/'clang.exe', tools/'ld.lld.exe'
    flags = ['-O2', '-ffreestanding', '-fno-stack-protector', '-Wall', '-Werror']

    def imports(obj):
        text = subprocess.check_output([tools/'llvm-nm.exe', '--undefined-only',
                                        '--format=posix', obj], text=True)
        return [line.split()[0] for line in text.splitlines()]

    for name, extra in [('wait32', []), ('clock32', ['-DCLOCK_ONLY'])]:
        obj = out/'pe32.o'
        run(cc, '-target', 'i686-w64-windows-gnu', *extra, *flags, '-c', HERE/'pe32.c', '-o', obj)
        defs = [sym.removeprefix('__imp__') for sym in imports(obj)]
        (out/'k.def').write_text('LIBRARY kernel32.dll\nEXPORTS\n' + '\n'.join(defs) + '\n', encoding='ascii')
        run(tools/'llvm-dlltool.exe', '-m', 'i386', '-d', out/'k.def', '-k', '-l', out/'k.a')
        run(ld, '-m', 'i386pe', '--entry=_start', '--subsystem=console', obj, out/'k.a',
            '-o', out/(name+'.exe'))

    # The linker needs only symbol names. The phone uses Box32's libc wrappers.
    obj = out/'elf32.o'
    run(cc, '-target', 'i386-linux-gnu', *flags, '-fno-pic', '-c', HERE/'elf32.c', '-o', obj)
    (out/'stub.c').write_text(''.join(f'void {s}(void){{}}\n' for s in imports(obj)), encoding='ascii')
    run(cc, '-target', 'i386-linux-gnu', '-ffreestanding', '-c', out/'stub.c', '-o', out/'stub.o')
    run(ld, '-shared', '-soname', 'libc.so.6', '-o', out/'linkonly.so', out/'stub.o')
    run(ld, '-m', 'elf_i386', '-dynamic-linker', '/lib/ld-linux.so.2', '-o', out/'elf32',
        obj, out/'linkonly.so')
    lib = root/'lib'
    run(cc, '--target=aarch64-linux-gnu', '-isystem', root/'include', '-nostdlib', '-no-pie',
        '-fuse-ld=lld', lib/'crt1.o', lib/'crti.o', HERE/'pair.c', out/'libs/libc.so',
        lib/'libc_nonshared.a', lib/'crtn.o', '-o', out/'pair')


def build(source, tools, root, out):
    if any(' ' in str(p) for p in (tools, root, out)):
        raise ValueError('Use cross toolchain paths without spaces')
    out.mkdir(parents=True, exist_ok=False)
    src = prepare(source, out)
    tc = toolchain(tools, root, out)
    probes(tools, root, out)
    for folder in ('wrapped', 'wrapped32'):
        for name in ('wrappedlibc.c', 'wrappedlibc_private.h'):
            path = src/'src'/folder/name
            path.write_bytes(path.read_bytes().replace(b'\r\n', b'\n'))
    shutil.copyfile(HERE/'lab_channel.inc', src/'src/lab_channel.inc')
    subprocess.run(['git', 'apply', '--directory=src', HERE/'box64-v0.4.4-wine-lab.patch'],
                   cwd=out, check=True, env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(out.parent)))
    for folder in ('wrapped', 'wrapped32'):
        if b'lab_channel.inc' not in (src/'src'/folder/'wrappedlibc.c').read_bytes():
            raise RuntimeError('Wine lab patch was skipped')
    run('cmake', '-G', 'Ninja', '-S', src, '-B', out/'build', '-DCMAKE_TOOLCHAIN_FILE='+str(tc),
        '-DCMAKE_BUILD_TYPE=Release', '-DARM64=ON', '-DWINLATOR_GLIBC=ON', '-DCI=ON',
        '-DNOGIT=ON', '-DSAVE_MEM=ON', '-DBOX32=ON')
    run('ninja', '-C', out/'build', '-j8', 'box64')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for key in ('source', 'llvm_bin', 'sysroot', 'out'):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    build(args.source.resolve(), args.llvm_bin.resolve(), args.sysroot.resolve(), args.out.resolve())
