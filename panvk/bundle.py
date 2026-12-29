"""Maintainer tool. Build a self-contained runtime from the patched driver and pinned dependencies."""
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

BASE = Path(__file__).resolve().parents[1] / "scripts"
CACHE = BASE.parent / ".packager" / "panvk-r11"
DEBIAN = "https://deb.debian.org/debian/pool/main/"
# archive URL, SHA-256, exact payload file and runtime soname
INPUTS = (
    (DEBIAN + "w/wayland/libwayland-client0_1.21.0-1_arm64.deb",
     "ae390cc04c2eb1de90b9a6373505b22c730ada5e72daa50c507b7f99c12faf06",
     "libwayland-client.so.0.21.0", "libwayland-client.so.0"),
    (DEBIAN + "libx/libxshmfence/libxshmfence1_1.3-1_arm64.deb",
     "fa2edaae6902681ecd02534dcdf8389ac48714d3385d572cc17747160957acc8",
     "libxshmfence.so.1.0.0", "libxshmfence.so.1"),
    (DEBIAN + "libf/libffi/libffi8_3.4.4-1_arm64.deb",
     "80b5c36177dc0e29d531c7eddbed3cc7355cb490e49f8cfa5959572d161f27b3",
     "libffi.so.8.1.2", "libffi.so.8"),
    (DEBIAN + "libx/libxcb/libxcb-xfixes0_1.15-1_arm64.deb",
     "e6cfc1f2a68d4c7f0c10e8bf24ebab20d791ba96ec1ca70824ccd927f0fa9e21",
     "libxcb-xfixes.so.0.0.0", "libxcb-xfixes.so.0"),
)


def read_archive(url, digest):
    path = CACHE / url.rsplit("/", 1)[1]
    if path.is_file():
        data = path.read_bytes()
    else:
        print("Fetching", url)
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(64 << 20)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"PanVK checksum mismatch: {path}")
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
            tmp.write(data)
        os.replace(tmp.name, path)
    return data


def stage(directory, archive):
    notices = [b"JimVulkan/mali-panvk v1.7.0 (f43437501d) with local WSI sync-file fix.\n"
               b"https://github.com/JimVulkan/mali-panvk/tree/f43437501d8cd8c0733327adaf87d818d86ce64b"]
    with zipfile.ZipFile(archive) as z:
        prefix = "mali-panvk-glibc-27.0.0-devel/"
        driver = z.read(prefix + "libvulkan_panfrost.so")
        print("Driver SHA-256", hashlib.sha256(driver).hexdigest())
        (directory / "libvulkan_panfrost.so").write_bytes(driver)
        notices.append(z.read(prefix + "NOTICE.txt"))
    for url, digest, filename, soname in INPUTS:
        data = read_archive(url, digest)
        # Only the four exact, already authenticated Debian archives above.
        start = data.index(b"\xfd7zXZ", data.index(b"data.tar.xz"))
        with tarfile.open(fileobj=io.BytesIO(data[start:]), mode="r:xz") as tar:
            lib = tar.extractfile("./usr/lib/aarch64-linux-gnu/" + filename).read()
            package = url.rsplit("/", 1)[1].split("_")[0]
            notice = tar.extractfile("./usr/share/doc/" + package + "/copyright").read()
        (directory / soname).write_bytes(lib)
        notices.append(url.encode() + b"\n" + notice)
    (directory / "NOTICE.txt").write_bytes(b"\n\n".join(notices))

    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if not sdk:
        raise ValueError("Set ANDROID_HOME for the PanVK probe")
    prebuilt = Path(sdk) / "ndk/24.0.8215888/toolchains/llvm/prebuilt"
    tools = next(prebuilt.glob("*/bin"), None)
    if not tools:
        raise ValueError(f"Missing NDK tools in {prebuilt}")
    # Link against the same glibc and Vulkan loader used inside the guest.
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / "probe.o"
        glslc = prebuilt.parents[2] / "shader-tools" / tools.parent.name / "glslc"
        for stage in ("vert", "frag"):
            subprocess.run([glslc, "-mfmt=c", "-O", BASE / f"native/panvk-probe.{stage}",
                            "-o", Path(tmp) / f"{stage}.inc"], check=True)
        libs = [Path(tmp) / name for name in ("libvulkan.so.1.3.301", "libc.so.6")]
        rootfs = BASE.parent / "winlator/app/src/main/assets/rootfs.tzst"
        with subprocess.Popen(["zstd", "-dcq", rootfs], stdout=subprocess.PIPE) as zstd:
            with tarfile.open(fileobj=zstd.stdout, mode="r|") as tar:
                for member in tar:
                    for lib in libs:
                        if member.isfile() and member.name == "./usr/lib/" + lib.name:
                            lib.write_bytes(tar.extractfile(member).read())
            zstd.stdout.read()
            if zstd.wait():
                raise ValueError("Cannot unpack PanVK link inputs")
        subprocess.run([tools / "clang", "--target=aarch64-linux-android28", "-ffreestanding",
                        "-fno-stack-protector", "-fPIC", "-O2", "-I", tmp, "-c", BASE / "native/panvk-probe.c",
                        "-o", obj], check=True)
        subprocess.run([tools / "ld.lld", "-pie", "--dynamic-linker", "/lib/ld-linux-aarch64.so.1",
                        "-z", "max-page-size=16384", "-o", directory / "probe", obj, *libs], check=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path, help="driver.zip produced by build.sh")
    args = parser.parse_args()
    output = Path(__file__).with_name("runtime.zip")
    with tempfile.TemporaryDirectory() as tmp:
        stage(Path(tmp), args.archive)
        with zipfile.ZipFile(output, "w") as z:
            for path in sorted(Path(tmp).iterdir()):
                z.writestr(zipfile.ZipInfo(path.name), path.read_bytes(), zipfile.ZIP_DEFLATED, 9)
    print("Runtime SHA-256", hashlib.sha256(output.read_bytes()).hexdigest())
