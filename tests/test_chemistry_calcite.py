import copy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from chemistry_calcite import CALCITE, CO2, RECEIVER_CAO_MOL, CalciteChamber
from chemistry_reactor import digest
from chemistry_workspace import execute


def config(mode, dt=1.0):
    values = json.loads((ROOT / f"data/chemistry/calcite_{mode}_v1.json").read_text())
    return dict(values, dt_s=dt)


def snapshot(mode, seconds, dt=1.0):
    model = CalciteChamber(config(mode, dt))
    model.advance(round(seconds / dt))
    return model.report()["calcite_chamber"]


def cli(script, *arguments, check=True):
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "scripts" / script), *map(str, arguments)],
        cwd=ROOT, capture_output=True, text=True, check=check,
    )


class CalciteTests(unittest.TestCase):
    def test_measured_tg_curve_and_independent_pulse_ftir(self):
        model = CalciteChamber(config("release"))
        source = model.data
        points = source["mass_percent_by_celsius"]
        previous_tick = 0
        for temperature, mass_percent in points:
            tick = round((temperature - points[0][0]) / model.ramp_speed)
            model.advance(tick - previous_tick)
            report = model.report()["calcite_chamber"]
            self.assertAlmostEqual(report["source_solid_kg"] / model.initial_mass * 100,
                                   mass_percent, places=10)
            previous_tick = tick

        measured_residue = 1 - source["tg_endpoint_loss_percent"] / 100
        self.assertAlmostEqual(report["source_solid_kg"] / model.initial_mass, measured_residue)
        modeled_co2_mg = report["co2_created_mol"] * CO2 * 1e6
        pulse_ftir_co2_mg = (source["co2_ftir_peak_area_s"]
                             / source["co2_pulse_sensitivity_s_per_mg"])
        self.assertLess(abs(modeled_co2_mg / pulse_ftir_co2_mg - 1), 0.05)
        left, right = max(zip(points, points[1:]),
                          key=lambda pair: (pair[0][1] - pair[1][1]) / (pair[1][0] - pair[0][0]))
        self.assertLess(abs((left[0] + right[0]) / 2 - source["co2_ftir_peak_celsius"]), 12)
        self.assertAlmostEqual(report["calcination_absorbed_j"] / report["co2_created_mol"],
                               source["enthalpy_kcal_per_mol"] * 4184)
        self.assertLess(abs(report["energy_residual_j"]), 1e-12)

    def test_paired_controls_budgets_and_refinement(self):
        release, reaction, feedback = [snapshot(mode, 900) for mode in ("release", "reaction", "feedback")]
        self.assertEqual(release["co2_consumed_mol"], 0)
        self.assertEqual(release["co2_created_mol"], reaction["co2_created_mol"])
        self.assertEqual(reaction["returned_heat_j"], 0)
        self.assertGreater(reaction["co2_consumed_mol"], 0)
        self.assertGreater(feedback["returned_heat_j"], 1)
        self.assertGreater(feedback["co2_created_mol"], reaction["co2_created_mol"] * 1.2)
        for mode in ("release", "reaction", "feedback"):
            for seconds in (60, 900, 1200, 1500):
                r = snapshot(mode, seconds)
                self.assertLess(abs(r["mass_residual_kg"]), 1e-18)
                self.assertLess(max(map(abs, r["element_residual_mol"].values())), 1e-16)
                self.assertLess(abs(r["energy_residual_j"]), 1e-12)
                self.assertLessEqual(r["co2_consumed_mol"], RECEIVER_CAO_MOL)
        end = snapshot("feedback", 1500)
        self.assertEqual(end["receiver_lime_mol"], 0)
        self.assertGreater(end["co2_vented_mol"], 0)
        self.assertGreater(end["source_calcite_mol"], 0)
        self.assertGreater(end["source_lime_mol"], 0)
        self.assertLess(end["source_calcite_mol"] * CALCITE, 3.429e-6)
        coarse, medium, fine = [snapshot("feedback", 900, step) for step in (1.0, 0.5, 0.25)]
        for field in ("co2_created_mol", "co2_consumed_mol", "returned_heat_j"):
            self.assertLess(abs(medium[field] - fine[field]), abs(coarse[field] - medium[field]))
            self.assertLess(abs(coarse[field] / fine[field] - 1), 0.005)

    def test_cli_resume_and_scene_observation_are_exact_and_read_only(self):
        args = ("--config", ROOT / "data/chemistry/calcite_feedback_v1.json")
        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory).resolve()
            cut, whole, resumed = [d / name for name in ("cut.json", "whole.json", "resumed.json")]
            cli("chemistry_run.py", *args, "--steps", 901, "--output", cut)
            cli("chemistry_run.py", *args, "--steps", 1200, "--output", whole)
            cli("chemistry_run.py", "--resume", cut, "--steps", 299, "--output", resumed)
            self.assertEqual(whole.read_bytes(), resumed.read_bytes())
            saved = json.loads(cut.read_bytes())
            self.assertEqual(saved["observations"]["cadence_ticks"], 10)
            self.assertEqual([row["tick"] for row in saved["observations"]["samples"]],
                             list(range(0, 901, 10)) + [901])
            self.assertGreater(saved["session"]["report"]["calcite_chamber"]["pending_heat_j"], 0)
            inspection = execute("", {"token": 1, "action": "inspect-record", "args": {"path": str(cut)}})
            self.assertEqual(inspection["inspection"]["record_sha256"], saved["sha256"])

            before = cut.read_bytes()
            inspect = ("--chemistry-record", cut)
            result = json.loads(cli("scene_runtime/run.py", *inspect, "--operation", "inspect").stdout)
            snapshot = result["inspection"]
            self.assertEqual(snapshot["tick"], 901)
            self.assertEqual(snapshot["checkpoint_sha256"], saved["session"]["checkpoint"]["sha256"])
            render = ("--operation", "render", "--output")
            cli("scene_runtime/run.py", *inspect, *render, d / "render")
            cli("scene_runtime/run.py", *inspect, *render, d / "replica")
            self.assertEqual(snapshot, json.loads((d / "render/observation.json").read_bytes()))
            image = (d / "render/inventory.svg").read_bytes()
            self.assertEqual(image, (d / "replica/inventory.svg").read_bytes())
            self.assertIn(b"t = 901 s", image)
            self.assertEqual(before, cut.read_bytes())

            result = cli("scene_runtime/run.py", *inspect, *render, d / "render", check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(image, (d / "render/inventory.svg").read_bytes())

    def test_rejects_changed_measurements_and_impossible_ledgers(self):
        with self.assertRaisesRegex(ValueError, "measurement identity"):
            CalciteChamber(dict(config("release"), measurement_sha256="0" * 64))
        model = CalciteChamber(config("feedback"))
        model.advance(901)
        checkpoint = model.checkpoint()
        for key, invalid in (("pending_heat_j", 4.0), ("gas_mol", -1.0), ("vented_mol", 1.0)):
            corrupt = copy.deepcopy(checkpoint)
            corrupt["payload"]["ledger"][key] = invalid
            corrupt["sha256"] = digest(corrupt["payload"])
            with self.assertRaisesRegex(ValueError, "checkpoint identity or inventory"):
                model.restore(corrupt)
            self.assertEqual(checkpoint, model.checkpoint())
        self.assertTrue(math.isfinite(model.report()["calcite_chamber"]["energy_residual_j"]))


if __name__ == "__main__":
    unittest.main()
