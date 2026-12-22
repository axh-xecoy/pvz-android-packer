"""Optional, exact-image Classic preset. No changes to the user's input tree."""
import hashlib
from pathlib import Path
import struct

PRESET = 'pvz-classic-optimized'
RENDERER = 'pvz-classic-renderer'
GLES = 'pvz-classic-gles'
GLES_DLL = 'd48539c226bc036dab773578ad2e700f1e8b7e52c74960aaec5027c5a71bd5dd'
RENDERER_DLL = 'ce96c500e71fdedc0d09b54e61935ea0bb9f7db5aee464c86325ed087ff80d54'
ORIGINAL = 'dbb1251b225bb5079c0b24b71625d8901cf26dadbddbb2d8180bfb8be9cd9da4'
CODE = 'a7b5a6661309f1801fb13cc5917aa3ce9ccb061398b11e8c9abe2be1c24587a2'
DLL = '9be9395cb3a07e8492a8a902892b40417a249b2f0e2054286c8f02d899e12376'
MODULES = Path(__file__).resolve().parent / 'native' / 'classic' / 'prebuilt'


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
