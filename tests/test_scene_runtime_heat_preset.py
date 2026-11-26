"""Checkpoint-4 regression on the local qualified reference inputs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from scene_runtime import heat_preset


def has_reference_inputs():
    try:
        root = heat_preset.evidence_directory()
    except ValueError:
        return False
    return (root / 'sr3_20261123/workers.json').is_file()


class HeatPresetTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ.get('CODEWORK_TASK_ROOT'))
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.output = self.root / 'project'
        self.reader = SCRIPTS / 'scene_runtime/run.py'

    def cli(self, *args):
        env = dict(os.environ, PHYSICS_SIM_EXPERIMENT_ROOT=str(self.root / 'attempts'))
        return subprocess.run([sys.executable, '-B', str(self.reader), '--project', str(self.output),
                               *args], env=env, capture_output=True, text=True, timeout=90)

    def test_import_and_preset_are_distinct(self):
        for args in [('--operation', 'create'), ('--operation', 'inspect', '--preset', 'fire-fluid-heat'),
                     ('--operation', 'create', '--preset', 'fire-fluid-heat', '--store', 'unused'),
                     ('--operation', 'create', '--preset', 'fire-fluid-heat', '--region', 'moving_lid'),
                     ('--operation', 'create', '--preset', 'fire-fluid-heat', '--revision', '2')]:
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(json.loads(result.stdout)['status'], 'refused')
                self.assertFalse(self.output.exists())

    @unittest.skipUnless(has_reference_inputs(), 'requires the CodeWork reference fixture')
    def test_create_revision_zero_and_preserve_occupied_destination(self):
        result = self.cli('--operation', 'create', '--preset', 'fire-fluid-heat')
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout[:300])
        inspected = json.loads(result.stdout)['inspection']
        self.assertEqual(inspected['head'], 0)
        self.assertEqual(inspected['physical_state_digest'],
                         '837e21b9b12fcd3de6fbc060a5a7a07936b294a76a4072a966009955d87bcceb')
        journal = self.output / 'joint/joint.sqlite3'
        before = journal.read_bytes()
        refused = self.cli('--operation', 'create', '--preset', 'fire-fluid-heat')
        self.assertEqual(refused.returncode, 1)
        self.assertIn('fresh physical project', json.loads(refused.stdout)['error'])
        self.assertEqual(journal.read_bytes(), before)

    @unittest.skipUnless(has_reference_inputs(), 'requires the CodeWork reference fixture')
    def test_drift_refuses_before_publication(self):
        evidence = heat_preset.evidence_directory()
        workers = json.loads((evidence / 'sr3_20261123/workers.json').read_text())['strict']
        geometry = evidence / 'sr1_20261123/experiment/representations.json'
        original = Path.read_bytes
        for path, message in [(Path(workers[2]), 'input differs'), (geometry, 'result artifact changed')]:
            def changed(source):
                data = original(source)
                if source == path:
                    if source == geometry:
                        record = json.loads(data)
                        record['regions'][0]['area_m2'] *= 2
                        return json.dumps(record).encode()
                    return data + b'changed worker'
                return data
            with self.subTest(path=path), patch.object(Path, 'read_bytes', changed):
                with self.assertRaisesRegex(ValueError, message):
                    heat_preset.create(self.output)
                self.assertFalse(self.output.exists())
                self.assertEqual(list(self.root.glob('.fire-fluid-heat-*')), [])


if __name__ == '__main__':
    unittest.main()
