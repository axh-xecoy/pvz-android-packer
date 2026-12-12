import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('runtime_configs', Path(__file__).with_name('prepare-runtime-configs.py'))
configs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(configs)


class RuntimeConfigsTest(unittest.TestCase):
    def test_icd_changes_only_package_path(self):
        original = b'{"file_format_version":"1.0.0","ICD":{"library_path":"' + configs.PREFIX + b'/lib/libvulkan.so","api_version":"1.3.0"}}'
        template = configs.replace_config(original, 'icd')
        for root in ('/data/data/com.xecoy.pvzhe/files/rootfs', '/data/user/10/com.xecoy.pvzhe/files/rootfs'):
            loaded = json.loads(configs.render_config(template, root))
            self.assertEqual(loaded['ICD']['library_path'], root + '/lib/libvulkan.so')
            self.assertEqual(loaded['ICD']['api_version'], '1.3.0')
        self.assertEqual(configs.render_config(template, configs.PREFIX.decode()), original)

    def test_refuse_unexpected_configs(self):
        for content, kind in [(b'foo', 'text'), (b'\0' + configs.PREFIX + b'/x', 'text'),
                              (b'{"not_ICD":"' + configs.PREFIX + b'/x"}', 'icd')]:
            with self.assertRaises(ValueError):
                configs.replace_config(content, kind)

    def test_root_cannot_inject_configuration(self):
        template = configs.TOKEN + b'/lib'
        for root in ('/tmp/rootfs', '/data/user/0/com.foo"x/files/rootfs', '/data/user/0/../com.foo/files/rootfs'):
            with self.assertRaises(ValueError):
                configs.render_config(template, root)


if __name__ == '__main__':
    unittest.main()
