import importlib.util
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('device_smoke', Path(__file__).with_name('verify-device.py'))
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


class DeviceGuardTest(unittest.TestCase):
    def test_files_checked_are_exact_install_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            v1, v2 = Path(tmp) / 'v1.apk', Path(tmp) / 'v2.apk'
            v1.write_bytes(b'one')
            v2.write_bytes(b'two')
            args = SimpleNamespace(v1=v1, v2=v2, aapt2='aapt2', apksigner='apksigner')
            def device(_, apks, pack_id):
                self.assertEqual([p.read_bytes() for p in apks], [b'one', b'two'])
                self.assertEqual(pack_id, 'pack')
                self.assertNotEqual(apks[0], v1)
            with patch.object(smoke, 'check_apk', return_value='pack'), patch.object(smoke, 'signer', return_value='sig'), patch.object(smoke, 'run_device', side_effect=device) as run:
                smoke.run(args)
                run.assert_called_once()
            with patch.object(smoke, 'check_apk', return_value='pack'), patch.object(smoke, 'signer', side_effect=['sig', 'other']), patch.object(smoke, 'run_device') as run:
                with self.assertRaisesRegex(ValueError, 'different signing certificate'):
                    smoke.run(args)
                run.assert_not_called()

    def test_installed_experiment_or_wrong_arch_never_reaches_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(serial='isolated', adb='adb', evidence=Path(tmp) / 'evidence')
            for outputs, error in [([b'x86_64\n'], 'ARM64'),
                                   ([b'arm64-v8a\n', b'package:com.xecoy.pvzhe\n'], 'already installed')]:
                with patch.object(smoke.subprocess, 'run', side_effect=[subprocess.CompletedProcess([], 0, o, b'') for o in outputs]) as run:
                    with self.assertRaisesRegex(ValueError, error):
                        smoke.run_device(args, [Path('v1.apk'), Path('v2.apk')], 'pack')
                    self.assertTrue(all('install' not in call.args[0] for call in run.call_args_list))
                    self.assertFalse(args.evidence.exists())


if __name__ == '__main__':
    unittest.main()
