"""Backup utilities never put credentials in command arguments or console output."""
import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit, unquote

def pg_run(binary, url, args, *, stdout=None, stdin=None):
    parsed = urlsplit(url.replace('postgresql+asyncpg:', 'postgresql:'))
    if parsed.scheme != 'postgresql' or not parsed.hostname or not parsed.path.strip('/'):
        raise ValueError('A PostgreSQL database URL is required')
    env = os.environ.copy()
    env.update(PGHOST=parsed.hostname, PGPORT=str(parsed.port or 5432), PGUSER=unquote(parsed.username or ''),
               PGPASSWORD=unquote(parsed.password or ''), PGDATABASE=unquote(parsed.path.strip('/')))
    executable = shutil.which(binary)
    if not executable:
        import sys
        suffix = '.exe' if os.name == 'nt' else ''
        folders = [Path(os.environ.get('PG_BIN', '')), Path(sys.prefix) / 'Library' / 'bin',
                   Path(__file__).resolve().parents[2] / '.conda' / 'gre-kb' / 'Library' / 'bin',
                   Path(sys.prefix) / 'bin']
        candidates = [folder / (binary + suffix) for folder in folders]
        candidate = next((path for path in candidates if path.is_file()), None)
        if candidate is None:
            raise RuntimeError(f'{binary} is not available; configure PG_BIN')
        executable = str(candidate)
    result = subprocess.run([executable, *args], env=env, stdout=stdout or subprocess.PIPE,
                            stdin=stdin, stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise RuntimeError(f'{binary} failed; inspect database permissions and service state (credentials suppressed)')
    return result.stdout

def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def private_directory(path):
    raw = Path(path).absolute()
    if raw.is_symlink():
        raise ValueError('Private storage cannot be a symbolic link')
    raw.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != 'nt' and raw.stat().st_mode & 0o077:
        raise ValueError('Private storage must have mode 0700')
    # On Windows the operator must provision an ACL restricted to the service account.
    return raw.resolve()
