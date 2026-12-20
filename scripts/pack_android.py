"""Android toolchain discovery and checks on the final, signed APK."""
from dataclasses import dataclass
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import zipfile


@dataclass(frozen=True)
class AndroidTools:
    java: Path
    keytool: Path
    aapt: Path
    signer: Path

    @property
    def zipalign(self):
        return self.aapt.with_name("zipalign" + self.aapt.suffix)


def discover(repo, custom=False):
    local = repo / "winlator/local.properties"
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if local.is_file():
        for line in local.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("sdk.dir="):
                sdk = line.split("=", 1)[1].strip().replace("\\:", ":").replace("\\\\", "\\")
    if not sdk:
        raise ValueError("set ANDROID_HOME or sdk.dir in winlator/local.properties")
    sdk = Path(sdk)
    exe = ".exe" if os.name == "nt" else ""
    home = os.environ.get("JAVA_HOME")
    if not home and not shutil.which("java"):
        raise ValueError("set JAVA_HOME to a JDK 21 installation")
    java = Path(home) / "bin" / ("java" + exe) if home else Path(shutil.which("java")).resolve()
    build = sdk / "build-tools/35.0.0"
    tools = AndroidTools(java, java.with_name("keytool" + exe), build / ("aapt2" + exe), build / "lib/apksigner.jar")
    required = [tools.java, tools.keytool, tools.aapt, tools.signer, tools.zipalign, sdk / "platforms/android-35/android.jar",
                sdk / "ndk/24.0.8215888/source.properties", sdk / "cmake/3.22.1/bin" / ("cmake" + exe),
                repo / "winlator/gradle/wrapper/gradle-wrapper.jar"]
    missing = [str(path) for path in required if not path.is_file()]
    if custom and not shutil.which("zstd"):
        missing.append("zstd on PATH")
    if missing:
        raise ValueError("missing build tools: " + ", ".join(missing))
    result = subprocess.run([java, "-version"], capture_output=True, check=True)
    version = re.search(rb'version "([0-9]+)', result.stderr + result.stdout)
    if not version or not 17 <= int(version[1]) <= 24:
        raise ValueError("select JDK 21 via JAVA_HOME for this Gradle wrapper")
    return tools


def signing_certificate(tools, env):
    # keytool reads the password from the environment. Never include it in argv.
    command = [tools.keytool, "-exportcert", "-keystore", env["KEYSTORE_PATH"],
               "-alias", env["KEY_ALIAS"], "-storepass:env", "KEYSTORE_PASS"]
    result = subprocess.run(command, env=env, capture_output=True, stdin=subprocess.DEVNULL)
    if result.returncode or not result.stdout:
        raise ValueError("cannot read signing certificate, check keystore, alias and password")
    return hashlib.sha256(result.stdout).hexdigest()


def inspect_apk(tools, apk):
    report = subprocess.check_output([tools.java, "-jar", tools.signer, "verify", "--print-certs", apk],
                                     encoding="utf-8", errors="replace")
    certificates = re.findall(r"^Signer #\d+ certificate SHA-256 digest: ([0-9a-fA-F]{64})\s*$", report, re.M)
    if len(certificates) != 1:
        raise ValueError("expected exactly one verified APK signing certificate")
    badging = subprocess.check_output([tools.aapt, "dump", "badging", apk], encoding="utf-8")
    package = re.search(r"^package: name='([^']+)' versionCode='(\d+)' versionName='(.*?)'(?= \w+=|\s*$)",
                        badging, re.M)
    if not package:
        raise ValueError("cannot read Android package ID and versions from APK")
    return dict(id=package[1], versionCode=int(package[2]), versionName=package[3],
                certificateSha256=certificates[0].lower())


def check_identity(actual, app, expected_certificate):
    if any(actual[k] != app[k] for k in ("id", "versionCode", "versionName")):
        raise ValueError("signed Android manifest differs from requested app ID or version")
    if expected_certificate and actual["certificateSha256"] != expected_certificate:
        raise ValueError("APK signing certificate differs from the configured release key")


PAGE_16K = 16384
PT_LOAD = 1
PT_GNU_RELRO = 0x6474e552
PF_W = 2


def underaligned_arm64(apk):
    """Check host AArch64 LOAD mappings and trailing RELRO pages, not Wine assets."""
    result = []
    found = False
    with zipfile.ZipFile(apk) as archive:
        for path in archive.namelist():
            if not path.startswith("lib/arm64-v8a/") or not path.endswith(".so"):
                continue
            found = True
            with archive.open(path) as lib:
                header = lib.read(64)
                if (len(header) < 64 or header[:6] != b"\x7fELF\x02\x01"
                        or struct.unpack_from("<H", header, 18)[0] != 183):
                    raise ValueError(f"invalid ARM64 ELF header: {path}")
                offset, = struct.unpack_from("<Q", header, 32)
                size, count = struct.unpack_from("<HH", header, 54)
                if size != 56 or offset < 64 or offset + size * count > archive.getinfo(path).file_size:
                    raise ValueError(f"invalid ELF program header table: {path}")
                lib.seek(offset)
                segments = list(struct.iter_unpack("<II6Q", lib.read(size * count)))
            loads = [s for s in segments if s[0] == PT_LOAD]
            if not loads:
                raise ValueError(f"missing ELF LOAD segment: {path}")
            if any(align < PAGE_16K or align & (align - 1) or (start - address) % align
                   for _, _, start, address, _, _, _, align in loads):
                result.append(Path(path).name)
                continue
            # mprotect rounds RELRO up to a full page. A later writable
            # section in the same LOAD must not occupy that trailing page.
            for kind, _, _, address, _, _, length, _ in segments:
                end = address + length
                if kind == PT_GNU_RELRO and length and end % PAGE_16K and any(
                        flags & PF_W and base <= address and end < base + mem
                        for _, flags, _, base, _, _, mem, _ in loads):
                    result.append(Path(path).name)
                    break
    if not found:
        raise ValueError("missing ARM64 native libraries in APK")
    return sorted(result)


def verify_alignment(tools, apk):
    errors = underaligned_arm64(apk)
    if errors:
        raise ValueError("ARM64 ELF 16 KB alignment failed (LOAD or RELRO): " + ", ".join(errors))
    check = subprocess.run([tools.zipalign, "-c", "-P", "16", "4", apk], capture_output=True)
    if check.returncode:
        raise ValueError("APK ZIP alignment failed: zipalign -c -P 16 4")
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check the packer's Android build tools without running Gradle.")
    parser.add_argument("--custom-id", action="store_true", help="also require zstd for custom package names")
    args = parser.parse_args()
    try:
        tools = discover(Path(__file__).resolve().parent.parent, args.custom_id)
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        sys.exit(f"Android environment: {exc}")
    print(f"Android SDK 35, NDK 24 and CMake 3.22.1 found.\nJava: {tools.java}\naapt2: {tools.aapt}")
    print("zstd:", shutil.which("zstd") or "not found (needed for custom app.id)")
