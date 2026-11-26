#!/usr/bin/env python3
"""Materialize Ball's reviewed build inputs, preserving the live shared checkout.

This copies exact pinned bytes for a contained development build. It does not
refresh the manifest, import subtrees, adopt source or change dependencies.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('ball-root','shared-root','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();manifest=json.loads((a.ball_root/'tools/shared-inputs.json').read_text())
    if hashlib.sha256(json.dumps(manifest['files'],sort_keys=True).encode()).hexdigest()!=manifest['snapshot_sha256']:
        p.error('reviewed manifest digest mismatch')
    a.output.mkdir(parents=True,exist_ok=False)
    for name,expected in manifest['files'].items():
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts:p.error('invalid manifest path')
        current=a.shared_root/relative
        raw=current.read_bytes() if current.is_file() and not current.is_symlink() else b''
        if hashlib.sha256(raw).hexdigest()!=expected:
            module='/'.join(relative.parts[:2])
            commits=[manifest.get('module_commits',{}).get(module),manifest['shared_commit']]
            for commit in dict.fromkeys(c for c in commits if c):
                result=subprocess.run(['git','-C',str(a.shared_root),'show',commit+':'+name],capture_output=True)
                if result.returncode==0 and hashlib.sha256(result.stdout).hexdigest()==expected:
                    raw=result.stdout;break
            else:p.error('reviewed bytes unavailable: '+name)
        target=a.output/relative;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb') as f:f.write(raw)
    subprocess.run(['python3','-B',str(a.ball_root/'scripts/verify_shared_inputs.py'),
                    '--shared-root',str(a.output)],check=True)


if __name__=='__main__':main()
