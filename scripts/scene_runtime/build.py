#!/usr/bin/env python3
"""Build only the local bundle bridge, with existing atomic dependency capture."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--shared-root', type=Path, required=True)
    p.add_argument('--sanitize', action='store_true')
    a = p.parse_args()
    out, shared = a.output.absolute(), a.shared_root.resolve()
    if out != out.resolve() or not out.is_relative_to(ROOT / 'build') or out.exists():
        p.error('fresh physical directory inside selected checkout/build required')
    out.mkdir(parents=True)
    core = shared / 'core'
    names = ['core_base', 'core_io', 'core_object', 'core_units', 'core_scene', 'core_scene_compile']
    sources = [core / n / 'src' / (n + '.c') for n in names[:-1]]
    sources += sorted((core / 'core_scene_compile/src').glob('*.c'))
    flags = ['-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-ffp-contract=off']
    if a.sanitize:
        flags += ['-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
    flags += ['-I' + str(core/n/'include') for n in names]
    flags += shlex.split(subprocess.check_output(['pkg-config', '--cflags', 'json-c'], text=True))
    libs = shlex.split(subprocess.check_output(['pkg-config', '--libs', 'json-c'], text=True))
    command = [sys.executable, '-B', str(ROOT/'scripts/atomic_output.py'), '--direct-dependencies', '--',
               'clang', *flags, str(Path(__file__).with_name('bundle_tool.c')), *map(str, sources),
               '-lm', *libs, '-o', str(out/'scene_bundle_tool')]
    (out/'command.json').write_text(json.dumps(command, indent=2)+'\n')
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
