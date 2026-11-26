"""Verify the pinned observations, scoring conventions, and worker route."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from chemistry_pmma_comparison import BUNDLE, SCHEMA, inspect, load_bundle
from chemistry_workspace import execute

MASS_DELAY = [28.713153743015113, 26.027488550976244, 29.44150503019094]
TEMPERATURE_BIAS = [
    -10.511131772379414, -11.29308602391992, -11.468314814874232,
    -9.769694521463787, -11.525411364903217,
    -9.549206064094976, -10.285023510649893, -10.415121298118981,
]


class PMMAComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = load_bundle()

    def test_retained_mass_and_temperature_metrics(self):
        for index, expected in enumerate(MASS_DELAY):
            record = inspect(self.bundle, "Mass", index, "retained")
            self.assertEqual(record["series"]["unit"], "g")
            self.assertAlmostEqual(record["metrics"]["half_mass_delay_s"], expected, places=11)
            self.assertEqual(record["replicate"], index + 3)
        for index, expected in enumerate(TEMPERATURE_BIAS):
            record = inspect(self.bundle, "Temp", index, "retained")
            self.assertEqual(record["series"]["unit"], "K")
            self.assertEqual(record["metrics"]["early_bias_k"], expected)
            self.assertEqual(record["metrics"]["early_start_s"], 40)
            self.assertEqual(record["metrics"]["early_end_s"], 80)
        self.assertEqual(inspect(self.bundle, "Temp", -1, "retained")["trace_count"], 8)

    def test_frozen_alternative_preserves_measured_samples(self):
        for kind, count in (("Mass", 3), ("Temp", 8)):
            for index in range(count):
                base, alt = [inspect(self.bundle, kind, index, arm)
                             for arm in ("retained", "linear_dsc")]
                self.assertEqual(base["source_sha256"], alt["source_sha256"])
                self.assertEqual(base["curves"][0], alt["curves"][0])
                self.assertNotEqual(base["curves"][1], alt["curves"][1])
                if kind == "Temp" and index < 5:
                    self.assertGreater(alt["metrics"]["early_bias_k"], 0)

    def test_worker_inspects_without_an_engine(self):
        request = dict(token=9, action="inspect-pmma",
                       args=dict(kind="Mass", index=0, arm="retained"))
        result = execute("", request)
        self.assertEqual(result["token"], 9)
        self.assertEqual(result["inspection"]["schema"], SCHEMA)
        self.assertNotIn("session", result)
        request["args"]["arm"] = "fit"
        with self.assertRaisesRegex(ValueError, "property choice"):
            execute("", request)

    def test_changed_bundle_fails_its_seal(self):
        corrupt = json.loads(BUNDLE.read_text())
        corrupt["cases"][0]["measured"][0][1] += 1
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "changed.json"
            candidate.write_text(json.dumps(corrupt))
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                load_bundle(candidate)


if __name__ == "__main__":
    unittest.main()
