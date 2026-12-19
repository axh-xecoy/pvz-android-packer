"""Shared identity and pinned input rules for the Winlator runtime."""
import re

OLD = '/data/data/com.winlator/files/rootfs'
PINNED = {
    'rootfs.tzst': 'aeea2938cc63b0708cb2da999b5a0e3915229b6ab4eac13de061c87f34ffc1dc',
    'rootfs_patches.tzst': '49ab7a5158ef7ccff5ae96dfd539df48483454ed11c0d6788a4f95e0104c864a',
    'container_pattern.tzst': '8ae3a4fee33e86da26826395650bb07c6f49ce94629ea4b9442bc633b6b8ca33',
    'box64/box64-0.4.4.tzst': 'e1a34fed50bb38ef7fbf51ad5e5b9a76ec4c8178f9cfb4b9f6def0497f2f446c',
    'graphics_driver/gladio-1.1.tzst': '925a492ca58d4670271aabe6c6aaeef0df1e22932955025afb3fe23f26442ac3',
    'graphics_driver/gladio-1.1-pvz1.tzst': '970812e0ef6c5002f9eea4cce751d6a8cd1ca870a9a7c7b2875a108a5e44c513',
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
