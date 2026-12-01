"""Measured dry-CaO receiver replay and admission audit for live calcite flow."""
import argparse
from bisect import bisect_right
from itertools import pairwise
import hashlib
import json
import math
from pathlib import Path

from cfd_evidence import sha
from chemistry_calcite import CAO, CALCITE, CO2
from chemistry_reactor import digest

SCHEMA = "calcite-receiver-reference/v1"
CHECKPOINT = "calcite-receiver-reference-checkpoint/v1"
EVIDENCE = Path(__file__).resolve().parents[1] / "data/chemistry/calcite_receiver_evidence_v1.json"
DRY_AIR_MOLAR_MASS = 0.02897
HOLDOUT_RELATIVE_LIMIT = 0.05


def interpolate(points, minutes):
    index = bisect_right(points, minutes, key=lambda p: p[0])
    if index == 0:
        return points[0][1]
    if index == len(points):
        return points[-1][1]
    (start, a), (stop, b) = points[index - 1:index + 1]
    return a + (b - a) * (minutes - start) / (stop - start)


def integrate(points, minutes):
    terms = []
    for (start, a), (stop, b) in pairwise(points):
        span = min(minutes, stop) - start
        if span <= 0:
            break
        terms.append(span * (a + (b - a) * span / (2 * (stop - start))))
    return math.fsum(terms)


class ReceiverReference:
    def __init__(self, config):
        if (set(config) != {"schema", "dt_s", "evidence_sha256"} or config["schema"] != SCHEMA
                or type(config["dt_s"]) is not int or config["dt_s"] != 10):
            raise ValueError("calcite receiver reference configuration")
        raw = EVIDENCE.read_bytes()
        self.engine = hashlib.sha256(raw).hexdigest()
        if config["evidence_sha256"] != self.engine:
            raise ValueError("calcite receiver evidence identity")
        self.config = dict(config)
        self.data = json.loads(raw)
        script = Path(__file__).resolve()
        self.adapter = digest([sha(script), sha(script.with_name("chemistry_calcite.py"))])
        uptake = self.data["uptake"]
        self.tg = uptake["tg_conversion_by_min"]
        self.gc = uptake["gc_capture_by_min"]
        self.initial_mol = uptake["initial_sample_kg"] / CAO
        anchor = uptake["gc_scale_anchor_min"]
        self.gc_scale = self.initial_mol * interpolate(self.tg, anchor) / integrate(self.gc, anchor)
        self.max_tick = round(self.tg[-1][0] * 60 / config["dt_s"])
        self.tick = 0

    def advance(self, count):
        if type(count) is not int or count < 0 or self.tick + count > self.max_tick:
            raise ValueError("calcite receiver reference ends at 99 minutes")
        self.tick += count

    def inventory(self, minutes):
        captured = self.initial_mol * interpolate(self.tg, minutes)
        gc_captured = self.gc_scale * integrate(self.gc, minutes)
        remaining = self.initial_mol - captured
        solid_mass = remaining * CAO + captured * CALCITE
        residual = math.fsum((solid_mass, -self.initial_mol * CAO, -captured * CO2))
        return {
            "co2_captured_mol": captured,
            "gc_inferred_captured_mol": gc_captured,
            "outlet_capture_fraction": interpolate(self.gc, minutes),
            "cao_remaining_mol": remaining,
            "calcite_formed_mol": captured,
            "solid_mass_kg": solid_mass,
            "mass_residual_kg": residual,
        }

    def report(self):
        time_s = self.tick * self.config["dt_s"]
        return {"tick": self.tick, "time_s": time_s, "calcite_receiver": {
            **self.inventory(time_s / 60),
            "remaining_ticks": self.max_tick - self.tick,
            "temperature_k": self.data["uptake"]["temperature_k"],
            "co2_ppm": self.data["uptake"]["co2_ppm"],
            "dsc_enthalpy_j_mol": self.data["calorimetry"]["dsc_enthalpy_j_mol"],
        }}

    def qualification(self):
        rows = []
        for minutes in self.data["uptake"]["comparison_times_min"]:
            inventory = self.inventory(minutes)
            residual = inventory["gc_inferred_captured_mol"] / inventory["co2_captured_mol"] - 1
            rows.append({"time_min": minutes, **inventory, "signed_relative_delta": residual})
        return {
            "uptake_consistency": all(abs(row["signed_relative_delta"]) < HOLDOUT_RELATIVE_LIMIT for row in rows),
            "uptake_holdout": rows,
            "uptake_holdout_relative_limit": HOLDOUT_RELATIVE_LIMIT,
            "inferred_gc_inlet_co2_mol_per_min": self.gc_scale,
            "evidence_sha256": self.engine,
            "conditions": {
                "temperature_k": self.data["uptake"]["temperature_k"],
                "inlet_co2_ppm": self.data["uptake"]["co2_ppm"],
                "dry_gas": True, "sample_kg": self.data["uptake"]["initial_sample_kg"],
            },
            "calorimetry": self.data["calorimetry"],
        }

    def checkpoint(self):
        payload = {"schema": CHECKPOINT, "config": digest(self.config), "engine": self.engine,
                   "adapter": self.adapter, "tick": self.tick}
        return {"payload": payload, "sha256": digest(payload)}

    def restore(self, checkpoint):
        payload = checkpoint["payload"]
        identity = self.checkpoint()["payload"]
        tick = payload["tick"]
        if (set(checkpoint) != {"payload", "sha256"} or set(payload) != set(identity)
                or checkpoint["sha256"] != digest(payload)
                or any(payload[key] != identity[key] for key in ("schema", "config", "engine", "adapter"))
                or type(tick) is not int or not 0 <= tick <= self.max_tick):
            raise ValueError("calcite receiver checkpoint identity")
        self.tick = tick


def assess_live(worker, saved, reference):
    """Measure applicability at a verified passive endpoint without stepping it."""
    from chemistry_calcite_live import SCHEMA as LIVE
    from chemistry_workspace import restore_run

    if saved["session"]["config"]["schema"] != LIVE:
        raise ValueError("receiver admission requires a passive live calcite run")
    model, _ = restore_run(worker, saved)
    if model.native is None:
        raise ValueError("receiver admission requires an advanced native endpoint")
    native = model.native["data"]
    gas = model.request["properties"]
    volume = math.prod(model.request["length_m"]) / model.n
    carrier_moles = gas["density_kg_m3"] * volume / DRY_AIR_MOLAR_MASS
    peak = max(native["smoke_kg"]) / CO2
    temperatures = [gas["reference_temperature_k"] + energy /
                    (gas["density_kg_m3"] * volume * gas["heat_capacity_j_kg_k"])
                    for energy in native["energy_j"]]
    conditions = reference.qualification()["conditions"]
    # These references describe an isothermal bed and reaction enthalpy.
    # The live transport geometry supplies neither a bed nor a measured heat path.
    return {
        "status": "blocked",
        "record_sha256": saved["sha256"], "tick": model.tick,
        "gas_temperature_range_k": [min(temperatures), max(temperatures)],
        "estimated_peak_cell_co2_ppm": 1e6 * peak / (peak + carrier_moles),
        "reference_receiver_conditions": conditions,
        "uptake_reference_consistent": reference.qualification()["uptake_consistency"],
        "open_requirements": [
            "Receiver temperature, CO2 exposure and contact geometry matched to independent uptake observations",
            "A measured thermal path with signed heat transfer and its effect on the live source",
        ],
        "capture_enabled": False, "heat_return_enabled": False,
    }


def main():
    from chemistry_workspace import publish_new
    from scene_runtime.common import read

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--assess-live", type=Path)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if (args.assess_live is None) != (args.library is None):
        parser.error("--assess-live and --library are required together")
    try:
        model = ReceiverReference(read(args.reference))
        report = model.qualification()
        if args.assess_live:
            report["live_admission"] = assess_live(args.library, read(args.assess_live), model)
        if args.output:
            publish_new(args.output, report)
        else:
            print(json.dumps(report, sort_keys=True, allow_nan=False))
        return 2 if args.assess_live or not report["uptake_consistency"] else 0
    except (ValueError, OSError, TypeError, KeyError, OverflowError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
