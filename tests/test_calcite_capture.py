import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from chemistry_calcite_capture import LiveCapture, run_open
from chemistry_reactor import digest
from chemistry_workspace import execute, packet
from passive_atmosphere import atmosphere_worker_path

WORKER = str(atmosphere_worker_path("open"))
CONFIG = json.loads((ROOT / "data/chemistry/calcite_controlled_capture_v1.json").read_bytes())


def run_record(config, steps, output, resume=None):
    token = 0
    if resume:
        args = {"path": str(resume)}
    else:
        preset = output.with_suffix(".preset.json")
        preset.write_text(json.dumps(config))
        args = {"path": str(preset)}
    current = execute(WORKER, {"token": token, "action": "open", "args": args, "record": True})
    while steps:
        count = min(steps, 1000)
        steps -= count
        token += 1
        args = {"session": current["session"], "history": current["history"], "steps": count}
        current = execute(WORKER, {"token": token, "action": "advance", "args": args, "record": True})
    args = {"session": current["session"], "history": current["history"], "path": str(output)}
    execute(WORKER, {"token": token + 1, "action": "save", "args": args, "record": True})


class CalciteCaptureTests(unittest.TestCase):
    def test_controls_measurements_and_numerical_refinement(self):
        final = []
        for nz, dt, mode in ((4, 0.1, "capture"), (4, 0.1, "passive"), (8, 0.08, "capture")):
            model = LiveCapture(WORKER, dict(CONFIG, nz=nz, dt_s=dt, mode=mode))
            for time_s in (360, 720):
                model.advance(round(time_s / dt) - model.tick)
                row = model.report()["calcite_capture"]
                self.assertLess(abs(row["carbon_residual_mol"]), 1e-14)
                self.assertLess(abs(row["solid_mass_residual_kg"]), 1e-18)
                self.assertEqual(row["calcite_formed_mol"], row["captured_co2_mol"])
                self.assertEqual(row["pending_co2_mol"], 0)
                if mode == "capture":
                    self.assertLess(abs(row["captured_co2_mol"] / row["gc_uptake_mol"] - 1), 0.05)
                    self.assertLess(abs(row["downstream_outlet_co2_ppm"] - row["gc_outlet_co2_ppm"]), 12)
                    if time_s == 720:
                        # The 12-minute TG row was not used for calibration.
                        self.assertLess(abs(row["captured_co2_mol"] / row["tg_uptake_mol"] - 1), 0.05)
                else:
                    self.assertEqual(row["captured_co2_mol"], 0)
                    self.assertAlmostEqual(row["vented_co2_mol"], row["inlet_co2_mol"], places=14)
                    self.assertEqual(row["downstream_outlet_co2_ppm"], 500)
            final.append((row, model.native))
        a, off, fine = (row for row, _ in final)
        self.assertEqual(final[0][1], final[1][1])
        self.assertAlmostEqual(a["captured_co2_mol"] + a["vented_co2_mol"],
                               off["vented_co2_mol"], places=15)
        self.assertLess(abs(a["captured_co2_mol"] / fine["captured_co2_mol"] - 1), 0.001)

    def test_pending_exchange_reopens_exactly_and_refused_batch_is_atomic(self):
        # Gate the bounded behavior on a real native window rather than
        # substituting precomputed scalar fields for the transport solve.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cut, full, resumed = (root / (name + ".json") for name in ("cut", "full", "resumed"))
            run_record(CONFIG, 601, cut)
            run_record(CONFIG, 1200, full)
            run_record(CONFIG, 599, resumed, resume=cut)
            self.assertEqual(full.read_bytes(), resumed.read_bytes())
            saved = json.loads(cut.read_bytes())
            self.assertGreater(saved["session"]["report"]["calcite_capture"]["pending_co2_mol"], 0)

            model = LiveCapture(WORKER, CONFIG)
            model.restore(saved["session"]["checkpoint"])
            before = packet(model)
            calls = 0

            def refuse_second(*args, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise ValueError("contract refusal after staged receiver debit")
                return run_open(*args, **kwargs)

            with patch("chemistry_calcite_capture.run_open", side_effect=refuse_second):
                with self.assertRaisesRegex(ValueError, "staged receiver debit"):
                    model.advance(599)
            self.assertEqual(packet(model), before)
            model.advance(599)
            self.assertEqual(packet(model), json.loads(full.read_bytes())["session"])

            payload = dict(before["checkpoint"]["payload"], captured=0.0, last_capture=0.0)
            checkpoint = model.checkpoint()
            with self.assertRaisesRegex(ValueError, "reaction extent mismatch"):
                model.restore({"payload": payload, "sha256": digest(payload)})
            self.assertEqual(checkpoint, model.checkpoint())

    def test_heat_cannot_be_inferred_from_the_uptake_reference(self):
        with self.assertRaisesRegex(ValueError, "controlled receiver"):
            LiveCapture(WORKER, dict(CONFIG, mode="heat-recovery"))


if __name__ == "__main__":
    unittest.main()
