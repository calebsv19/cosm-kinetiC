"""Stage Chemistry helpers and build both native engines through their owning recipes."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def stage(contents, arch):
    resources = contents / "Resources"
    for name in (HERE / "chemistry-python-files.txt").read_text().splitlines():
        target = resources / "scripts" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "scripts" / name, target)
    data = resources / "data/chemistry"
    data.mkdir(parents=True, exist_ok=True)
    for preset in (ROOT / "data/chemistry").glob("*.json"):
        shutil.copyfile(preset, data / preset.name)
    with tempfile.TemporaryDirectory() as scratch:
        for engine, flags in [("transport", []), ("phase", ["--water"])]:
            output = Path(scratch) / engine
            subprocess.run([sys.executable, "-B", ROOT / f"scripts/build_chemistry_{engine}.py",
                            "--output", output, "--arch", arch, *flags], check=True)
            shutil.copy2(output / f"{engine}.dylib", contents / "Frameworks")
    for target in ("MacOS/physics_sim_open_atmosphere_worker",
                   "Frameworks/transport.dylib", "Frameworks/phase.dylib"):
        subprocess.run(["/usr/bin/lipo", contents / target, "-verify_arch", arch], check=True)



if __name__ == "__main__":
    stage(Path(sys.argv[1]).resolve(strict=True), sys.argv[2])
