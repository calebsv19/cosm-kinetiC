"""Display and reproduce frozen MaCFP PMMA slab comparisons."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
from statistics import mean

from chemistry_pmma_validate import SAMPLES, crossing, run_case
from chemistry_reactor import digest

BUNDLE = Path(__file__).resolve().parents[1] / "data/chemistry/pmma_comparison_v1.json"
SCHEMA = "chemistry-pmma-comparison/v1"
EARLY_WINDOW = 40, 80


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_bundle(path=BUNDLE):
    bundle = json.loads(path.read_text())
    seal = bundle.pop("sha256")
    if bundle["schema"] != SCHEMA or digest(bundle) != seal:
        raise ValueError("PMMA comparison bundle digest mismatch")
    return bundle


def rows_for(case, arm):
    return [[time, measured, predicted] for (time, measured), predicted in
            zip(case["measured"], case["predictions"][arm], strict=True)]


def score(case, rows):
    flux, kind, replicate = case["identity"]
    if kind == "Mass":
        initial_grams = SAMPLES[flux, kind, replicate][0]
        crossings = [crossing(rows, column, .5 * initial_grams) for column in (1, 2)]
        if None in crossings:
            raise ValueError("Pinned PMMA curves lack a half-mass crossing")
        metrics = {"measured_half_mass_s": crossings[0], "predicted_half_mass_s": crossings[1],
                   "half_mass_delay_s": crossings[1] - crossings[0]}
    else:
        lo, hi = EARLY_WINDOW
        residuals = [predicted - measured for time, measured, predicted in rows if lo <= time <= hi]
        if not residuals:
            raise ValueError("Pinned PMMA curve lacks early temperature observations")
        metrics = {"early_start_s": lo, "early_end_s": hi,
                   "early_bias_k": mean(residuals), "early_samples": len(residuals)}
    return metrics


def inspect(bundle, kind, index, arm):
    if kind not in ("Mass", "Temp") or arm not in bundle["arms"] or type(index) is not int:
        raise ValueError("Invalid PMMA trace or property choice")
    candidates = [case for case in bundle["cases"] if case["identity"][1] == kind]
    candidates.sort(key=lambda case: (-case["identity"][0], case["identity"][2]))
    index %= len(candidates)
    case = candidates[index]
    rows = rows_for(case, arm)
    flux, _, replicate = case["identity"]
    title, unit = ("PMMA mass", "g") if kind == "Mass" else ("Back-surface temperature", "K")
    return {
        "schema": SCHEMA,
        "kind": kind, "index": index, "trace_count": len(candidates),
        "flux_kw_m2": flux, "replicate": replicate,
        "source": case["source"], "source_sha256": case["source_sha256"],
        "provenance": bundle["provenance"], "arm": arm, "properties": bundle["arms"][arm],
        "case_inputs": case["inputs"], "metrics": score(case, rows),
        "series": {"id": "value", "label": title, "unit": unit},
        "curves": [[{"time_s": row[0], "values": {"value": row[column]}} for row in rows]
                   for column in (1, 2)],
    }


def replay_case(job):
    directory, material, case, arm, settings = job
    source = directory / case["source"]
    if sha256(source) != case["source_sha256"]:
        raise ValueError(f"Pinned PMMA measurement changed: {source.name}")
    material = dict(material, cp_j_kg_k=settings["cp_j_kg_k"], emissivity=settings["emissivity"])
    actual = run_case(directory, material, tuple(case["identity"]), settings["cells"], settings["dt_s"],
                      reactions=settings["reactions"], absorption=settings["absorption_m_inv"],
                      convection=settings["convection_w_m2_k"],
                      pmma_heat_capacity=settings.get("heat_capacity"))
    if (actual["sha256"] != case["source_sha256"] or actual["inputs"] != case["inputs"] or
            actual["history"] != rows_for(case, arm)):
        raise ValueError(f"Frozen PMMA replay differs: {arm}, {source.name}")
    return {"arm": arm, "trace": source.name, "samples": len(actual["history"]),
            "source_sha256": actual["sha256"], "metrics": score(case, actual["history"]),
            "max_mass_residual_kg": actual["max_mass_residual_kg"],
            "max_energy_residual_j": actual["max_energy_residual_j"]}


def replay(bundle, calibration, directory, jobs):
    frozen = calibration.read_bytes()
    if hashlib.sha256(frozen).hexdigest() != bundle["provenance"]["calibration_sha256"]:
        raise ValueError("PMMA replay requires the pinned calibration")
    material = json.loads(frozen)
    inputs = [(directory, material, case, arm, settings)
              for arm, settings in bundle["arms"].items() for case in bundle["cases"]]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        return list(pool.map(replay_case, inputs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--slab-directory", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=2, choices=range(1, 9))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    try:
        bundle = load_bundle(args.bundle)
        results = replay(bundle, args.calibration, args.slab_directory, args.jobs)
        with args.output.open("x") as target:
            json.dump({"exact_histories": True, "cases": results}, target, indent=2)
    except (KeyError, ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
