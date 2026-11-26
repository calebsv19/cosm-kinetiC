"""Check the sessions written by the native menu and preset smoke."""
import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from chemistry_workspace import make_model, packet, restore
from chemistry_run_record import SCHEMA, unpack


def verify(root, transport, phase):
    proof = json.loads((root / "preset-proof.json").read_text())
    saved = [json.loads(path.read_text()) for path in root.glob("experiment-*.json")]
    saved = [unpack(run)[0] if run["schema"] == SCHEMA else run for run in saved]
    assert len(saved) == 2
    synthetic = next(run for run in saved if run["config"]["schema"] == "rc2/v1")
    film = next(run for run in saved if run["config"]["schema"] == "rc7-resolved-film-capture/v1")
    assert synthetic["config"]["n"] == [16, 8, 4]
    assert synthetic["report"]["tick"] == proof["synthetic_reopened_tick"] == 101
    synthetic_control = make_model(transport, synthetic["config"])
    synthetic_control.advance(101)
    assert packet(synthetic_control) == synthetic
    assert packet(restore(transport, synthetic)) == synthetic

    fixture = Path(__file__).resolve().parents[1] / "data/chemistry/resolved_film_capture_v1.json"
    expected = json.loads(fixture.read_text())
    carrier = expected["film"]["carrier"]
    assert all(value == .60 for value in carrier["gas_relative_humidity"])
    carrier["gas_relative_humidity"] = [.65] * len(carrier["gas_relative_humidity"])
    assert film["config"] == expected
    assert film["report"]["tick"] == proof["reopened_tick"] == 4200
    assert proof["stale_discarded"] >= 4
    assert proof["missing_engine_rejected"]
    assert proof["invalid_humidity_rejected"]
    assert packet(restore(phase, film)) == film
    assert film["report"]["film_capture"]["captured"]

    control = make_model(phase, expected)
    control.advance(6000)
    result = proof["session"]
    assert result == packet(control)
    report = result["report"]
    event = report["film_capture"]
    assert report["tick"] == 6000
    assert math.isclose(report["time_s"], 84e-6, rel_tol=1e-14)
    assert event["captured"] and event["airborne_water_kg"] == 0
    assert event["captured_water_kg"] > 2e-13
    assert event["film_evaporated_after_impact_kg"] > 1e-16
    assert abs(event["water_residual_kg"]) < 1e-23
    assert abs(event["energy_residual_j"]) < 1e-20

    print(json.dumps({
        "synthetic_grid": synthetic["config"]["n"],
        "synthetic_reopened_tick": synthetic["report"]["tick"],
        "film_initial_relative_humidity_percent": 65,
        "film_reopened_tick": film["report"]["tick"],
        "final_tick": report["tick"],
        "final_time_s": report["time_s"],
        "capture_time_s": event["capture_time_s"],
        "captured_water_kg": event["captured_water_kg"],
        "film_inventory_kg": report["wall_film"]["liquid_kg"],
        "water_residual_kg": event["water_residual_kg"],
        "energy_residual_j": event["energy_residual_j"],
        "stale_discarded": proof["stale_discarded"],
        "exact_uninterrupted_match": True,
    }, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("transport_library")
    parser.add_argument("phase_library")
    args = parser.parse_args()
    verify(args.root, args.transport_library, args.phase_library)
