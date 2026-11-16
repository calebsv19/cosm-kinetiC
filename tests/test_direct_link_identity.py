"""Real direct-source Clang links retain source and external-linker ownership."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from build_outputs import receipt_path
from compiler_graph import direct_link_selection
spec=importlib.util.spec_from_file_location('fixture',ROOT/'tests/test_fisics_dependency_publication.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)

@unittest.skipUnless(sys.platform=='darwin','Darwin actual linker selection')
class DirectLink(unittest.TestCase):
    setUp=fixture.Publication.setUp
    make=fixture.Publication.make
    def library(self,directory,value):
        source=self.repo/directory/'value.c';source.write_text(f'int value(void){{return {value};}}\n')
        subprocess.run(['/usr/bin/clang','-c',str(source),'-o',str(source.with_suffix('.o'))],check=True)
        subprocess.run(['/usr/bin/ar','rcs',str(source.parent/'libfixture.a'),str(source.with_suffix('.o'))],check=True)
    def start(self):
        for n in ['one','two']:(self.repo/n).mkdir()
        self.library('two',1)
        (self.repo/'main.c').write_text('int value(void); int other(void); int main(void){return value()+other();}\n')
        (self.repo/'other.c').write_text('#include "value.h"\nint other(void){return VALUE-1;}\n')
        (self.repo/'Makefile').write_text('''all: build/probe
BUILD_DIR=build
UNAME_S=Darwin
CLANG=/usr/bin/clang
CC=$(CLANG)
CFLAGS=-std=c11
LIBS=-Lone -Ltwo -lfixture
CLANG_TARGET=build/probe
build/probe: main.c other.c
\tpython3 -B scripts/atomic_output.py --direct-dependencies -- $(CC) $(CFLAGS) main.c other.c $(LIBS) -o $@
include make/build-identity.mk
-include $(DEPS)
''')
        r=self.make();self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.binary=self.repo/'build/probe';self.dep=self.repo/'build/probe.inputs.d';self.manifest=self.repo/'build/probe.link-inputs.json'
    def run_value(self):return subprocess.run([str(self.binary)]).returncode
    def snapshot(self):
        paths=[self.binary,self.dep,self.manifest]
        return {p:p.read_bytes() for p in paths+[receipt_path(self.repo,p) for p in paths]}
    def test_archive_content_and_earlier_search_candidate_invalidate_then_noop(self):
        self.start();self.assertEqual(self.run_value(),1)
        selected=json.loads(self.manifest.read_text())['selection']
        self.assertIn(str(self.repo/'two/libfixture.a'),selected['selected'])
        self.assertIn(str(self.repo/'one/libfixture.a'),selected['absent'])
        self.assertFalse(any('driver-tmp' in p for p in selected['selected']))
        archive=self.repo/'two/libfixture.a';st=archive.stat();self.library('two',2);os.utime(archive,ns=(st.st_atime_ns,st.st_mtime_ns))
        r=self.make();self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(self.run_value(),2)
        self.library('one',3);r=self.make();self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(self.run_value(),3)
        before=self.snapshot();stamp=self.binary.stat().st_mtime_ns;r=self.make();self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(self.snapshot(),before);self.assertEqual(self.binary.stat().st_mtime_ns,stamp)
    def test_library_mutation_during_final_compile_preserves_all_predecessors(self):
        self.start();before=self.snapshot();wrapper=self.repo/'mutate.py'
        wrapper.write_text('import pathlib,subprocess,sys\na=sys.argv[1:];r=subprocess.call(["/usr/bin/clang",*a])\nif r==0 and any(x.endswith("actual.dep") for x in a):\n p=pathlib.Path("two/libfixture.a");p.write_bytes(p.read_bytes())\nsys.exit(r)\n')
        args=[sys.executable,'-B','scripts/atomic_output.py','--direct-dependencies','--',sys.executable,str(wrapper),'main.c','other.c','-Lone','-Ltwo','-lfixture','-o','build/probe']
        r=subprocess.run(args,cwd=self.repo,env=self.env,capture_output=True,text=True)
        self.assertNotEqual(r.returncode,0);self.assertIn('Linker inputs unconfirmed',r.stderr);self.assertEqual(self.snapshot(),before)
        self.assertEqual(len(list((self.repo/'build').glob('.probe.staging-*/link-input-hold.json'))),1)
    def test_missing_manifest_and_link_failure_preserve_source_dependency_pair(self):
        self.start();before=self.snapshot();data=self.manifest.read_bytes();self.manifest.unlink();r=self.make()
        self.assertNotEqual(r.returncode,0);self.assertIn('Missing bound linker manifest',r.stderr);self.assertEqual(self.binary.read_bytes(),before[self.binary]);self.manifest.write_bytes(data)
        # A restored predecessor must be re-recorded by its owner, not silently adopted.
        from build_outputs import record
        record(self.repo,self.manifest,'linker-inputs')
        (self.repo/'two/libfixture.a').unlink();before=self.snapshot();r=self.make()
        self.assertNotEqual(r.returncode,0);self.assertEqual(self.snapshot(),before)
    def test_private_generated_input_classification_refuses_unexpected_paths(self):
        temp=self.repo/'private';temp.mkdir();trace=self.repo/'trace.dep';output=self.repo/'build/out'
        for internal in [temp/'alien.a',temp/'nested/input.o',self.repo/'outside.o']:
            trace.write_bytes(b'\x00ld\0'+b'\x10'+str(internal).encode()+b'\0\x10/system/lib.tbd\0\x40'+str(output).encode()+b'\0')
            with self.assertRaisesRegex(ValueError,'Unclassified'):direct_link_selection(trace,self.repo,output,temp,1)
    def test_missing_both_sidecars_cannot_bypass_cached_output_admission(self):
        self.start();before=self.binary.read_bytes()
        self.dep.unlink();self.manifest.unlink()
        r=self.make();self.assertNotEqual(r.returncode,0);self.assertIn('Missing bound direct-source dependency',r.stderr)
        self.assertEqual(self.binary.read_bytes(),before)
        r=subprocess.run([sys.executable,'-B','scripts/atomic_output.py','--direct-dependencies','--','/usr/bin/clang','main.c','other.c','-Ltwo','-lfixture','-o','build/probe'],cwd=self.repo,env=self.env,capture_output=True,text=True)
        self.assertNotEqual(r.returncode,0);self.assertIn('Missing bound compiler dependency',r.stderr);self.assertEqual(self.binary.read_bytes(),before)
    def test_caller_secondary_output_refused(self):
        self.start();before=self.snapshot()
        r=subprocess.run([sys.executable,'-B','scripts/atomic_output.py','--direct-dependencies','--','/usr/bin/clang','main.c','other.c','-Wl,-map,unowned.map','-o','build/probe'],cwd=self.repo,env=self.env,capture_output=True,text=True)
        self.assertNotEqual(r.returncode,0);self.assertIn('secondary link outputs',r.stderr);self.assertFalse((self.repo/'unowned.map').exists());self.assertEqual(self.snapshot(),before)
    def test_dynamic_library_framework_and_separate_search_arguments(self):
        self.start()
        r=subprocess.run([sys.executable,'-B','scripts/atomic_output.py','--direct-dependencies','--','/usr/bin/clang','-std=c11','-Werror','-dynamiclib','main.c','other.c','-framework','Accelerate','-L','two','-l','fixture','-o','build/library.dylib'],cwd=self.repo,env=self.env,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        manifest=json.loads((self.repo/'build/library.dylib.link-inputs.json').read_text())
        self.assertTrue(any('Accelerate.framework' in p for p in manifest['selection']['selected']))
        self.assertTrue((self.repo/'build/library.dylib.inputs.d').is_file())

if __name__=='__main__':unittest.main()
