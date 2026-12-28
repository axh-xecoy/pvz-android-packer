"""Cross-build laboratory Box64 variants from an isolated v0.4.4 archive on Windows."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import check_guest

HERE = Path(__file__).resolve().parent
REV = '2f130fab1d6e1a4ee8a71dc60cfdfcc839ad192a'


def run(*cmd, cwd=None):
    subprocess.run(cmd, cwd=cwd, check=True)


def prepare(source, out):
    src = out / 'src'
    archive = out / 'source.tar'
    run('git', '-C', source, '-c', 'core.autocrlf=false', 'archive', REV, '-o', archive)
    with tarfile.open(archive) as t:
        t.extractall(src, members=[m for m in t if m.isfile()], filter='data')
    # Match the upstream Linux build host's case-sensitive order for cache IDs.
    generator = src / 'tools/gen_dynacache_hashes.py'
    contents = generator.read_text(encoding='utf8')
    original = 'sorted(base.rglob("*"))'
    if contents.count(original) != 1:
        raise RuntimeError('Unexpected Box64 hash generator')
    generator.write_text(contents.replace(original, 'sorted(base.rglob("*"), key=lambda p: p.parts)'),
                         encoding='utf8', newline='\n')
    # A source archive has no Git metadata. Don't capture the parent repository's HEAD.
    cmake = src / 'CMakeLists.txt'
    text = cmake.read_text(encoding='utf8')
    start = text.index('# creates git_head.h')
    end = text.index('add_custom_target(generate_git_head_target', start)
    stamp = 'file(WRITE "${BOX64_ROOT}/src/git_head.h" "#define GITREV \\"2f130fab\\"\\n")\n'
    cmake.write_text(text[:start]+stamp+text[end:], encoding='utf8')
    return src


def toolchain(tools, root, out):
    # Use the actual versioned glibc files, not the Debian absolute symlinks.
    libs = out / 'libs'
    libs.mkdir()
    for name in ('c.so.6', 'm.so.6', 'resolv.so.2', 'dl.a', 'pthread.a', 'rt.a', 'util.a'):
        target = name.rsplit('.', 1)[0] if '.so.' in name else name
        shutil.copyfile(root/'lib'/('lib'+name), libs/('lib'+target))
    resource = subprocess.check_output([tools/'clang.exe', '-print-resource-dir'], text=True)
    builtins = Path(resource.strip())/'lib/linux/libclang_rt.builtins-aarch64-android.a'
    if not builtins.is_file():
        raise FileNotFoundError(builtins)
    lib = (root/'lib').as_posix()
    flags = (f'-march=armv8-a -mno-outline-atomics -isystem {root.as_posix()}/include '
             f'-isystem {root.parent.as_posix()}/include -Wno-error=unused-command-line-argument '
             '-Wno-error=implicit-function-declaration -Wno-error=incompatible-function-pointer-types '
             '-Wno-error=int-conversion -Wno-error=incompatible-pointer-types')
    ld = ('-fuse-ld=lld -nostdlib -no-pie -Wl,-z,max-page-size=65536 '
          '-Wl,--dynamic-linker=/data/data/com.winlator/files/rootfs/lib/ld-linux-aarch64.so.1 '
          f'-L{libs.as_posix()} {lib}/crt1.o {lib}/crti.o')
    tc = out/'cross.cmake'
    tc.write_text(f'''set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR aarch64)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
set(CMAKE_C_COMPILER "{tools.as_posix()}/clang.exe")
set(CMAKE_ASM_COMPILER "{tools.as_posix()}/clang.exe")
foreach(l C ASM)
 set(CMAKE_${{l}}_COMPILER_TARGET aarch64-linux-gnu)
 set(CMAKE_${{l}}_FLAGS_INIT "{flags}")
endforeach()
set(CMAKE_EXE_LINKER_FLAGS_INIT "{ld}")
set(CMAKE_C_STANDARD_LIBRARIES_INIT "{lib}/libc_nonshared.a {builtins.as_posix()} {lib}/crtn.o")
''', encoding='utf8')
    return tc


def guests(tools, out, indexed=False):
    check_guest.build(tools, out)
    defines = ['-DINDEXED_SCAN=1'] if indexed else []
    if indexed:
        run(sys.executable, '-B', HERE/'check_loop.py', tools, out)
    run(tools/'clang.exe', '--target=x86_64-linux-gnu', '-ffreestanding', '-fno-pic',
        '-fno-stack-protector', '-Wall', '-Wextra', '-Werror', '-O2', '-DMEASURE_RSS',
        *defines, '-c', HERE/'harness.c', '-o', out/'h.o')
    for stride in (16, 16384):
        name = 'g'+str(stride)
        obj = out/(name+'.o')
        run('nasm', '-felf64', *defines, f'-DLEAF_STRIDE={stride}', HERE/'guest.asm', '-o', obj)
        run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
            obj, out/'h.o', '-o', out/name)


def gcc_toolchain(compiler, out):
    if not compiler.is_file() or ' ' in str(compiler):
        raise ValueError('Expected a cross-compiler path without spaces')
    target = subprocess.check_output([compiler, '-dumpmachine'], text=True).strip()
    if target != 'aarch64-none-linux-gnu':
        raise ValueError('Expected Arm GNU Toolchain for AArch64 Linux')
    tc = out / 'gcc.cmake'
    tc.write_text(f"""set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR aarch64)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
set(CMAKE_C_COMPILER "{compiler.as_posix()}")
set(CMAKE_ASM_COMPILER "{compiler.as_posix()}")
set(CMAKE_C_FLAGS_INIT "-march=armv8-a -mno-outline-atomics")
set(CMAKE_EXE_LINKER_FLAGS_INIT "-no-pie -Wl,-z,max-page-size=65536 -Wl,--dynamic-linker=/data/data/com.winlator/files/rootfs/lib/ld-linux-aarch64.so.1")
""", encoding='utf8')
    return tc


def sparse_guests(tools, out):
    run(sys.executable, '-B', HERE/'check_strip.py', tools, out)
    run(tools/'clang.exe', '--target=x86_64-linux-gnu', '-ffreestanding', '-fno-pic',
        '-fno-stack-protector', '-Wall', '-Wextra', '-Werror', '-O2', '-DINDEXED_SCAN',
        '-DSPARSE_BENCH', '-c', HERE/'harness.c', '-o', out/'sparse.o')
    run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
        out/'g16.o', out/'sparse.o', '-o', out/'sparse')


def call_guest(tools, out):
    run('nasm', '-felf64', HERE/'returns.asm', '-o', out/'returns.o')
    run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
        out/'returns.o', '-o', out/'returns')
    run(tools/'clang.exe', '--target=x86_64-linux-gnu', '-ffreestanding', '-fno-pic',
        '-fno-stack-protector', '-Wall', '-Wextra', '-Werror', '-O2', '-DCALL_BENCH',
        '-c', HERE/'harness.c', '-o', out/'calls-main.o')
    run('nasm', '-felf64', HERE/'calls.asm', '-o', out/'calls.o')
    run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
        out/'calls.o', out/'calls-main.o', '-o', out/'calls')


def build(source, tools, root, out, gcc=None, small_only=False, bad_signal=True, loop=False,
          cluster=False, zero_run=False, experiment=None):
    if experiment == 'leaf32' and not small_only:
        raise ValueError('leaf32 requires the SAVE_MEM layout (--small-only)')
    if any(' ' in str(p) for p in (tools, root, out)):
        raise ValueError('Use paths without spaces for the cross toolchain')
    out.mkdir(parents=True, exist_ok=False)
    zero_run = zero_run or experiment is not None
    cluster = cluster or zero_run
    guests(tools, out, indexed=loop or cluster)
    variants = ['base', 'cmp']
    if loop or cluster:
        variants.append('loop')
    if cluster:
        run(sys.executable, '-B', HERE/'check_cluster.py', tools, out)
        run(tools/'clang.exe', '--target=x86_64-linux-gnu', '-ffreestanding', '-fno-pic',
            '-fno-stack-protector', '-Wall', '-Wextra', '-Werror', '-O2', '-DDISPATCH_BENCH',
            '-c', HERE/'harness.c', '-o', out/'query-main.o')
        run('nasm', '-felf64', HERE/'dispatch.asm', '-o', out/'query.o')
        run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
            out/'query.o', out/'query-main.o', '-o', out/'query')
        variants.append('cluster')
    if zero_run:
        sparse_guests(tools, out)
        variants.append('strip')
    if experiment:
        if experiment in ('early', 'landing', 'scalar-landing', 'hoist8', 'exact8', 'split8'):
            call_guest(tools, out)
        if experiment in ('hoist8', 'exact8', 'split8', 'byte', 'leaf32', 'pvzbytes'):
            variants.append('landing')
            if experiment in ('byte', 'leaf32', 'pvzbytes'):
                variants.append('hoist8')
            if experiment == 'leaf32':
                run('nasm', '-felf64', HERE/'leaf32.asm', '-o', out/'leaf-test.o')
                run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
                    '--section-start=.leaves=0x7ffc00', out/'leaf-test.o', '-o', out/'leaf-test')
            if experiment == 'pvzbytes':
                run(tools/'clang.exe', '--target=x86_64-linux-gnu', '-ffreestanding', '-fno-pic',
                    '-fno-stack-protector', '-O2', '-DPVZ_STRINGS', '-c', HERE/'harness.c', '-o', out/'strings-main.o')
                run('nasm', '-felf64', HERE/'pvz-strings.asm', '-o', out/'strings.o')
                run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
                    out/'strings.o', out/'strings-main.o', '-o', out/'strings')
            if experiment in ('leaf32', 'pvzbytes'):
                run('nasm', '-felf64', HERE/'scene-byte.asm', '-o', out/'byte-test.o')
                run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
                    out/'byte-test.o', '-o', out/'byte-test')
            if experiment == 'split8':
                variants.append('hoist8')
                run('nasm', '-felf64', HERE/'fault.asm', '-o', out/'fault.o')
                run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
                    out/'fault.o', '-o', out/'fault')
            run('nasm', '-felf64', HERE/'stop.asm', '-o', out/'stop.o')
            run(tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384',
                out/'stop.o', '-o', out/'stop')
        if experiment == 'landing':
            variants.append('pair')
        if experiment == 'trace':
            check_guest.build(tools, out, memory=True)
            run(sys.executable, '-B', HERE/'check_cluster.py', tools, out, '--memory-chain')
            variants.extend(('pair', 'mem', 'trace'))
        else:
            variants.append('landing' if experiment == 'scalar-landing' else experiment)
        if experiment == 'leaf32':
            variants.append('byte')
    src = prepare(source, out)
    tc = gcc_toolchain(gcc, out) if gcc else toolchain(tools, root, out)
    layouts = [('small', 'ON')] if small_only else [('small', 'ON'), ('large', 'OFF')]
    for variant in variants:
        if variant != 'base':
            # The extracted directory may itself be under an unrelated Git worktree.
            target = src/('src/custommem.c' if variant == 'leaf32' else 'src/dynarec/arm64/dynarec_arm64_00.c')
            before = target.read_bytes()
            subprocess.run(['git', '-c', 'core.autocrlf=false', 'apply', '--directory=src',
                            HERE/f'box64-v0.4.4-{variant}.patch'],
                           cwd=out, check=True, env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(out.parent)))
            if before == target.read_bytes():
                raise RuntimeError(f'{variant} patch was skipped')
        for name, value in layouts:
            dest = out/name
            if variant == 'base':
                run('cmake', '-G', 'Ninja', '-S', src, '-B', dest, '-DCMAKE_TOOLCHAIN_FILE='+str(tc),
                    '-DCMAKE_BUILD_TYPE=Release', '-DARM64=ON', '-DWINLATOR_GLIBC=ON',
                    '-DCI=ON', '-DNOGIT=ON', '-DSAVE_MEM='+value,
                    '-DBAD_SIGNAL='+('ON' if bad_signal else 'OFF'))
            run('ninja', '-C', dest, '-j8', 'box64')
            suffix = 'leaf32-byte' if experiment == 'leaf32' and variant == 'byte' else variant
            shutil.copyfile(dest/'box64', out/(name+'-'+suffix))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    for name in ('source', 'llvm_bin', 'sysroot', 'out'):
        p.add_argument(name, type=Path)
    p.add_argument('--gcc', type=Path, help='Use Arm GNU GCC with its own sysroot for Box64. LLVM still builds the probes.')
    p.add_argument('--small-only', action='store_true', help='Build only the SAVE_MEM runtime pair.')
    p.add_argument('--loop', action='store_true', help='Also build the loop experiment and indexed probes.')
    p.add_argument('--cluster', action='store_true', help='Build loop and forward dispatch experiments.')
    p.add_argument('--zero-run', action='store_true', help='Also build bounded runs of indexed zero comparisons.')
    p.add_argument('--experiment', choices=('pair', 'early', 'trace', 'landing', 'scalar-landing', 'exact8', 'hoist8', 'split8', 'byte', 'leaf32', 'pvzbytes'),
                   help='hoist8 builds scan. byte specializes unsigned i386 byte flags on top of scan. '
                        'pvzbytes restricts byte optimization to i386 string idioms. '
                        'leaf32 compares scan, a sparse i386 dispatch index and the index with byte. '
                        'split8 adds experimental deferred updates and fault checks.')
    p.add_argument('--bad-signal', action=argparse.BooleanOptionalAction, default=True,
                   help='Use the Box64 Android glibc signal workaround (default on).')
    args = p.parse_args()
    build(args.source.resolve(), args.llvm_bin.resolve(), args.sysroot.resolve(), args.out.resolve(),
          args.gcc.resolve() if args.gcc else None, args.small_only, args.bad_signal, args.loop, args.cluster,
          args.zero_run, args.experiment)
