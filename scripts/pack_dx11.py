"""Detect linked 32-bit D3D11 renderers without loading any game code."""
from pathlib import Path
import re
import struct


def _imports(image):
    """Return (linked DLLs, imports D3D11 device creation) for ordinary PE32 imports."""
    def offset(rva, size):
        for base, length, pos in sections:
            if base <= rva and rva + size <= base + length:
                start = pos + rva - base
                if start + size <= len(image):
                    return start
        raise ValueError('unmapped RVA')

    def name(rva):
        start = offset(rva, 1)
        end = image.index(b'\0', start, start + 256)
        offset(rva, end - start + 1)
        return image[start:end]

    pe, = struct.unpack_from('<I', image, 60)
    sig, machine, count, opt, magic = struct.unpack_from('<4sHH12xH2xH', image, pe)
    if (image[:2] != b'MZ' or sig != b'PE\0\0' or machine != 0x14c or magic != 0x10b
            or not 1 <= count <= 96 or opt < 112):
        raise ValueError('not an x86 PE32 image')
    header = pe + 24
    directories, _, _, rva, size = struct.unpack_from('<5I', image, header + 92)
    if directories < 2 or not rva:
        return [], False
    sections = [struct.unpack_from('<III', image, header + opt + 40 * i + 12)
                for i in range(count)]
    linked = []
    creates_device = False
    for i in range(min(size // 20, 512)):
        lookup, dll, thunk = struct.unpack_from('<I8xII', image, offset(rva + 20 * i, 20))
        if not dll or not thunk:
            break
        library = name(dll).decode('ascii').lower()
        linked.append(library)
        if library == 'd3d11.dll':
            for j in range(512):
                entry, = struct.unpack_from('<I', image, offset((lookup or thunk) + 4 * j, 4))
                if not entry:
                    break
                if not entry & 0x80000000 and name(entry + 2) in (
                        b'D3D11CreateDevice', b'D3D11CreateDeviceAndSwapChain'):
                    creates_device = True
                    break
    return linked, creates_device


def detect(exe: Path, siblings: dict[str, Path], classic: bool):
    """Follow only reachable game-local imports. Never scan every DLL for API strings."""
    if siblings.keys() & {'dxgi.dll', 'd3d11.dll', 'ddraw.dll', 'd3dim700.dll'}:
        return None
    pending = [exe]
    visited = set()
    remaining = 128 << 20
    while pending and len(visited) < 24:
        module = pending.pop()
        if module in visited:
            continue
        visited.add(module)
        remaining -= module.stat().st_size
        if remaining < 0:
            return None
        image = module.read_bytes()
        try:
            linked, creates_device = _imports(image)
        except (struct.error, ValueError):
            continue
        pending.extend(siblings[n] for n in linked if n in siblings)
        if not creates_device:
            continue
        # A linked fallback may never run. For dual-renderer games require a
        # switch in an INI referenced by the module that actually creates D3D11.
        folded = image.lower()
        configs = []
        for key, path in siblings.items():
            if not key.endswith('.ini') or path.stat().st_size > 65536:
                continue
            if not any((key + '\0').encode(enc) in folded for enc in ('utf8', 'utf-16le')):
                continue
            data = path.read_bytes().removeprefix(b'\xef\xbb\xbf')
            sections = re.split(rb'(?im)^[ \t]*\[([^\]\r\n]+)\][^\r\n]*', data)
            matches = [s for n, s in zip(sections[1::2], sections[2::2]) if n.lower() == b'dx11']
            if matches:
                values = re.findall(rb'(?im)^[ \t]*enabled[ \t]*=([^;\r\n]*)', matches[0])
                if len(matches) != 1 or [v.strip() for v in values] != [b'1']:
                    return None
                configs.append(path.name)
        if len(configs) == 1:
            return {'config': configs[0]}
        if not classic and module == exe and not configs and b'ddraw.dll' not in folded:
            return {}
    return None
