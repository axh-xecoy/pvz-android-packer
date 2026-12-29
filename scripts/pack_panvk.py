"""Offline PanVK runtime for automatically detected dual-renderer games."""
import hashlib
import io
from pathlib import Path
import zipfile

ARCHIVE = Path(__file__).resolve().parents[1] / "panvk/runtime.zip"
SHA256 = "f19e44ff2d3cddbe54bdcd7e28ef122b710b7d15b65f56f6a56a635d14687dc3"
FILES = ("libvulkan_panfrost.so", "libwayland-client.so.0", "libxcb-xfixes.so.0",
         "libxshmfence.so.1", "libffi.so.8", "probe", "NOTICE.txt")


def runtime_bytes():
    data = ARCHIVE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError(f"PanVK checksum mismatch: {ARCHIVE}")
    return data


def stage(directory):
    with zipfile.ZipFile(io.BytesIO(runtime_bytes())) as archive:
        directory.mkdir()
        for name in FILES:
            (directory / name).write_bytes(archive.read(name))
