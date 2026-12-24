"""Shared identity and pinned input rules for the Winlator runtime."""
import hashlib
import lzma
from pathlib import Path
import re

OLD = '/data/data/com.winlator/files/rootfs'
CMP_DIR = Path(__file__).resolve().parent / 'native' / 'box64-lab' / 'prebuilt'
CMP_ARCHIVE = '55719ea4f103bdfd0fd389bdb14e6d43015e4766150716f7521b78f25ee99bb8'
CMP_ELF = '20d3b3827f89829b355f39e48b3fbd3ca011025b6bcf146469a70188872f74d6'
SCAN_ARCHIVE = 'd47ed3caadb8a4959215bf0b0a6299a728f0c0f63ae849e811b3bbd4a97a388c'
SCAN_ELF = 'a1df401c51ef4e236648a95061db745131148939e460eb78917a30887429af5e'
BOX64_VARIANTS = ('cmp', 'scan')
CMP_LICENSE = '18731c3637a3dfc5859be67db7d315d438c531396a4ed15a9c88421b520e7883'
PINNED = {
    'rootfs.tzst': 'aeea2938cc63b0708cb2da999b5a0e3915229b6ab4eac13de061c87f34ffc1dc',
    'rootfs_patches.tzst': '49ab7a5158ef7ccff5ae96dfd539df48483454ed11c0d6788a4f95e0104c864a',
    'container_pattern.tzst': '8ae3a4fee33e86da26826395650bb07c6f49ce94629ea4b9442bc633b6b8ca33',
    'box64/box64-0.4.4.tzst': 'e1a34fed50bb38ef7fbf51ad5e5b9a76ec4c8178f9cfb4b9f6def0497f2f446c',
    'graphics_driver/gladio-1.1.tzst': '925a492ca58d4670271aabe6c6aaeef0df1e22932955025afb3fe23f26442ac3',
    'graphics_driver/gladio-1.1-pvz1.tzst': '970812e0ef6c5002f9eea4cce751d6a8cd1ca870a9a7c7b2875a108a5e44c513',
    'graphics_driver/gladio-1.1-pvz3.tzst': 'fe94be67547d9b902c42df6e346f950b99d5abd19de02b21d3466ddb865c525a',
    'graphics_driver/vortek-2.1.tzst': '505e5089371d8698184a3722d8672628b8ef1aa0a201efa6bf1f8d6163cc08cf',
    'graphics_driver/turnip-26.2.0.tzst': '1e5bd643d64b450960ea3208cc96599a4de577f178e9ba0843b1c37083ce50d2',
    'graphics_driver/virgl-23.1.9.tzst': '614b1edc8e47c57b2cbb2d96f9c7ab5f5b1a89038de618a58b2faf9c64380e09',
}


def alias_for(package):
    if not isinstance(package, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+', package):
        raise ValueError('invalid Android application ID')
    data_path = f'/data/data/{package}/'
    room = len(OLD) - len(data_path)
    if not 1 <= room <= 255 or package == 'com.winlator':
        raise ValueError('custom app.id must differ from com.winlator and fit in 23 ASCII characters')
    # Leave Android's actual files/, caches and database directories unchanged.
    return data_path + 'r' + '_' * (room - 1)


def cmp_runtime(package, variant='cmp'):
    """Only relocate the ELF interpreter in the tested, pinned Box64 build."""
    if variant not in BOX64_VARIANTS:
        raise ValueError('Invalid Box64 variant')
    compressed, original = (SCAN_ARCHIVE, SCAN_ELF) if variant == 'scan' else (CMP_ARCHIVE, CMP_ELF)
    archive = (CMP_DIR / f'box64-{variant}.xz').read_bytes()
    notice = (CMP_DIR / 'BOX64-LICENSE.txt').read_bytes()
    if hashlib.sha256(archive).hexdigest() != compressed or hashlib.sha256(notice).hexdigest() != CMP_LICENSE:
        raise ValueError(f'Invalid Box64 {variant} archive or license')
    image = lzma.decompress(archive)
    interp = (OLD + '/lib/ld-linux-aarch64.so.1').encode('ascii') + b'\0'
    if hashlib.sha256(image).hexdigest() != original or image.count(interp) != 1:
        raise ValueError(f'Invalid Box64 {variant} executable')
    if package != 'com.winlator':
        relocated = alias_for(package).encode('ascii') + interp[len(OLD):]
        image = image.replace(interp, relocated)
    return image, notice
