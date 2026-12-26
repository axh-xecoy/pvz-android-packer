#!/usr/bin/env python3
"""Rebuild the small, redistributable Unicode launcher for the offline packer."""
import argparse
from pathlib import Path
import subprocess
import tempfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--llvm-bin', type=Path, required=True)
p.add_argument('--mingw-include', type=Path, required=True)
p.add_argument('--output', type=Path, default=Path(__file__).with_name('pack-launch.exe'))
a = p.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    def llvm(tool, *args):
        subprocess.run([str(a.llvm_bin / (tool + '.exe')), *map(str, args)], check=True)
    libs = []
    for dll, symbols in [('kernel32', ['CreateFileW@28', 'ReadFile@20', 'CloseHandle@4', 'GetLastError@0',
                                       'CreateToolhelp32Snapshot@8', 'Process32FirstW@8', 'Process32NextW@8',
                                       'lstrcmpiW@8', 'OpenProcess@12', 'GetEnvironmentVariableW@12',
                                       'SetFilePointer@16', 'SetEndOfFile@4', 'FlushFileBuffers@4', 'WriteFile@20', 'Sleep@4',
                                       'CreateProcessW@40', 'WaitForSingleObject@8', 'GetExitCodeProcess@8', 'ExitProcess@4', 'RtlZeroMemory@8']),
                         ('user32', ['MessageBoxW@16']),
                         ('advapi32', ['RegCreateKeyExW@36', 'RegSetValueExW@24',
                                       'RegOpenKeyExW@20', 'RegDeleteValueW@8', 'RegCloseKey@4'])]:
        definition = d / (dll + '.def')
        lib = d / (dll + '.lib')
        definition.write_text(f'LIBRARY {dll}.dll\nEXPORTS\n' + '\n'.join(symbols) + '\n', encoding='ascii')
        llvm('llvm-dlltool', '-m', 'i386', '-k', '-d', definition, '-l', lib)
        libs.append(lib)
    obj = d / 'launch.o'
    llvm('clang', '--target=i686-w64-windows-gnu', '-isystem', a.mingw_include,
         '-O2', '-ffreestanding', '-fno-stack-protector', '-c', Path(__file__).with_name('pack-launch.c'), '-o', obj)
    llvm('ld.lld', '-m', 'i386pe', '--subsystem', 'windows', '--entry', '_pack_entry@0',
         '--no-insert-timestamp', '-o', a.output, obj, *libs)
