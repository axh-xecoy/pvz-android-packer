#!/usr/bin/env python3
"""Build the freestanding i386 DDraw7 probe from NDK LLVM and MinGW headers."""
import argparse
from pathlib import Path
import subprocess
import tempfile

IMPORTS = {
    "kernel32": ("WriteFile@20", "GetStdHandle@4", "GetModuleHandleA@4", "GetLastError@0", "Sleep@4", "ExitProcess@4"),
    "user32": ("CreateWindowExA@48", "ShowWindow@8", "ClientToScreen@8", "OffsetRect@12", "PeekMessageA@20", "DispatchMessageA@4", "DestroyWindow@4"),
    "ddraw": ("DirectDrawCreateEx@16",),
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--llvm-bin", type=Path, required=True)
    p.add_argument("--mingw-include", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument('--packager-probe', action='store_true')
    p.add_argument('--flip', action='store_true', help='Use an exclusive 1080x600 flip chain in the test container')
    a = p.parse_args()

    def run(tool, *args):
        subprocess.run([str(a.llvm_bin / (tool + ".exe")), *map(str, args)], check=True)

    source = Path(__file__).with_name("ddraw7-smoke.c")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        libs = []
        for dll, symbols in IMPORTS.items():
            if a.packager_probe and dll == 'kernel32':
                symbols += ('CreateFileW@28', 'FlushFileBuffers@4', 'CloseHandle@4')
            definition, lib = path / (dll + ".def"), path / (dll + ".lib")
            definition.write_text(f"LIBRARY {dll}.dll\nEXPORTS\n" + "\n".join(symbols) + "\n", encoding="ascii")
            run("llvm-dlltool", "-m", "i386", "-k", "-d", definition, "-l", lib)
            libs.append(lib)
        obj = path / "probe.o"
        defines = ['-DPACKAGER_PROBE'] if a.packager_probe else []
        if a.flip:
            defines.append('-DTEST_FLIP')
        run("clang", "--target=i686-w64-windows-gnu", "-isystem", a.mingw_include, "-O2", "-ffreestanding", "-fno-stack-protector", *defines, "-c", source, "-o", obj)
        a.output.parent.mkdir(parents=True, exist_ok=True)
        run("ld.lld", "-m", "i386pe", "--subsystem", "windows" if a.packager_probe else "console", "--entry", "_smoke_entry@0", "-o", a.output, obj, *libs)
        data = a.output.read_bytes()
        pe = int.from_bytes(data[0x3c:0x40], "little")
        if data[pe:pe+6] != b"PE\0\0\x4c\x01" or data[pe+24:pe+26] != b"\x0b\x01":
            raise ValueError("result is not i386 PE32")
        print(f"PE32 i386 probe: {a.output} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
