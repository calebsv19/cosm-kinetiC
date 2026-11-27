"""Read-only inspection and rendering of a saved calcite chamber endpoint."""
from pathlib import Path

from chemistry_calcite import SCHEMA
from chemistry_reactor import digest
from chemistry_workspace import restore_run
from .common import read, sha, write


def inspect(record_path):
    saved = read(record_path)
    before = sha(record_path)
    if read(record_path) != saved:
        raise ValueError("chemistry run changed during admission")
    if saved["session"]["config"]["schema"] != SCHEMA:
        raise ValueError("scene chemistry observation requires a calcite chamber record")
    model, _ = restore_run("", saved)
    report = model.report()
    snapshot = {
        "schema": "calcite-chamber-scene-observation/v1",
        "tick": report["tick"], "time_s": report["time_s"],
        "record_sha256": saved["sha256"],
        "record_file_sha256": before,
        "checkpoint_sha256": saved["session"]["checkpoint"]["sha256"],
        "provenance": saved["provenance"],
        "geometry": {
            "coordinate_space": "schematic unitless canvas",
            "regions": {
                "source_solid": [28, 100, 242, 168],
                "gas": [284, 100, 242, 168],
                "receiver_solid": [540, 100, 242, 168],
            },
            "vent": {"from": "gas", "to": "exterior"},
            "energy_exchange": {"from": "receiver_solid", "to": "source_solid"},
        },
        "inventory": report["calcite_chamber"],
    }
    if sha(record_path) != before:
        raise ValueError("chemistry run changed during inspection")
    return dict(snapshot, sha256=digest(snapshot))


def draw(snapshot):
    data = snapshot["inventory"]
    panels = [
        ("source_solid", "Calcite source",
         [f"Calcite remaining {data['source_calcite_mol'] * 1e6:.3f} µmol",
          f"CaO formed {data['source_lime_mol'] * 1e6:.3f} µmol",
          f"Solid mass {data['source_solid_kg'] * 1e6:.3f} mg",
          f"Source {data['source_temperature_k']:.2f} K"]),
        ("gas", "Chamber CO₂",
         [f"Created {data['co2_created_mol'] * 1e6:.3f} µmol",
          f"Consumed {data['co2_consumed_mol'] * 1e6:.3f} µmol",
          f"Retained {data['co2_retained_mol'] * 1e6:.3f} µmol",
          f"Vented {data['co2_vented_mol'] * 1e6:.3f} µmol"]),
        ("receiver_solid", "Carbonation receiver",
         [f"CaO remaining {data['receiver_lime_mol'] * 1e6:.3f} µmol",
          f"Calcite formed {data['receiver_calcite_mol'] * 1e6:.3f} µmol",
          f"Heat returned {data['returned_heat_j']:.3f} J",
          f"Pending exchange {data['pending_heat_j']:.5f} J"]),
    ]
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="810" height="332" viewBox="0 0 810 332">',
             '<rect width="810" height="332" fill="#101722"/>',
             '<g font-family="system-ui,sans-serif" fill="#eef4ff">',
             '<text x="28" y="39" font-size="23">Calcite chamber · accepted inventory</text>',
             f'<text x="28" y="67" font-size="15">{data["mode"]} · t = {snapshot["time_s"]:g} s · tick {snapshot["tick"]}</text>']
    for region, name, facts in panels:
        x, y, width, height = snapshot["geometry"]["regions"][region]
        lines.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="8" fill="#202e42"/>')
        lines.append(f'<text x="{x + 15}" y="{y + 31}" font-size="17">{name}</text>')
        for row, fact in enumerate(facts):
            lines.append(f'<text x="{x + 15}" y="{y + 63 + 23 * row}" font-size="14">{fact}</text>')
    lines += [f'<text x="28" y="305" font-size="12">Checkpoint {snapshot["checkpoint_sha256"][:16]} · schematic regions</text>',
              '</g></svg>']
    return "\n".join(lines) + "\n"


def render(record_path, output, snapshot):
    before = sha(record_path)
    if before != snapshot["record_file_sha256"]:
        raise ValueError("chemistry run changed after inspection")
    target = Path(output).absolute()
    if target != target.resolve():
        raise ValueError("chemistry render output must use a physical path")
    target.mkdir()
    image = target / "inventory.svg"
    with image.open("x", encoding="utf-8") as stream:
        stream.write(draw(snapshot))
    if sha(record_path) != before:
        raise ValueError("chemistry run changed during rendering")
    write(target / "observation.json", snapshot)
    return {"output": str(target), "record_file_sha256": before,
            "image_sha256": sha(image), "snapshot_sha256": snapshot["sha256"]}
