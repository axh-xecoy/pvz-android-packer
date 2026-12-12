from pathlib import Path
import tempfile
import unittest

from pack_signing import release_env


class PackSigningTest(unittest.TestCase):
    def test_default_dotenv_with_env_override_and_relative_keystore(self):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t)
            key = repo / 'key dir/test.p12'
            key.parent.mkdir()
            key.touch()
            (repo / '.env').write_text('KEYSTORE_PATH="key dir/test.p12"\nKEYSTORE_PASS="a # b"\nKEY_ALIAS=test # comment\nKEY_PASS=old\n', encoding='utf8')
            env = release_env(repo, environ={'KEY_PASS': 'new', 'KEEP': '1'})
            self.assertEqual(env['KEYSTORE_PATH'], str(key.resolve()))
            self.assertEqual(env['KEYSTORE_PASS'], 'a # b')
            self.assertEqual(env['KEY_ALIAS'], 'test')
            self.assertEqual(env['KEY_PASS'], 'new')
            self.assertEqual(env['KEEP'], '1')

    def test_old_names_remain_compatible(self):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t)
            key = repo / 'test.p12'
            key.touch()
            env = release_env(repo, environ={'GAME_PACK_KEYSTORE': 'test.p12', 'GAME_PACK_KEY_ALIAS': 'test',
                            'GAME_PACK_STORE_PASSWORD': 'a', 'GAME_PACK_KEY_PASSWORD': 'a'}, cwd=repo)
            self.assertEqual(env['KEYSTORE_PATH'], str(key.resolve()))
            self.assertNotIn('GAME_PACK_STORE_PASSWORD', env)

    def test_missing_or_invalid_signing_fails_without_revealing_values(self):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t)
            with self.assertRaisesRegex(ValueError, 'KEYSTORE_PATH') as exc:
                release_env(repo, environ={'KEY_PASS': 'secret'})
            self.assertNotIn('secret', str(exc.exception))
            with self.assertRaisesRegex(ValueError, 'dotenv file'):
                release_env(repo, repo, environ={})


if __name__ == '__main__':
    unittest.main()
