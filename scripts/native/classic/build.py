"""Build the standalone PvZ renderers or the optional 3.20.1 payload outside app/game."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMMON = HERE.parent / 'ddraw-lab'
sys.path.insert(0, str(COMMON))
from instrument import instrument


def fixed_profile(work, *, renderer_only=False, scene=False):
    """Share the guarded Wine edits, with no runtime lab controls or profiling."""
    instrument(work, batch=True, capture=scene, resident=scene, direct=scene)
    names = ['ddraw_private.h', 'device.c', 'surface.c', 'readback.inc', 'submission.inc', 'atlas.inc']
    if scene:
        import scene_profile
        scene_profile.prepare(work, COMMON)
        names.extend(['direct.inc', 'direct_cache.inc', 'producer.inc', 'capture.inc'])
    for name in names:
        path = work / name
        text = path.read_text(encoding='utf-8')
        if name == 'readback.inc':
            text = text[:text.index('/* Positive control.')]
            text = text.replace('if (lab.mode != LAB_CONTROL) disabled = TRUE;', 'disabled = TRUE;')
            text = text.replace('static DWORD capacity, armed, accesses, forced, cross_thread, owner, failures, checked;',
                                'static DWORD capacity;')
            text = re.sub(r'(?m)^ +(?:\+\+(?:armed|accesses|failures);|owner = GetCurrentThreadId\(\);'
                          r'|if \(GetCurrentThreadId\(\) != owner\) \+\+cross_thread;)$', '', text)
        if name == 'surface.c':
            text = re.sub(r'(?m)^ +(?:if \(!read\) lab_frame\(\);|BOOL control = lab.mode == LAB_CONTROL;'
                          r'|if \(control\) lab_control\(\);)$', '', text)
        if scene:
            text = scene_profile.strip(name, text)
        if name == 'ddraw_private.h':
            text = text[:text.index('extern struct lab_stats')] + text[text.index('void lab_shutdown'):]
            text = text.replace('void sprite_barrier(UINT *counter);', '')
        if name == 'atlas.inc':
            if not scene:
                text = text[:text.index('void sprite_barrier(')] + text[text.index('void sprite_flush(void)'):]
            # Do not keep submitting new batches after an upload failure.
            text = text.replace('else ++lab.errors;', 'else batching_disabled = TRUE;')
            text = text.replace('static struct d3d_device *queued;', 'static struct d3d_device *queued;\nstatic BOOL batching_disabled;')
            text = text.replace('if (d->version != 7', 'if (batching_disabled || d->version != 7')
        text = text.replace('struct lab_stats lab;', '')
        text = re.sub(r'sprite_barrier\(&lab\.\w+\);', 'sprite_flush();', text)
        text = re.sub(r'\+\+lab\.\w+(?:\[[^]]+\])?;|lab\.(?:fvf|type) = \w+;', '(void)0;', text)
        text = text.replace('lab.mode', '(LAB_GPU | LAB_STATE | LAB_VERTICES)').replace('lab.batch', '15' if renderer_only else '2')
        if any(s in text for s in ('trial.', 'lab.', 'lab_control(', 'lab_frame(', 'live_mode', 'capture_flip')):
            raise ValueError('Unexpected diagnostic dependency in ' + name)
        path.write_text(text, encoding='utf-8')


def build(args, work):
    tools = args.ndk / 'toolchains/llvm/prebuilt/windows-x86_64/bin'

    def run(tool, *flags):
        exe = tools / (tool + '.exe') if tool != 'nasm' else 'nasm'
        result = subprocess.run([exe, *flags], cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if result.returncode:
            raise RuntimeError(result.stdout.decode(errors='replace')[-3000:])
        return result.stdout.decode(errors='replace')

    target = '--target=i686-w64-windows-gnu'
    if not args.renderer_only:
        # Both leaf routines must start at offset zero and have no external references.
        source = (COMMON / 'edge-scan.h').read_text(encoding='utf-8')
        source = source.replace('static const uint32_t scale[] = {0, 65536, 32768, 21846, 16384, 13108, 10923};',
                                'const uint32_t *scale = (const uint32_t *)0xf4d200;')
        source += '\nvoid scan(uint32_t *p,size_t w,size_t h) { edge_scan(p,w,h); }\n'
        (work/'scan.c').write_text(source, encoding='utf-8')
        for src, name, symbol in [(COMMON/'count-entries.c', 'count', 'count_entries'), ('scan.c', 'scan', 'scan')]:
            obj = name + '.obj'
            run('clang', target, '-ffreestanding', '-fno-stack-protector', '-fno-jump-tables', '-O2',
                '-msse2', '-fno-vectorize', '-fno-slp-vectorize', '-c', src, '-o', obj)
            if 'RELOCATION RECORDS' in run('llvm-objdump', '-r', obj) or (
                    '00000000 T _' + symbol) not in run('llvm-nm', obj):
                raise ValueError('non-standalone code: ' + obj)
            subprocess.run(['objcopy', '-j', '.text', '-O', 'binary', obj, name+'.bin'], cwd=work, check=True)
        run('nasm', '-f', 'bin', HERE/'classic.asm', '-o', 'classic.bin')
        (work/'scan.c').unlink()
    (work/'wine').mkdir()
    # Accept either a Wine 10.10 checkout or the original flat source cache.
    checkout = (args.sources / 'dlls/ddraw').is_dir()
    def source(name):
        if checkout:
            return args.sources / name
        flat = name.replace('/', '_')
        path = args.sources / flat
        return path if path.is_file() else args.sources / flat.removeprefix('dlls_')

    for name in ('clipper.c', 'ddraw.c', 'device.c', 'executebuffer.c', 'light.c', 'main.c',
                 'material.c', 'palette.c', 'surface.c', 'utils.c', 'vertexbuffer.c',
                 'viewport.c', 'ddraw_private.h'):
        shutil.copyfile(source('dlls/ddraw/' + name), work/name)
    for name in ('d3d.h', 'd3dcaps.h', 'd3dhal.h', 'd3dtypes.h', 'd3dvec.inl', 'ddraw.h',
                 'ddrawgdi.h', 'ddrawi.h', 'wine/debug.h', 'wine/list.h', 'wine/rbtree.h',
                 'wine/wined3d.h'):
        shutil.copyfile(source('include/' + name), work/name)
    (work/'compat.h').write_text("""#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define DECLSPEC_EXPORT
#define DECL_WINELIB_TYPE_AW(x) typedef x##A x;
#define WINELIB_NAME_AW(x) x##A
#define COBJMACROS
#include <windows.h>
""")
    (work/'wine/exception.h').write_text("""#include <excpt.h>
#define __TRY __try
#define __EXCEPT_PAGE_FAULT __except(GetExceptionCode()==EXCEPTION_ACCESS_VIOLATION)
#define __ENDTRY
""")
    debug = work/'wine/debug.h'
    debug.write_text(debug.read_text().replace('vsnprintf( buffer', '_vsnprintf( buffer'))
    fixed_profile(work, renderer_only=args.renderer_only, scene=args.scene)

    def compile_unit(src):
        flags = [target, '-isystem', args.headers, '-I.', '-D__WINESRC__', '-DDECLSPEC_HOTPATCH=',
                 '-include', 'compat.h', '-DNDEBUG', '-DWINE_NO_DEBUG_MSGS', '-DWINE_NO_TRACE_MSGS',
                 '-O2', '-fms-extensions', '-fexceptions', '-fseh-exceptions', '-fno-stack-protector',
                 '-fno-math-errno', '-D__USE_MINGW_ANSI_STDIO=0']
        if src.stem in ('main', 'ddraw'):
            run('clang', *flags, '-S', '-emit-llvm', src.name)
            run('clang', '--target=i686-windows-msvc', '-O2', '-c', src.stem+'.ll', '-o', src.stem+'.o')
        else:
            run('clang', *flags, '-c', src.name)

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(compile_unit, sorted(work.glob('*.c'))))
    objects = sorted(p.name for p in work.glob('*.o'))
    names = set(re.findall(r'\bU _(?:_imp__)?(\S+)', run('llvm-nm', '-u', *objects)))
    for dll in ('wined3d', 'ntdll'):
        exports = set(re.findall(r'Name: (\S+)', run('llvm-readobj', '--coff-exports', args.wine/(dll+'.dll'))))
        imports = sorted(x for x in names if x.split('@')[0] in exports)
        (work/(dll+'.def')).write_text(f'LIBRARY {dll}.dll\nEXPORTS\n' + '\n'.join(imports)+'\n')
        run('llvm-dlltool', '-m', 'i386', '-k', '-d', dll+'.def', '-l', dll+'.lib')
    spec = source('dlls/ddraw/ddraw.spec').read_text()
    api = re.findall(r'@ stdcall (?:-private )?(\w+)\(', spec)
    if args.scene:
        api.append('Direct3DCreateDevice')
    (work/'ddraw.def').write_text('LIBRARY ddraw.dll\nEXPORTS\n' +
        '\n'.join(n for n in api if not n.startswith('Dll') or n == 'DllGetClassObject') + '\n')
    run('ld.lld', '-m', 'i386pe', '--entry', '_DllMain@12', '--shared', '--no-insert-timestamp',
        '-s', '-o', 'ddraw.dll', *objects, 'ddraw.def', 'wined3d.lib', 'ntdll.lib', '-L'+str(args.libs),
        '-ldxguid', '-luuid', '-lgdi32', '-luser32', '-ladvapi32', '-lkernel32', '-lmsvcrt')
    args.out.mkdir(parents=True, exist_ok=True)
    if args.scene:
        # Both modules must resolve the very same address, including via ordinal 4.
        (work/'forward.def').write_text('LIBRARY d3dim700.dll\nEXPORTS\n'
                                        '  Direct3DCreateDevice=ddraw.Direct3DCreateDevice @4\n')
        (work/'empty.c').write_text('int __stdcall DllMain(void *a, unsigned b, void *c) {return 1;}')
        run('clang', target, '-c', 'empty.c')
        run('ld.lld', '-flavor', 'link', '/dll', '/machine:x86', '/timestamp:0',
            '/entry:DllMain@12', '/out:d3dim700.dll', 'empty.o', '/def:forward.def')
        data = (work/'d3dim700.dll').read_bytes()
        # NDK lld may prepend x86 C decoration to the forwarder's module name.
        target_name = b'ddraw.Direct3DCreateDevice\0'
        if data.count(target_name) != 1:
            raise ValueError('Missing d3dim700 forwarder')
        data = data.replace(b'_' + target_name, target_name + b'\0')
        print('d3dim700.dll', len(data), hashlib.sha256(data).hexdigest())
        (args.out/'d3dim700.dll').write_bytes(data)
    artifacts = ('ddraw.dll',) if args.renderer_only else ('classic.bin', 'ddraw.dll')
    for name in artifacts:
        data = (work/name).read_bytes()
        if b'trial.' in data or not data or (name.endswith('.bin') and len(data) > 4096):
            raise ValueError('Unexpected artifact: ' + name)
        print(name, len(data), hashlib.sha256(data).hexdigest())
        if args.scene and (b'PVZ_GL_CHANNEL' not in data or any(token in data for token in
                (b'atlas.mode', b'atlas.log', b'tl-gl.bin', b'tl-direct.bin', b'draw0.tl'))):
            raise ValueError('Unexpected scene protocol or diagnostic files')
        output = 'ddraw-gles.dll' if args.scene else 'ddraw-renderer.dll' if args.renderer_only else name
        shutil.copyfile(work/name, args.out/output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene', action='store_true', help='Build the Gladio GLES scene module with atlas fallback')
    parser.add_argument('--renderer-only', action='store_true', help='Build only the adaptive atlas DirectDraw module')
    parser.add_argument('--sources', type=Path, default=ROOT/'tmp/gpu/wine')
    parser.add_argument('--wine', type=Path, default=ROOT/'tmp/gpu/opt/wine/lib/wine/i386-windows')
    parser.add_argument('--out', type=Path, default=ROOT/'.packager/classic')
    parser.add_argument('--ndk', type=Path, default=Path(os.environ['ANDROID_HOME'])/'ndk/29.0.13846066')
    parser.add_argument('--headers', type=Path, default=Path('C:/DevKit/w64devkit/x86_64-w64-mingw32/include'))
    parser.add_argument('--libs', type=Path, default=Path('C:/DevKit/MinGW/lib'))
    with tempfile.TemporaryDirectory() as tmp:
        args = parser.parse_args()
        args.renderer_only |= args.scene
        build(args, Path(tmp))
