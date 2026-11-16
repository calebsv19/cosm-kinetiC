"""Real Make selection refuses drift even beside an already built target."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class SharedInputs(unittest.TestCase):
    def test_exact_override_and_cached_refusals(self):
        manifest = json.loads((ROOT / 'config/shared-inputs.json').read_text())
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            shared = base / 'shared'
            for name in manifest['files']:
                destination = shared / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / 'third_party/codework_shared' / name, destination)
            output = base / 'accepted'
            makefile = base / 'Makefile'
            makefile.write_text(f'include make/shared-roots.mk\nall: {output}\n{output}:\n\t@touch "$@"\n')
            def run():
                env = {k: v for k, v in os.environ.items() if k not in ('MAKEFLAGS', 'MFLAGS', 'MAKEOVERRIDES')}
                return subprocess.run(['make', '-s', '-f', str(makefile), 'all', f'SHARED_ROOT={shared}'], cwd=ROOT, env=env, capture_output=True, text=True)
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            before = output.stat().st_mtime_ns
            for module, header in [('core_headless_job','core_headless_job.h'), ('core_scene_view','core_scene_view.h'), ('core_screen_pick','core_screen_pick.h'), ('core_mesh_asset','core_mesh_asset.h'), ('core_mesh_preview','core_mesh_preview.h')]:
                with self.subTest(missing=module):
                    path = shared / 'core' / module / 'include' / header
                    contents = path.read_bytes()
                    path.unlink()
                    self.assertNotEqual(run().returncode, 0)
                    self.assertEqual(output.stat().st_mtime_ns, before)
                    path.write_bytes(contents)
            path = shared / 'core/core_base/include/core_base.h'
            contents = path.read_bytes()
            path.write_bytes(contents + b'\n/* changed but same version */\n')
            self.assertNotEqual(run().returncode, 0)
            path.write_bytes(contents)
            extra = shared / 'core/core_base/include/unreviewed.h'
            extra.write_text('/* unreviewed input */\n')
            self.assertNotEqual(run().returncode, 0)
            extra.unlink()
            self.assertEqual(run().returncode, 0)
            self.assertEqual(output.stat().st_mtime_ns, before)

if __name__ == '__main__':
    unittest.main()
