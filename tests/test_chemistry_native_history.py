"""Verify saved records and the axes selected by the native comparison smoke."""
import argparse
import json
from pathlib import Path


def verify(native, reference_a, reference_b):
    desktop, = native.glob("experiment-*.json")
    assert desktop.read_bytes() == reference_a.read_bytes()
    a, b = (json.loads(path.read_text()) for path in (reference_a, reference_b))
    proof = json.loads((native / "comparison-proof.json").read_text())
    metric = proof["observation"]
    assert metric == "total:B"
    axes = [[series for series in run["observations"]["series"] if series["id"] == metric]
            for run in (a, b)]
    assert axes[0] == axes[1] == [{"id": metric, "label": "B inventory", "unit": "mol"}]
    assert proof["accepted_tick"] == a["session"]["report"]["tick"] == 301
    for slot, record in (("run_a", a), ("run_b", b)):
        inspection = proof[slot]
        assert inspection["record_sha256"] == record["sha256"]
        assert inspection["observations"] == record["observations"]
        assert inspection["provenance"] == record["provenance"]
    samples_a, samples_b = (run["observations"]["samples"] for run in (a, b))
    values = [samples[-1]["values"][metric] for samples in (samples_a, samples_b)]
    assert values[0] != values[1]
    assert [point["tick"] for point in samples_a] == [0, 100, 200, 300, 301]
    print(json.dumps({
        "schema": a["schema"], "identical_native_and_headless_bytes": True,
        "record_a": a["sha256"], "record_b": b["sha256"], "accepted_tick": proof["accepted_tick"],
        "sample_ticks": [point["tick"] for point in samples_a], "observation": metric,
        "a_endpoint_mol": values[0], "b_endpoint_mol": values[1],
    }, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("reference_a", type=Path)
    parser.add_argument("reference_b", type=Path)
    args = parser.parse_args()
    verify(args.native, args.reference_a, args.reference_b)
