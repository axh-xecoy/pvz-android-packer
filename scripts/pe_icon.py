"""Read PE icon resources without starting the executable."""
import io
import struct
import zlib

PNG = b'\x89PNG\r\n\x1a\n'
RT_ICON, RT_GROUP_ICON = 3, 14
MAX_ENTRY = 4 * 1024 * 1024


def extract_icon(path):
    """Return PNG bytes for the best frame of the first usable icon group."""
    with path.open('rb') as stream:
        def at(offset, size):
            stream.seek(offset)
            data = stream.read(size)
            if len(data) != size:
                raise ValueError('truncated PE icon resources')
            return data

        pe, = struct.unpack('<I', at(0x3c, 4))
        header = at(pe, 24)
        if header[:4] != b'PE\0\0':
            raise ValueError('invalid PE signature')
        sections, = struct.unpack_from('<H', header, 6)
        optional_size, = struct.unpack_from('<H', header, 20)
        optional = at(pe + 24, optional_size)
        magic = struct.unpack_from('<H', optional)[0] if len(optional) >= 2 else None
        dd = {0x10b: 96, 0x20b: 112}.get(magic)
        if dd is None or len(optional) < dd:
            raise ValueError('invalid PE optional header')
        if struct.unpack_from('<I', optional, dd - 4)[0] <= 2:
            return None
        if len(optional) < dd + 24 or sections > 96:
            raise ValueError('invalid PE resource directory')
        root, extent = struct.unpack_from('<II', optional, dd + 16)
        if not root or not extent:
            return None
        ranges = []
        for i in range(sections):
            row = at(pe + 24 + optional_size + i * 40, 40)
            va, size, offset = struct.unpack_from('<III', row, 12)
            ranges.append((va, size, offset))

        def rva(addr, size):
            for va, raw_size, offset in ranges:
                if va <= addr and addr + size <= va + raw_size:
                    return at(offset + addr - va, size)
            raise ValueError('PE icon resource points outside mapped file data')

        def relative(offset, size):
            if offset > extent or size > extent - offset:
                raise ValueError('PE icon resource directory is out of bounds')
            return rva(root + offset, size)

        def directory(offset):
            named, ids = struct.unpack_from('<HH', relative(offset, 16), 12)
            if named + ids > 4096:
                raise ValueError('too many entries in PE icon resource directory')
            return tuple(struct.iter_unpack('<II', relative(offset + 16, (named + ids) * 8)))

        def records(kind):
            entry = types.get(kind, 0)
            return directory(entry & 0x7fffffff) if entry & 0x80000000 else ()

        def resources(entry):
            if not entry & 0x80000000:
                return
            for lang, leaf in directory(entry & 0x7fffffff):
                if leaf & 0x80000000:
                    continue
                addr, size = struct.unpack_from('<II', relative(leaf, 16))
                if 0 < size <= MAX_ENTRY:
                    yield lang, addr, size

        types = dict(directory(0))
        icons = dict(records(RT_ICON))
        for _, entry in records(RT_GROUP_ICON):
            for lang, addr, size in resources(entry):
                group = rva(addr, size)
                if len(group) < 6:
                    continue
                zero, kind, count = struct.unpack_from('<HHH', group)
                if zero != 0 or kind != 1 or not 0 < count <= 256 or len(group) < 6 + 14 * count:
                    continue
                frames = [group[6+i*14:20+i*14] for i in range(count)]
                frames.sort(key=_quality, reverse=True)
                for frame in frames:
                    expected, key = struct.unpack_from('<IH', frame, 8)
                    candidates = list(resources(icons.get(key, 0)))
                    candidates.sort(key=lambda row: row[0] != lang)
                    for _, icon_addr, length in candidates:
                        if expected != length:
                            continue
                        image = rva(icon_addr, length)
                        png = _decode_frame(frame, image)
                        if png is not None:
                            return png
    return None


def _quality(frame):
    return (frame[0] or 256) * (frame[1] or 256), struct.unpack_from('<H', frame, 6)[0]


def read_ico(data):
    """Read the largest usable frame, preferring greater color depth on ties."""
    if len(data) < 6:
        raise ValueError('truncated ICO header')
    reserved, kind, count = struct.unpack_from('<HHH', data)
    end = 6 + 16 * count
    if reserved or kind != 1 or not 1 <= count <= 256 or end > len(data):
        raise ValueError('invalid ICO directory')
    frames = [data[i:i + 16] for i in range(6, end, 16)]
    for frame in sorted(frames, key=_quality, reverse=True):
        size, offset = struct.unpack_from('<II', frame, 8)
        if not 0 < size <= MAX_ENTRY or offset < end or offset + size > len(data):
            continue
        png = _decode_frame(frame, data[offset:offset + size])
        if png is not None:
            return png
    raise ValueError('no usable ICO image')


def _decode_frame(frame, image):
    width, height = frame[0] or 256, frame[1] or 256
    if image.startswith(PNG):
        if len(image) >= 24 and struct.unpack_from('>II', image, 16) == (width, height):
            return image
        return None
    # Check bitmap dimensions before handing an untrusted DIB to a decoder.
    if len(image) < 12:
        return None
    dib_size, = struct.unpack_from('<I', image)
    if dib_size == 12:
        dib_width, dib_height = struct.unpack_from('<HH', image, 4)
    elif 40 <= dib_size <= len(image):
        dib_width, dib_height = struct.unpack_from('<ii', image, 4)
    else:
        return None
    if (dib_width, abs(dib_height)) != (width, height * 2):
        return None
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError('Windows bitmap icon requires Pillow (python -m pip install Pillow)') from exc
    ico = struct.pack('<HHH', 0, 1, 1) + frame[:12] + struct.pack('<I', 22) + image
    try:
        with Image.open(io.BytesIO(ico)) as decoded:
            if decoded.size != (width, height):
                return None
            output = io.BytesIO()
            decoded.convert('RGBA').save(output, 'PNG')
            return output.getvalue()
    except (OSError, ValueError, SyntaxError, struct.error):
        return None


def default_icon():
    """Neutral fallback, not the legacy game's icon."""
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
    rows = []
    for y in range(128):
        row = bytearray([0])
        for x in range(128):
            play = 47 <= x <= 91 and abs(y - 64) * 44 <= (91 - x) * 29
            row.extend((177, 245, 203) if play else (32, 61, 69))
        rows.append(row)
    return PNG + chunk(b'IHDR', struct.pack('>IIBBBBB', 128, 128, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b'')
