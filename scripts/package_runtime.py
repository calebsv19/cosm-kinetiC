"""Immutable packaged workers; mutable execution evidence stays outside the package."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

MANIFEST = 'coupling_payload.json'

def verify(root):
    root = Path(root).resolve()
    manifest = json.loads((root / MANIFEST).read_text())
    if manifest.get('schema') != 'physics_sim_coupling_payload/v1':
        raise ValueError('Unsupported coupling package inventory')
    for name, expected in manifest['files'].items():
        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Package inventory path escapes root')
        path = root / relative
        if any(p.is_symlink() for p in (path, *path.parents) if p != root.parent):
            raise ValueError('Package payload symlink')
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('Package payload mismatch: ' + name)
    return manifest

def external(root, value):
    path = Path(os.path.abspath(value))
    if path.is_relative_to(root) or root.is_relative_to(path):
        raise ValueError('Package runtime/output must be outside the package')
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Package runtime/output symlink')
    return path

@contextmanager
def execution(root, worker):
    manifest = verify(root)
    name = str(worker.relative_to(root))
    if name not in manifest['workers'].values() or name not in manifest['files']:
        raise ValueError('Worker is not declared by this package')
    with execution_lock(root) as descriptors:
        yield descriptors
        if verify(root) != manifest:
            raise ValueError('Package inventory changed during execution')


def desktop_bundle(repo):
    if (sys.platform == 'darwin' and repo == Path(__file__).resolve().parents[1]
            and repo.name == 'Resources' and repo.parent.name == 'Contents'
            and repo.parent.parent.suffix == '.app'):
        return repo.parent.parent
    return None


@contextmanager
def desktop_execution(root, worker):
    app = desktop_bundle(root)
    if app is None or worker != app / 'Contents/MacOS/physics_sim_open_atmosphere_worker':
        raise ValueError('Select the open-atmosphere worker sealed in this desktop bundle')
    if worker.resolve(strict=True) != worker or not worker.is_file() or not os.access(worker, os.X_OK):
        raise ValueError('Bundled open-atmosphere worker must be a regular executable')
    external(app, os.environ['PHYSICS_SIM_EXPERIMENT_ROOT'])
    def verify_signature():
        result = subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(app)],
                                capture_output=True, text=True)
        if result.returncode:
            raise ValueError('Bundled Chemistry signature verification failed: ' + result.stderr.strip())


    with execution_lock(app) as descriptors:
        verify_signature()
        yield descriptors
        verify_signature()


@contextmanager
def execution_lock(root):
    value = os.environ.get('PHYSICS_SIM_PACKAGE_RUNTIME_ROOT')
    if not value or not Path(value).is_absolute():
        raise ValueError('Set an absolute PHYSICS_SIM_PACKAGE_RUNTIME_ROOT outside the package')
    runtime = external(root, value)
    runtime.mkdir(parents=True, exist_ok=True)
    fd = os.open(runtime / 'package-execution.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        yield (fd,)
    finally:
        os.close(fd)
