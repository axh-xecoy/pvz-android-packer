#!/usr/bin/env python3
"""Build the standalone PE32 WinMM probe with the pack launcher's LLVM/MinGW tools."""
import argparse
from pathlib import Path
import subprocess
import tempfile


IMPORTS = {
    'kernel32': [
        'CreateFileW@28', 'WriteFile@20', 'DeleteFileW@4', 'CloseHandle@4',
        'CreateEventW@16', 'ResetEvent@4', 'WaitForSingleObject@8',
        'GetLastError@0', 'GetTickCount@0', 'ExitProcess@4',
    ],
    'user32': ['MessageBoxW@16'],
    'winmm': [
        'waveOutOpen@24', 'waveOutPrepareHeader@12', 'waveOutWrite@12',
        'waveOutUnprepareHeader@12', 'waveOutClose@4',
    ],
}


def main():
    source = Path(__file__).resolve().with_name('audio-smoke.c')
    default_output = source.parents[2] / 'artifacts' / 'packager-relocation' / 'audio-smoke.exe'
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--llvm-bin', type=Path, required=True)
    parser.add_argument('--mingw-include', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=default_output)
    args = parser.parse_args()

    def llvm(tool, *argv):
        subprocess.run([str(args.llvm_bin / (tool + '.exe')), *map(str, argv)], check=True)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        libs = []
        for dll, symbols in IMPORTS.items():
            definition = directory / (dll + '.def')
            lib = directory / (dll + '.lib')
            definition.write_text(f'LIBRARY {dll}.dll\nEXPORTS\n' + '\n'.join(symbols) + '\n', encoding='ascii')
            llvm('llvm-dlltool', '-m', 'i386', '-k', '-d', definition, '-l', lib)
            libs.append(lib)
        obj = directory / 'audio-smoke.o'
        llvm('clang', '--target=i686-w64-windows-gnu', '-isystem', args.mingw_include,
             '-O2', '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-stack-protector',
             '-c', source, '-o', obj)
        llvm('ld.lld', '-m', 'i386pe', '--subsystem', 'windows', '--entry', '_audio_entry@0',
             '--no-insert-timestamp', '-o', args.output, obj, *libs)
    print(args.output.resolve())


if __name__ == '__main__':
    main()
