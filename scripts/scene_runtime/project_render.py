"""Exact accepted-state image export through the existing optiC CLI."""
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys

from .common import read, write, require, sha
from .project import load, history, inspect
from .sr1 import render_request


def render(project, revision, output, renderer, *, observer_growth_root=None):
    root, m, d = load(project)
    observation = inspect(root, revision)
    cp = history(root, m, d)[observation['selected_revision']]
    require(cp['revision'] > 0, 'select a completed exchange for volume rendering')
    output = Path(output).absolute(); renderer = Path(renderer).resolve()
    require(not output.exists() and output == output.resolve(), 'fresh observation output required')
    # Existing accepted-field VF3D exporter; no Fire/gas/clock executable is used.
    exporter_config = dict(d['configuration'])
    if observer_growth_root is not None:
        exporter_config['growth_root'] = str(Path(observer_growth_root).resolve(strict=True))
    sys.path.insert(0, str(Path(exporter_config['growth_root'])/'scripts'))
    from coupling.authoring import export
    export(SimpleNamespace(config=exporter_config, inspect=lambda:cp), output)
    request = render_request(output)
    request['run_id'] = 'sr4_exact_revision_'+str(cp['revision'])
    request['scene']['runtime_scene_path'] = str(root/'scene/compiled/scene_runtime.json')
    request['volume'] = dict(enabled=True,source_kind='manifest',source_path='manifest.json',
        visible=True,affects_lighting=True,sampling_layout='cell_centered')
    request['inspection']['volume_smoke_optics'] = dict(schema='physical_smoke_v1',
        reference_concentration_kg_m3=.0002,mass_extinction_m2_kg=7500,
        scattering_albedo=.65,anisotropy=.35,sky_illumination=True,sky_error_budget=.00001)
    request['render'].update(denoise_enabled=False)
    write(output/'sr4_render_request.json', request)
    before = sha(root/'joint/joint.sqlite3'); engine = sha(renderer)
    for mode, name in [('--preflight','preflight.json'),('--render','render_summary.json')]:
        p = subprocess.run([str(renderer),'--request',str(output/'sr4_render_request.json'),mode,
                            '--summary',str(output/name)],capture_output=True,timeout=180)
        (output/(mode[2:]+'.log')).write_bytes(p.stdout+p.stderr)
        require(p.returncode == 0, 'renderer refused: '+(p.stdout+p.stderr).decode(errors='replace')[-1000:])
    require(sha(root/'joint/joint.sqlite3') == before and sha(renderer) == engine, 'observer changed physics/renderer')
    write(output/'observation.json',dict(inspection=observation, renderer_sha256=engine,
          physical_journal_sha256=before, observer_growth_root=exporter_config['growth_root'],
          exporter_sha256=sha(Path(exporter_config['growth_root'])/'scripts/combined_scene.py'), static_geometry='same stationary SR1 mesh; rigid diagnostic held at its own tick 0',
          field_policy='exact accepted native smoke, cell-centred; no density amplification',
          object_temperature_visualization='numeric diagnostic only; material colour unchanged'))
    return dict(output=str(output), revision=cp['revision'], checkpoint_digest=cp['digest'],
                physics_unchanged=True, preflight=read(output/'preflight.json'), render=read(output/'render_summary.json'))
