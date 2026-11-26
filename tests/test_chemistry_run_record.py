"""Portable record, continuation and immutable publication checks."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import chemistry_run_record as runs
from chemistry_reactor import digest
from chemistry_workspace import execute, make_model, packet, preset, publish_new, restore_run

DRAFT = dict(dimensions=2, diffusion=.01, speed=.1, dt=.001, rate=1)
TRANSPORT = os.environ["CHEMISTRY_TRANSPORT_LIBRARY"]
PHASE = os.environ.get("CHEMISTRY_WATER_INTERFACE_LIBRARY")


def worker(library, action, **args):
    return execute(library, dict(token=5, action=action, args=args, record=True))


def next_batch(library, response, steps):
    return worker(library, "advance", session=response["session"],
                  history=response.get("history"), steps=steps)


def headless(library, source, output, steps, resume=False):
    subprocess.run([sys.executable, "-B", str(ROOT / "scripts/chemistry_run.py"),
                    "--library", library, "--resume" if resume else "--config", str(source),
                    "--steps", str(steps), "--output", str(output)], check=True)
    return json.loads(output.read_text())


class RunRecordTests(unittest.TestCase):
    def test_portable_batches_and_exact_resume(self):
        created = worker(TRANSPORT, "create", **DRAFT)
        state = created
        for steps in (1, 100, 100, 100):
            state = next_batch(TRANSPORT, state, steps)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config, desktop, headless_path = [root / name for name in
                                               ("config.json", "desktop.json", "headless.json")]
            publish_new(config, created["session"]["config"])
            worker(TRANSPORT, "save", session=state["session"], history=state["history"],
                   path=str(desktop))
            expected = headless(TRANSPORT, config, headless_path, 301)
            written = json.loads(desktop.read_text())
            self.assertEqual(written, expected)
            self.assertEqual(desktop.read_bytes(), headless_path.read_bytes())
            self.assertEqual([p["tick"] for p in written["observations"]["samples"]],
                             [0, 100, 200, 300, 301])
            reopened = worker(TRANSPORT, "open", path=str(desktop))
            self.assertEqual(reopened, state)
            continued = headless(TRANSPORT, desktop, root / "continued.json", 99, resume=True)
            uninterrupted = headless(TRANSPORT, config, root / "uninterrupted.json", 400)
            self.assertEqual(continued, uninterrupted)
            with self.assertRaises(FileExistsError):
                worker(TRANSPORT, "save", session=state["session"], history=state["history"],
                       path=str(desktop))
            self.assertEqual(json.loads(desktop.read_text()), written)

    def test_legacy_start_and_inspect_validation(self):
        legacy_model = make_model(TRANSPORT, preset(DRAFT))
        legacy_model.advance(17)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy = root / "old.json"
            publish_new(legacy, packet(legacy_model))
            opened = worker(TRANSPORT, "open", path=str(legacy))
            self.assertEqual(opened["history"]["from_tick"], 17)
            new = runs.record(opened["session"], opened["history"])
            self.assertEqual(runs.unpack(new)[1], opened["history"])
            new_path = root / "new.json"
            publish_new(new_path, new)
            inspection = worker("", "inspect-record", path=str(new_path))
            self.assertEqual(inspection["inspection"]["record_sha256"], new["sha256"])
            if PHASE:
                with self.assertRaisesRegex(ValueError, "checkpoint identity"):
                    restore_run(PHASE, new)

            for reseal in (False, True):
                corrupted = copy.deepcopy(new)
                corrupted["observations"]["samples"][0]["time_s"] = 0
                if reseal:
                    corrupted["sha256"] = digest({k: v for k, v in corrupted.items() if k != "sha256"})
                with self.assertRaisesRegex(ValueError, "digest|endpoint"):
                    runs.unpack(corrupted)

    @unittest.skipUnless(PHASE, "Phase engine absent")
    def test_film_observations_seal_and_resume(self):
        state = next_batch(PHASE, worker(PHASE, "create-film", humidity_percent=65), 199)
        record = runs.record(state["session"], state["history"])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "film.json"
            publish_new(source, record)
            resumed = headless(PHASE, source, root / "resumed.json", 201, resume=True)
            state = next_batch(PHASE, state, 201)
            self.assertEqual(resumed, runs.record(state["session"], state["history"]))
        self.assertEqual([item["unit"] for item in record["observations"]["series"]],
                         ["kg", "kg", "kg", "J"])
        self.assertIn("IAPWS", record["provenance"]["property_sources"][0])
        self.assertEqual(record["provenance"]["boundaries"]["along_wall"], "periodic")


if __name__ == "__main__":
    unittest.main()
