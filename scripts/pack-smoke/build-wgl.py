#!/usr/bin/env python3
"""Build the PE32 WGL presentation probe with the existing Windows cross tools."""
import argparse
from pathlib import Path
import subprocess
import tempfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--llvm-bin', type=Path, required=True)
p.add_argument('--mingw-include', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
imports = {
    'kernel32': 'CreateFileW@28 WriteFile@20 FlushFileBuffers@4 GetModuleHandleA@4 ExitProcess@4 Sleep@4',
    'user32': 'CreateWindowExA@48 GetDC@4 GetClientRect@8 PeekMessageA@20 DispatchMessageA@4',
    'gdi32': 'ChoosePixelFormat@8 SetPixelFormat@12 SwapBuffers@4',
    'opengl32': ('wglCreateContext@4 wglMakeCurrent@8 glGetString@4 glViewport@16 glDisable@4 glClearColor@16 '
                 'glClear@4 glBegin@4 glColor3ub@12 glVertex2f@8 glEnd@0 glReadPixels@28 glGetError@0'),
}
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    def llvm(tool, *args):
        subprocess.run([str(a.llvm_bin / (tool + '.exe')), *map(str, args)], check=True)
    libs = []
    for dll, symbols in imports.items():
        definition, lib = d / (dll + '.def'), d / (dll + '.lib')
        definition.write_text(f'LIBRARY {dll}.dll\nEXPORTS\n' + '\n'.join(symbols.split()) + '\n', encoding='ascii')
        llvm('llvm-dlltool', '-m', 'i386', '-k', '-d', definition, '-l', lib)
        libs.append(lib)
    obj = d / 'probe.o'
    llvm('clang', '--target=i686-w64-windows-gnu', '-isystem', a.mingw_include, '-O2', '-ffreestanding',
         '-fno-stack-protector', '-c', Path(__file__).with_name('wgl-smoke.c'), '-o', obj)
    llvm('ld.lld', '-m', 'i386pe', '--subsystem', 'windows', '--entry', '_smoke_entry@0',
         '--no-insert-timestamp', '-o', a.output, obj, *libs)
