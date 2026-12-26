"""PvZ renderer detection and the separate, exact-image legacy EXE preset."""
from collections import Counter
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import struct

PRESET = 'pvz-classic-optimized'
RENDERER = 'pvz-classic-renderer'
GLES = 'pvz-classic-gles'
GLES_DLL = '9aa75d47268e4fc91cf5946c7b4c3924e5264389dee19f01b6f4641c175199fd'
D3DIM700_DLL = '9b225c24cc7f53e350f654be35357601755dbf223a666aef4c76dbfc056f3ab0'
RENDERER_DLL = 'ce96c500e71fdedc0d09b54e61935ea0bb9f7db5aee464c86325ed087ff80d54'
ORIGINAL = 'dbb1251b225bb5079c0b24b71625d8901cf26dadbddbb2d8180bfb8be9cd9da4'
CODE = 'a7b5a6661309f1801fb13cc5917aa3ce9ccb061398b11e8c9abe2be1c24587a2'
DLL = '9be9395cb3a07e8492a8a902892b40417a249b2f0e2054286c8f02d899e12376'
MODULES = Path(__file__).resolve().parent / 'native' / 'classic' / 'prebuilt'


@dataclass(frozen=True)
class PvZProfile:
    sha256: str
    screen_size: str | None
    native_fullscreen: bool = False


# Independent evidence for the canvas size: x86 push height / push width,
# and pairs of 32-bit assignments to adjacent local variables on the stack.
_PUSH_PAIR = re.compile(rb'\x68..\0\0\x68..\0\0', re.DOTALL)
_STACK_PAIR = re.compile(rb'\xc7\x44\x24...\0\0\xc7\x44\x24...\0\0', re.DOTALL)
_PUSH = struct.Struct('<xIxI')
_STACK = struct.Struct('<3xBI3xBI')
_DIRECTDRAW = {b'ddraw.dll', b'directdrawcreate'}
_PVZ = {b'lawnstrings.txt', b'popcap\\plantsvszombies'}
_FULLSCREEN = {b'popcap\\plantsvszombies', b'screenmode\0', b'no windowed mode\0'}
_MARKERS = _DIRECTDRAW | _PVZ | _FULLSCREEN


def _canvas(pushes, stores):
    # Rectangles, animation intervals and menu coordinates also occur in pairs.
    # Require repeated agreement and never guess between competing candidates.
    candidates = [(w, h) for (w, h), count in pushes.items()
                  if count >= 4 and stores[w, h] >= 2 and 480 <= h <= 1080 and h <= w <= 1920]
    if len(candidates) == 1:
        w, h = candidates[0]
        return f'{w}x{h}'
    return None


def detect_renderer(exe: Path) -> PvZProfile | None:
    """Identify a DirectDraw PvZ engine, including games using GetProcAddress.

    Return the digest of the bytes we inspected for staging-time validation.
    Do not use the digest as an allowlist for renderer-only optimizations.
    """
    overlap = max(_PUSH.size, _STACK.size, *map(len, _MARKERS)) - 1
    pushes, stores = Counter(), Counter()
    found = set()
    digest = hashlib.sha256()
    tail = b''
    with exe.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
            data = tail + block
            if not _MARKERS <= found:
                folded = data.lower()
                found.update(m for m in _MARKERS if m in folded)
            # Count each instruction pair only in the block where it ends.
            for match in _PUSH_PAIR.finditer(data, max(0, len(tail) + 1 - _PUSH.size)):
                h, w = _PUSH.unpack(match[0])
                pushes[w, h] += 1
            for match in _STACK_PAIR.finditer(data, max(0, len(tail) + 1 - _STACK.size)):
                a, w, b, h = _STACK.unpack(match[0])
                if b == a + 4:
                    stores[w, h] += 1
            tail = data[-overlap:]
    if _DIRECTDRAW <= found and _PVZ & found:
        return PvZProfile(digest.hexdigest(), _canvas(pushes, stores), _FULLSCREEN <= found)
    return None


def legacy_d3d7(module: Path) -> bool:
    """Recognize the legacy font renderer's system DLL lookups, independent of EXE version."""
    if module.stat().st_size > 16 * 1024 * 1024:
        return False
    data = module.read_bytes().lower()
    return all(s in data for s in (b'd3dim700.dll', b'direct3dcreatedevice', b'directdrawcreateex'))


def legacy_modules(blobs: Path | None = None):
    pair = {}
    for name, path, expected in (('ddraw.dll', *renderer_spec(GLES)),
                                 ('d3dim700.dll', MODULES / 'd3dim700.dll', D3DIM700_DLL)):
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f'Unexpected legacy module: {path.name}')
        if blobs is not None:
            (blobs / expected).write_bytes(data)
        pair[name] = {'sha256': expected, 'size': len(data)}
    return pair


def verify(digest, expected, what):
    if digest != expected:
        raise ValueError(f'{PRESET}: unsupported {what}. Use pvz-classic for the unmodified runtime.')


def modules():
    code, dll = MODULES / 'classic.bin', MODULES / 'ddraw.dll'
    for path, expected in ((code, CODE), (dll, DLL)):
        if not path.is_file():
            raise ValueError(f'Missing {path.name}. Restore the pinned Classic modules or select pvz-classic.')
        verify(hashlib.sha256(path.read_bytes()).hexdigest(), expected, path.name)
    return code, dll


def renderer_spec(tuning):
    if tuning == GLES:
        return MODULES / 'ddraw-gles.dll', GLES_DLL
    if tuning == RENDERER:
        return MODULES / 'ddraw-renderer.dll', RENDERER_DLL
    raise ValueError(f'Unsupported renderer preset: {tuning}')


def renderer_module(tuning=RENDERER):
    path, expected = renderer_spec(tuning)
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f'{tuning}: missing or unexpected {path.name}')
    return path


def optimize(executable):
    """Apply to staged bytes only. All file offsets belong to the pinned PE32."""
    verify(hashlib.sha256(executable).hexdigest(), ORIGINAL, 'game EXE')
    code = (MODULES / 'classic.bin').read_bytes()
    verify(hashlib.sha256(code).hexdigest(), CODE, 'classic.bin')
    image = bytearray(executable)
    # No ASLR or relocation table. Add one read/execute section, never writable.
    if any(image[696:736]) or len(image) % 4096 or not 0 < len(code) <= 4096:
        raise ValueError('Unexpected Classic image layout')
    struct.pack_into('<8sIIIIIIHHI', image, 696, b'.classic', len(code), 0xb4d000,
                     4096, len(image), 0, 0, 0, 0, 0x60000020)
    struct.pack_into('<H', image, 254, 6)           # NumberOfSections
    struct.pack_into('<I', image, 276, 0x252000)    # SizeOfCode
    struct.pack_into('<I', image, 328, 0xb4e000)    # SizeOfImage
    struct.pack_into('<I', image, 336, 0)           # user-mode PE checksum
    for offset, address, target in ((0x479000, 0x930000, 0xf4d000), (0x112c8d, 0x512c8d, 0xf4d100)):
        struct.pack_into('<Bi', image, offset, 0xe9, target - address - 5)
    image.extend(code.ljust(4096, b'\0'))
    return image
