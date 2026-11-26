"""Strict bounded local inputs and immutable artifact identities for SR1."""
import hashlib
import json
import math
from pathlib import Path
import subprocess


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def write(path, value):
    with Path(path).open('xb') as f:
        f.write(encoded(value))


def _pairs(rows):
    d = {}
    for k, v in rows:
        require(k not in d, 'duplicate JSON key: '+k)
        d[k] = v
    return d


def read(path):
    path = Path(path)
    require(not any(p.is_symlink() for p in (path, *path.parents)), 'symlink input')
    require(path.is_file() and path.stat().st_size <= 16*1024**2, 'bounded regular input required')
    def constant(value):
        raise ValueError('nonfinite JSON: '+value)
    return json.loads(path.read_bytes(), object_pairs_hook=_pairs, parse_constant=constant)


def call(command, *, env=None):
    p = subprocess.run(list(map(str, command)), capture_output=True, timeout=180, env=env)
    require(p.returncode == 0, 'consumer refused: '+(p.stderr+p.stdout).decode(errors='replace')[-2000:])
    return json.loads(p.stdout, object_pairs_hook=_pairs)


def vector(value, count=3):
    require(type(value) is list and len(value) == count and
            all(type(v) in (int, float) and math.isfinite(v) for v in value), 'finite vector required')
    return value
