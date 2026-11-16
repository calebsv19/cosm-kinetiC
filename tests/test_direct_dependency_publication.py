"""Multi-source and system-header invalidation through owned publication."""
import importlib.util
import os
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('fixture',ROOT/'tests/test_fisics_dependency_publication.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)

class Direct(unittest.TestCase):
    setUp=fixture.Publication.setUp
    make=fixture.Publication.make
    def test_actual_multisource_system_header_and_preserved_time(self):
        (self.repo/'sdk').mkdir();h=self.repo/'sdk/system_value.h';h.write_text('#define VALUE 1\n')
        (self.repo/'first.c').write_text('#include <system_value.h>\nint value(void){return VALUE;}\n')
        (self.repo/'main.c').write_text('int value(void); int main(void){return value();}\n')
        (self.repo/'Makefile').write_text('''all: build/probe
BUILD_DIR=build
CC=/usr/bin/clang
CLANG=/usr/bin/clang
CLANG_TARGET=build/probe
DEPS=build/probe.inputs.d
build/probe: first.c main.c
\tpython3 -B scripts/atomic_output.py --direct-dependencies -- $(CC) -isystem sdk first.c main.c -o $@
include make/build-identity.mk
-include $(DEPS)
''')
        r=self.make();self.assertEqual(r.returncode,0,r.stderr)
        dep=(self.repo/'build/probe.inputs.d').read_text()
        for name in ['first.c','main.c','system_value.h']:self.assertIn(name,dep)
        binary=self.repo/'build/probe';before=binary.read_bytes();stamp=binary.stat().st_mtime_ns
        r=self.make();self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(binary.stat().st_mtime_ns,stamp)
        st=h.stat();h.write_text('#define VALUE 2\n');os.utime(h,ns=(st.st_atime_ns,st.st_mtime_ns))
        r=self.make();self.assertEqual(r.returncode,0,r.stderr);self.assertNotEqual(binary.read_bytes(),before)
        before=binary.read_bytes();d=(self.repo/'build/probe.inputs.d').read_bytes()
        h.write_text('#error intentional refusal\n');r=self.make();self.assertNotEqual(r.returncode,0);self.assertEqual(binary.read_bytes(),before);self.assertEqual((self.repo/'build/probe.inputs.d').read_bytes(),d)
        h.write_text('#define VALUE 2\n');r=self.make();self.assertEqual(r.returncode,0,r.stderr)

if __name__=='__main__':unittest.main()
