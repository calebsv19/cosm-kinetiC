"""Actual frozen-compiler graphs use the existing ownership/receipt transaction."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMPILER = Path(os.environ.get('PHYSICS_L4_FISICS', '/Users/calebsv/Desktop/CodeWork/docs/private_program_docs/fisiCs/audits/2026-11-14_codec_color_cast/recovery/fisics-candidate16'))

class Publication(unittest.TestCase):
    def setUp(self):
        self.assertEqual(hashlib.sha256(COMPILER.read_bytes()).hexdigest(), 'b6bab31cfd3d9cff22a8d92a66df112edfbf71fdda83964b90cfd5fec888a58f')
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        (self.repo/'scripts').mkdir(); (self.repo/'make').mkdir(); (self.repo/'build').mkdir()
        for p in (ROOT/'scripts').glob('*.py'): shutil.copy2(p, self.repo/'scripts'/p.name)
        shutil.copy2(ROOT/'make/build-identity.mk', self.repo/'make/build-identity.mk')
        (self.repo/'probe.c').write_text('#include "value.h"\nint value(void){return VALUE;}\n')
        (self.repo/'value.h').write_text('#define VALUE 1\n')
        (self.repo/'Makefile').write_text(f'''all: build/probe.o
BUILD_DIR=build
CC=/usr/bin/clang
CLANG=/usr/bin/clang
FISICS={COMPILER}
OBJS=build/probe.o
FISICS_OBJS=build/probe.o
DEPS=build/probe.d
build/probe.o: probe.c
\tpython3 -B scripts/atomic_output.py --fisics-dependencies -- $(FISICS) --compat=gnu -c $< -o $@
include make/build-identity.mk
-include $(DEPS)
''')
        self.env = {k:v for k,v in os.environ.items() if k not in ('MAKEFLAGS','MFLAGS','MAKEOVERRIDES','PHYSICS_SIM_BUILD_OWNER_ROOT','PHYSICS_SIM_BUILD_HIERARCHY_FDS')}
    def make(self):
        return subprocess.run(['make','-s'], cwd=self.repo, env=self.env, capture_output=True, text=True)
    def test_actual_graph_header_invalidation_and_noop(self):
        p=self.make(); self.assertEqual(p.returncode,0,p.stderr)
        obj=self.repo/'build/probe.o'; before=obj.read_bytes(); stamp=obj.stat().st_mtime_ns
        self.assertIn('value.h',(self.repo/'build/probe.d').read_text())
        p=self.make(); self.assertEqual(p.returncode,0,p.stderr); self.assertEqual(obj.stat().st_mtime_ns,stamp)
        h=self.repo/'value.h'; info=h.stat(); h.write_text('#define VALUE 2\n'); os.utime(h,ns=(info.st_atime_ns,info.st_mtime_ns))
        p=self.make(); self.assertEqual(p.returncode,0,p.stderr); self.assertNotEqual(obj.read_bytes(),before)
    def test_screen_pick_recipe_builds_owned_object_and_tracks_header(self):
        lines=(ROOT/'make/rules-build.mk').read_text().splitlines()
        index=lines.index('$(FISICS_BUILD_DIR)/core_screen_pick/%.o: $(CORE_SCREEN_PICK_DIR)/src/%.c')
        rule='\n'.join(lines[index:index+3])+'\n'
        (self.repo/'src').mkdir()
        shutil.copy2(self.repo/'probe.c',self.repo/'src/probe.c')
        shutil.copy2(self.repo/'value.h',self.repo/'src/value.h')
        output='build/fisics/core_screen_pick/probe.o'
        (self.repo/'Makefile').write_text(f'''all: {output}
BUILD_DIR=build
FISICS_BUILD_DIR=build/fisics
CORE_SCREEN_PICK_DIR=.
CC=/usr/bin/clang
CLANG=/usr/bin/clang
FISICS={COMPILER}
FISICS_FLAGS=-std=c11 --compat=gnu
FISICS_OBJS={output}
DEPS={output[:-2]}.d
'''+rule+'include make/build-identity.mk\n-include $(DEPS)\n')
        p=self.make();self.assertEqual(p.returncode,0,p.stdout+p.stderr)
        obj=self.repo/output;before=obj.read_bytes();stamp=obj.stat().st_mtime_ns
        p=self.make();self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(obj.stat().st_mtime_ns,stamp)
        header=self.repo/'src/value.h';info=header.stat();header.write_text('#define VALUE 2\n');os.utime(header,ns=(info.st_atime_ns,info.st_mtime_ns))
        p=self.make();self.assertEqual(p.returncode,0,p.stderr);self.assertNotEqual(obj.read_bytes(),before)
    def test_missing_malformed_and_compile_failure_preserve_then_retry(self):
        p=self.make(); self.assertEqual(p.returncode,0,p.stderr)
        def snapshot(): return {str(p.relative_to(self.repo)):p.read_bytes() for p in (self.repo/'build').rglob('*') if p.is_file() and '.staging-' not in str(p)}
        before=snapshot()
        for mode in ('missing','malformed','failure'):
            wrapper=self.repo/'wrapper.py'; wrapper.write_text('import subprocess,sys,pathlib\na=sys.argv[1:]\n'+f'c=subprocess.call([{str(COMPILER)!r},*a])\n'+f'mode={mode!r}\n'+'o=pathlib.Path(a[a.index("-o")+1])\nif c==0 and o.name!="discovery.o":\n g=pathlib.Path(a[a.index("--emit-deps-json")+1])\n if mode=="missing":g.unlink()\n elif mode=="malformed":g.write_text("{}")\n else:c=7\nsys.exit(c)\n')
            p=subprocess.run([sys.executable,'-B','scripts/atomic_output.py','--fisics-dependencies','--',sys.executable,str(wrapper),'--compat=gnu','-c','probe.c','-o','build/probe.o'],cwd=self.repo,env=self.env,capture_output=True,text=True)
            self.assertNotEqual(p.returncode,0,mode); self.assertEqual(snapshot(),before,mode)
        p=self.make(); self.assertEqual(p.returncode,0,p.stderr)

if __name__=='__main__':unittest.main()
