"""Resolve Android signing variables without executing or logging a dotenv file."""
import os
from pathlib import Path
import re

CANONICAL = ('KEYSTORE_PATH', 'KEYSTORE_PASS', 'KEY_ALIAS', 'KEY_PASS')
COMPAT = ('GAME_PACK_KEYSTORE', 'GAME_PACK_STORE_PASSWORD', 'GAME_PACK_KEY_ALIAS', 'GAME_PACK_KEY_PASSWORD')


def read_env(path):
    entries = {}
    with path.open(encoding='utf-8-sig') as f:
        for line_number, raw in enumerate(f, 1):
            line = raw.strip()
            if not line or line.startswith('#'):
                continue
            match = re.fullmatch(r'(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*)', line)
            if not match:
                raise ValueError(f'Invalid signing .env entry at line {line_number}')
            key, value = match.groups()
            if key not in CANONICAL + COMPAT:
                continue
            if key in entries:
                raise ValueError(f'Duplicate signing variable {key} at line {line_number}')
            if value.startswith(('"', "'")):
                quote = value[0]
                suffix = re.fullmatch(re.escape(quote) + r'(.*)' + re.escape(quote) + r'\s*(?:#.*)?', value)
                if not suffix:
                    raise ValueError(f'Unclosed quoted signing value for {key} at line {line_number}')
                value = suffix[1]
            else:
                value = re.split(r'\s+#', value, maxsplit=1)[0].rstrip()
            entries[key] = value
    return entries


def release_env(repo, env_file=None, environ=None, cwd=None):
    environ = os.environ if environ is None else environ
    cwd = Path.cwd() if cwd is None else cwd
    if env_file is None:
        env_file = repo / '.env'
    else:
        env_file = env_file.resolve(strict=True)
        if not env_file.is_file():
            raise ValueError('--signing-env must point to a dotenv file')
    loaded = read_env(env_file) if env_file.is_file() else {}
    if any(key in environ for key in CANONICAL):
        keys = CANONICAL
    elif any(key in environ for key in COMPAT):
        keys = COMPAT
    else:
        keys = CANONICAL if any(key in loaded for key in CANONICAL) or not loaded else COMPAT
    values = {key: environ[key] if key in environ else loaded.get(key, '') for key in keys}
    missing = [key for key, value in values.items() if not value.strip()]
    if missing:
        raise ValueError('Missing Android release signing variables: ' + ', '.join(missing))
    if any('\0' in value for value in values.values()):
        raise ValueError('Invalid NUL character in Android signing configuration')
    path = Path(values[keys[0]]).expanduser()
    if not path.is_absolute():
        parent = cwd if keys[0] in environ else env_file.parent
        path = parent / path
    if not path.is_file():
        raise ValueError('Configured Android signing keystore is not a readable file')
    values[keys[0]] = str(path.resolve())
    child_env = {k: v for k, v in environ.items() if k not in CANONICAL + COMPAT}
    child_env.update(zip(CANONICAL, (values[key] for key in keys)))
    return child_env
