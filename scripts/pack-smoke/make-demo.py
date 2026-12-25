#!/usr/bin/env python3
"""Generate an original PE32 C:/D: smoke package input (no proprietary game files)."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib


SOURCE = r'''
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#ifdef TEST_BROWSER
#include <shellapi.h>
#endif

void WINAPI smoke_entry(void) {
#ifdef TEST_BROWSER
    int test = MessageBoxW(NULL, L"Yes: short URL (22 bytes)\nNo: URL with query and fragment",
                           L"Browser test", MB_YESNOCANCEL);
    if (test != IDYES && test != IDNO) ExitProcess(0);
    HINSTANCE result = test == IDYES
        ? ShellExecuteA(NULL, "open", "https://x.invalid/abcd", NULL, NULL, SW_HIDE)
        : ShellExecuteW(NULL, L"open", L"https://example.invalid/check?v=1&src=win%2032#test",
                        NULL, NULL, SW_SHOWNORMAL);
    BOOL success = (INT_PTR)result > 32;
    MessageBoxW(NULL, success ? L"Back in the game" : L"ShellExecute failed", L"Browser test", MB_OK);
    ExitProcess(success ? 0 : 1);
#else
    const WCHAR expected[] = L"C:\\ProgramData\\PackSmoke";
    WCHAR cwd[128];
    DWORD n = GetCurrentDirectoryW(128, cwd);
    BOOL cwd_ok = n == sizeof(expected) / sizeof(expected[0]) - 1;
    for (DWORD i = 0; cwd_ok && i < n; ++i) cwd_ok = cwd[i] == expected[i];
    BOOL asset_ok = GetFileAttributesW(L"C:\\ProgramData\\PackSmoke\\payload.txt") != INVALID_FILE_ATTRIBUTES;
    BOOL marker_ok = FALSE;
    if (cwd_ok && asset_ok) {
        HANDLE marker = CreateFileW(L"pack-smoke.ok", GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        if (marker != INVALID_HANDLE_VALUE) {
            const char result[] = "PACK_SMOKE_OK\n";
            DWORD bytes = 0;
            marker_ok = WriteFile(marker, result, sizeof(result) - 1, &bytes, NULL) && bytes == sizeof(result) - 1;
            CloseHandle(marker);
        }
    }
    MessageBoxW(NULL, marker_ok ? L"PACK_SMOKE_OK" : L"PACK_SMOKE_FAILED: C overlay, working directory or save write",
                L"Packager smoke", MB_OK);
    ExitProcess(marker_ok ? 0 : 1);
#endif
}
'''


def make_icon():
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    width = height = 192
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            light = 42 < x < 150 and 42 < y < 150 and (x + y > 132)
            row.extend((133, 225, 171) if light else (30, 53, 76))
        rows.append(row)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path, help="new input directory")
    p.add_argument("--llvm-bin", type=Path, required=True)
    p.add_argument("--mingw-include", type=Path, required=True)
    p.add_argument("--browser", action="store_true", help="test ShellExecuteW and return from Android's browser instead of file I/O")
    p.add_argument("--application-id", choices=("com.winlator", "com.xecoy.pvzhe"), default="com.winlator")
    p.add_argument("--version", type=int, choices=(1, 2), default=1, help="same pack identity, different managed payload")
    a = p.parse_args()
    a.output.mkdir()
    exe_rel = Path("D/离线 演示/启动测试.exe")
    exe = a.output / exe_rel
    exe.parent.mkdir(parents=True)
    c_payload = a.output / "C/ProgramData/PackSmoke/payload.txt"
    c_payload.parent.mkdir(parents=True)
    c_payload.write_bytes(f"Packager C overlay probe v{a.version}\n".encode("ascii"))
    (c_payload.parent / "mutable.txt").write_bytes(f"factory v{a.version}\n".encode("ascii"))
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        libs = []
        for dll, symbols in (("kernel32", ["GetCurrentDirectoryW@8", "GetFileAttributesW@4", "ExitProcess@4",
                                           "CreateFileW@28", "WriteFile@20", "CloseHandle@4"]),
                             ("user32", ["MessageBoxW@16"]), ("shell32", ["ShellExecuteA@24", "ShellExecuteW@24"])):
            if dll == "shell32" and not a.browser:
                continue
            definition, lib = d / (dll + ".def"), d / (dll + ".lib")
            definition.write_text(f"LIBRARY {dll}.dll\nEXPORTS\n" + "\n".join(symbols) + "\n", encoding="ascii")
            subprocess.run([str(a.llvm_bin / "llvm-dlltool.exe"), "-m", "i386", "-k", "-d", str(definition), "-l", str(lib)], check=True)
            libs.append(str(lib))
        src, obj = d / "smoke.c", d / "smoke.o"
        src.write_text(SOURCE, encoding="ascii")
        subprocess.run([str(a.llvm_bin / "clang.exe"), "--target=i686-w64-windows-gnu", "-isystem", str(a.mingw_include),
                        *(["-DTEST_BROWSER"] if a.browser else []),
                        "-O2", "-ffreestanding", "-fno-stack-protector", "-c", str(src), "-o", str(obj)], check=True)
        subprocess.run([str(a.llvm_bin / "ld.lld.exe"), "-m", "i386pe", "--subsystem", "windows", "--entry", "_smoke_entry@0",
                        "-o", str(exe), str(obj), *libs], check=True)
    (a.output / "icon.png").write_bytes(make_icon())
    spec = {
        "schemaVersion": 1, "packId": "packager-smoke",
        "app": {"id": a.application_id, "name": ("离线打包演示" if a.application_id == "com.winlator" else "离线打包 · 迁移测试"),
                "icon": "icon.png", "versionCode": a.version, "versionName": f"{a.version}.0.0"},
        "launch": {"exe": "D:/离线 演示/启动测试.exe", "cwd": "C:/ProgramData/PackSmoke", "args": []},
    }
    (a.output / "pack.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(a.output)


if __name__ == "__main__":
    main()
