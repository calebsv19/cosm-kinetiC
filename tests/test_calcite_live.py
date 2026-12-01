import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from chemistry_calcite import CO2
from chemistry_calcite_live import LiveCalcite, run_open
from chemistry_reactor import digest

PRESET = ROOT / "data/chemistry/calcite_live_v1.json"
CONFIG = json.loads(PRESET.read_bytes())
WORKER = os.environ["PHYSICS_SIM_OPEN_ATMOSPHERE_WORKER"]


def reference_points():
    data = json.loads((ROOT / "data/chemistry/calcite_tg_ftir_v1.json").read_bytes())
    points = [row for row in data["mass_percent_by_celsius"] if 730 <= row[0] <= 780]
    return [((temperature - 730) * 60 / data["ramp_k_per_min"],
             (points[0][1] - remaining) * data["initial_mass_mg"] * 1e-8 / CO2)
            for temperature, remaining in points]


def plug_flow_vent(time_s, points):
    """Average the cumulative source over the 150–175 s residence interval."""
    lo, hi = time_s - 175, time_s - 150

    def amount(at):
        for (start, a), (stop, b) in zip(points, points[1:]):
            if at <= stop:
                return a + (b - a) * max(0, at - start) / (stop - start)
        return points[-1][1]

    boundaries = [lo, *(t for t, _ in points if lo < t < hi), hi]
    return math.fsum((b - a) * (amount(a) + amount(b)) / 2
                     for a, b in zip(boundaries, boundaries[1:])) / (hi - lo)


class CalciteLiveTests(unittest.TestCase):
    def test_conservative_vent_curve_and_refinement(self):
        points = reference_points()
        results = {}
        vent_curves = {}
        for nz, dt in ((8, 0.1), (16, 0.1), (32, 0.1), (32, 0.05)):
            model = LiveCalcite(WORKER, dict(CONFIG, nz=nz, dt_s=dt))
            differences = []
            vent_curve = []
            for time_s in (120, 180, 240, 300, 360, 420):
                model.advance(round(time_s / dt) - model.tick)
                row = model.report()["calcite_live"]
                self.assertLess(abs(row["mass_residual_kg"]), 1e-17)
                self.assertAlmostEqual(row["top_outlet_m_s"], 0.001, places=12)
                self.assertEqual(row["co2_consumed_mol"], 0)
                self.assertAlmostEqual(math.fsum(row["layer_co2_mol"]),
                                       row["co2_retained_mol"], places=15)
                vent_curve.append(row["co2_vented_mol"])
                differences.append(vent_curve[-1] - plug_flow_vent(time_s, points))
                if time_s == 120:
                    self.assertLess(row["co2_vented_mol"], row["co2_created_mol"] * 0.05)
                if time_s == 420:
                    self.assertAlmostEqual(row["co2_created_mol"], points[-1][1], places=15)
                    self.assertGreater(row["co2_vented_mol"], 0.8 * row["co2_created_mol"])
                    self.assertEqual(row["remaining_ticks"], 0)
            vent_curves[nz, dt] = vent_curve
            results[nz, dt] = math.fsum(map(abs, differences)) / (len(differences) * points[-1][1])
        print("mean vent errors as fractions of the full source", results)
        self.assertLess(results[16, 0.1], results[8, 0.1])
        self.assertLess(results[32, 0.1], results[16, 0.1])
        self.assertLess(results[32, 0.05], 0.01)
        time_delta = max(abs(a - b) for a, b in zip(vent_curves[32, 0.1], vent_curves[32, 0.05]))
        print("largest step-halving difference as a fraction of full source", time_delta / points[-1][1])
        self.assertLess(time_delta / points[-1][1], 0.002)

    def test_refused_second_window_leaves_no_partial_injection(self):
        model = LiveCalcite(WORKER, CONFIG)
        model.advance(19)
        before = model.checkpoint()
        attempts = 0

        def refuse_second(*args, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 2:
                raise ValueError("forced test refusal after one accepted native window")
            return run_open(*args, **kwargs)

        with patch("chemistry_calcite_live.run_open", side_effect=refuse_second):
            with self.assertRaisesRegex(ValueError, "forced test refusal"):
                model.advance(300)
        self.assertEqual(before, model.checkpoint())
        model.advance(300)
        control = LiveCalcite(WORKER, CONFIG)
        control.advance(319)
        self.assertEqual(control.checkpoint(), model.checkpoint())

    def test_exact_cli_resume_during_release_with_vent_history(self):
        def run(args):
            subprocess.run([sys.executable, "-B", str(ROOT / "scripts/chemistry_run.py"),
                            "--library", WORKER, *map(str, args)], check=True, cwd=ROOT,
                           capture_output=True, text=True)

        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory)
            cut, whole, resumed = (d / name for name in ("cut.json", "whole.json", "resumed.json"))
            run(["--config", PRESET, "--steps", 1901, "--output", cut])
            run(["--config", PRESET, "--steps", 4200, "--output", whole])
            run(["--resume", cut, "--steps", 2299, "--output", resumed])
            self.assertEqual(whole.read_bytes(), resumed.read_bytes())
            saved = json.loads(cut.read_bytes())
            cut_row = saved["session"]["report"]["calcite_live"]
            self.assertGreater(cut_row["co2_vented_mol"], 0)
            self.assertLess(cut_row["co2_created_mol"], reference_points()[-1][1])
            self.assertEqual(saved["observations"]["cadence_ticks"], 100)
            self.assertEqual(saved["observations"]["samples"][-1]["tick"], 1901)

            model = LiveCalcite(WORKER, CONFIG)
            checkpoint = saved["session"]["checkpoint"]
            model.restore(checkpoint)
            payload = dict(checkpoint["payload"], tick=1902)
            with self.assertRaisesRegex(ValueError, "vent budget mismatch"):
                model.restore({"payload": payload, "sha256": digest(payload)})
            self.assertEqual(checkpoint, model.checkpoint())


if __name__ == "__main__":
    unittest.main()
