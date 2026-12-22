"""Build and check two standalone PE32 probes for a disposable Wine prefix."""
import argparse
from pathlib import Path
import struct
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
VERSION = 0x20002
PREFERRED = 0x10000000
OBSERVED = 0x13db0000


def check_device(data):
    expected = [(i, VERSION if i == 4 else 0) for i in range(1, 10)]
    if list(struct.iter_unpack('<II', data)) != expected:
        raise ValueError('Incomplete or failed BASS device probe')


def check_mapping(data):
    rows = list(struct.iter_unpack('<8I', data))
    if len(rows) != 3:
        raise ValueError('Incomplete mapping probe')
    for index, (mode, held, address, error, version, freed, ranges, pad) in enumerate(rows):
        if (mode, held, error, version, freed, pad) != (
                index, PREFERRED if index == 1 else 0, 0, VERSION, 1, 0):
            raise ValueError(f'Unexpected result in mapping probe {index}')
        if not address or (index == 0 and address != PREFERRED) or (
                index == 1 and address in (PREFERRED, OBSERVED)) or (
                index == 2 and (address != OBSERVED or not ranges)):
            raise ValueError(f'Mapping {index} did not exercise the requested layout')
    return [row[2] for row in rows]


def build(llvm, include, out):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        exports = tmp / 'kernel32.def'
        exports.write_text("""LIBRARY kernel32.dll
EXPORTS
CloseHandle@4
CreateFileW@28
ExitProcess@4
FlushFileBuffers@4
FreeLibrary@4
GetLastError@0
GetProcAddress@8
LoadLibraryW@4
SetLastError@4
VirtualAlloc@16
VirtualFree@12
VirtualQuery@12
WriteFile@20
""", encoding='ascii')
        lib = tmp / 'kernel32.lib'
        subprocess.run([llvm/'llvm-dlltool.exe', '-m', 'i386', '-k', '-d', exports, '-l', lib], check=True)
        wrapper = tmp / 'device.c'
        wrapper.write_text('#include <windows.h>\n#include "audio-check.inc"\n'
                           'void WINAPI audio_entry(void) { audio_check(); ExitProcess(0); }\n',
                           encoding='ascii')
        for source in (wrapper, HERE/'relocated-audio.c'):
            obj = tmp / 'audio.o'
            subprocess.run([llvm/'clang.exe', '--target=i686-w64-windows-gnu', '-isystem', include,
                            '-I', HERE, '-O2', '-ffreestanding', '-fno-stack-protector',
                            '-c', source, '-o', obj], check=True)
            subprocess.run([llvm/'ld.lld.exe', '-m', 'i386pe', '--subsystem', 'windows',
                            '--entry', '_audio_entry@0', '--no-insert-timestamp',
                            '-o', out/(source.stem+'.exe'), obj, lib], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='mode', required=True)
    make = commands.add_parser('build')
    for name in ('llvm', 'include', 'out'):
        make.add_argument(name, type=Path)
    commands.add_parser('check').add_argument('directory', type=Path)
    args = parser.parse_args()
    if args.mode == 'build':
        build(args.llvm, args.include, args.out)
    else:
        check_device((args.directory/'audio-check.bin').read_bytes())
        print([hex(a) for a in check_mapping((args.directory/'relocated.bin').read_bytes())])
