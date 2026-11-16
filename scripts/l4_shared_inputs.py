#!/usr/bin/env python3
"""Verify the reviewed direct-source dependency snapshot; never refresh implicitly."""
import argparse
import hashlib
import json
from pathlib import Path

def inventory(root, modules):
    files = {}
    for module in modules:
        base = root / module
        candidates = [base / 'VERSION', base / 'Makefile']
        for sub in ('src', 'include', 'shaders'):
            if (base / sub).exists(): candidates += list((base / sub).rglob('*'))
        # cJSON is compiled directly, without the normal module layout.
        if module in ('shape/external/cjson', 'assets/fonts', 'shape/ShapeLib', 'shape/geo', 'timer_hud/external'): candidates += list(base.glob('*'))
        for f in sorted(set(candidates)):
            if f.is_file(): files[str(f.relative_to(root))] = hashlib.sha256(f.read_bytes()).hexdigest()
    return files

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--shared-root', type=Path, required=True)
    a = p.parse_args()
    manifest = json.loads((Path(__file__).resolve().parent.parent / 'config/shared-inputs.json').read_text())
    if hashlib.sha256(json.dumps(manifest['files'], sort_keys=True).encode()).hexdigest() != manifest['snapshot_sha256']:
        raise SystemExit('Shared input manifest digest mismatch')
    actual = inventory(a.shared_root, manifest['modules'])
    wanted = manifest['files']
    changed = sorted(k for k in actual.keys() | wanted.keys() if actual.get(k) != wanted.get(k))
    if changed: raise SystemExit('Shared input drift requires review: ' + ', '.join(changed[:12]))
    print(f"Shared input parity passed: {len(actual)} files; snapshot {manifest['snapshot_sha256']}")

if __name__ == '__main__': main()
