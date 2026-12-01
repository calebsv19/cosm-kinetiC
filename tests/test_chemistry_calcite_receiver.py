import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from chemistry_calcite_receiver import ReceiverReference, assess_live
from chemistry_reactor import digest
from chemistry_workspace import execute

PRESET = ROOT / "data/chemistry/calcite_receiver_v1.json"
CONFIG = json.loads(PRESET.read_bytes())
PASSIVE = os.environ.get("PHYSICS_SIM_CALCITE_PASSIVE_RECORD")
WORKER = os.environ.get("PHYSICS_SIM_OPEN_ATMOSPHERE_WORKER")


def cli(script, *args, check=True):
    return subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / script), *map(str, args)],
                          cwd=ROOT, check=check, capture_output=True, text=True)


class ReceiverTests(unittest.TestCase):
    def test_measured_holdouts_and_stoichiometry(self):
        model = ReceiverReference(CONFIG)
        assessment = model.qualification()
        self.assertTrue(assessment["uptake_consistency"])
        self.assertEqual([row["time_min"] for row in assessment["uptake_holdout"]], [39, 60, 99])
        for row in assessment["uptake_holdout"]:
            self.assertLess(abs(row["signed_relative_delta"]), 0.05)
            self.assertLess(abs(row["mass_residual_kg"]), 1e-19)
            self.assertEqual(row["co2_captured_mol"], row["calcite_formed_mol"])
            self.assertAlmostEqual(row["cao_remaining_mol"] + row["calcite_formed_mol"],
                                   model.initial_mol, places=16)
        self.assertEqual(assessment["calorimetry"]["dsc_enthalpy_j_mol"], -157000)
        self.assertEqual(assessment["calorimetry"]["tpd_enthalpy_j_mol"], -170000)
        self.assertEqual(assessment["conditions"]["temperature_k"], 723.15)
        self.assertNotEqual(assessment["calorimetry"]["table_test_temperature_k"],
                            assessment["conditions"]["temperature_k"])

    def test_record_continuation_and_admission_guards(self):
        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory).resolve()
            cut, whole, resumed = [d / name for name in ("cut.json", "whole.json", "resumed.json")]
            cli("chemistry_run.py", "--config", PRESET, "--steps", 301, "--output", cut)
            cli("chemistry_run.py", "--config", PRESET, "--steps", 594, "--output", whole)
            cli("chemistry_run.py", "--resume", cut, "--steps", 293, "--output", resumed)
            self.assertEqual(whole.read_bytes(), resumed.read_bytes())
            saved = json.loads(whole.read_bytes())
            self.assertEqual(saved["session"]["report"]["calcite_receiver"]["remaining_ticks"], 0)
            self.assertEqual(saved["observations"]["cadence_ticks"], 6)
            inspection = execute("", {"token": 3, "action": "inspect-record", "args": {"path": str(whole)}})
            self.assertEqual(inspection["inspection"]["record_sha256"], saved["sha256"])
            with self.assertRaisesRegex(ValueError, "passive live calcite"):
                assess_live("", saved, ReceiverReference(CONFIG))
        with self.assertRaisesRegex(ValueError, "evidence identity"):
            ReceiverReference(dict(CONFIG, evidence_sha256="0" * 64))
        model = ReceiverReference(CONFIG)
        model.advance(13)
        checkpoint = model.checkpoint()
        payload = dict(checkpoint["payload"], tick=595)
        with self.assertRaisesRegex(ValueError, "checkpoint identity"):
            model.restore({"payload": payload, "sha256": digest(payload)})
        self.assertEqual(checkpoint, model.checkpoint())

    @unittest.skipUnless(PASSIVE and WORKER, "retained passive checkpoint and exact worker are required")
    def test_live_admission_blocks_unmatched_operating_point(self):
        source = Path(PASSIVE)
        before = source.read_bytes()
        args = ("--reference", PRESET, "--assess-live", source, "--library", WORKER)
        result = cli("chemistry_calcite_receiver.py", *args, check=False)
        self.assertEqual(result.returncode, 2)
        admission = json.loads(result.stdout)["live_admission"]
        self.assertEqual(admission["status"], "blocked")
        self.assertEqual(admission["gas_temperature_range_k"], [300, 300])
        self.assertGreater(admission["estimated_peak_cell_co2_ppm"], 0)
        self.assertFalse(admission["capture_enabled"])
        self.assertFalse(admission["heat_return_enabled"])
        self.assertEqual(source.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
