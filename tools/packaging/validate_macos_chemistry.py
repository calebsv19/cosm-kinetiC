"""Compare native packaged saves with controls from the same sealed worker."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def validate(app, output, python):
    contents = app.resolve(strict=True) / "Contents"
    resources = contents / "Resources"
    worker = contents / "MacOS/physics_sim_open_atmosphere_worker"
    launcher = worker.with_name("physics-sim-launcher")
    helper = resources / "scripts/chemistry_run.py"
    for entry in (resources / "scripts/chemistry_workspace.py", helper, worker):
        if not entry.is_file():
            raise ValueError(f"Missing packaged Chemistry dependency: {entry.name}")
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        home = root / "home"
        home.mkdir()
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("PHYSICS_SIM_", "PYTHON", "DYLD_"))}
        env.update(HOME=str(home), PHYSICS_SIM_CHEMISTRY_PYTHON=python,
                   PHYSICS_SIM_PACKAGE_RUNTIME_ROOT=str(root / "worker"),
                   PHYSICS_SIM_EXPERIMENT_ROOT=str(root / "evidence"),
                   PHYSICS_SIM_LOG_DIR=str(output / "logs"))

        def run(argv, **extra):
            subprocess.run(argv, env={**env, **extra}, cwd=root, check=True, timeout=180)

        def headless(source, argument, steps, target):
            run([python, "-E", "-s", "-B", helper, "--library", worker, argument,
                 source, "--steps", str(steps), "--output", target])

        run([launcher, "--self-test"])
        modes = ("passive", "capture")
        presets = {mode: resources / f"data/chemistry/calcite_controlled_{mode}_v1.json"
                   for mode in modes}
        for mode in modes:
            headless(presets[mode], "--config", 601, output / f"{mode}-cut.json")

        for mode, other in zip(modes, reversed(modes)):
            saves = root / mode
            saves.mkdir()
            run([launcher], PHYSICS_SIM_CHEMISTRY_PRESET_TEST="calcite-capture",
                PHYSICS_SIM_CHEMISTRY_ROOT=str(saves),
                PHYSICS_SIM_CHEMISTRY_INITIAL=str(presets[mode]),
                PHYSICS_SIM_CHEMISTRY_COMPARE_FIXTURE=str(output / f"{other}-cut.json"))
            saved, = saves.glob("experiment-*.json")
            if saved.read_bytes() != (output / f"{mode}-cut.json").read_bytes():
                raise ValueError(f"{mode} native and headless saves differ")
            comparison = json.loads((saves / "comparison-proof.json").read_bytes())
            if comparison["accepted_tick"] != 601:
                raise ValueError(f"{mode} native reopen tick differs")
            for key, expected in (("run_a", mode), ("run_b", other)):
                record = json.loads((output / f"{expected}-cut.json").read_bytes())
                if comparison[key]["record_sha256"] != record["sha256"]:
                    raise ValueError(f"{mode} comparison selected a different {expected} record")
            (output / f"{mode}-comparison.json").write_text(json.dumps(comparison) + "\n")
            final = output / f"{mode}-final.json"
            headless(saved, "--resume", 6599, final)
            control = root / f"{mode}-uninterrupted.json"
            headless(presets[mode], "--config", 7200, control)
            if final.read_bytes() != control.read_bytes():
                raise ValueError(f"{mode} resumed and uninterrupted records differ")
            print(mode, "native reopen 601, exact continuation 7200",
                  hashlib.sha256(final.read_bytes()).hexdigest(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    args = parser.parse_args()
    validate(args.app, args.output_root.resolve(),
             os.environ.get("PHYSICS_SIM_CHEMISTRY_PYTHON") or sys.executable)
