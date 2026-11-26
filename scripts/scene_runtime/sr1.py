#!/usr/bin/env python3
"""Run or reopen the bounded static-block experiment through real consumers."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from scene_runtime.common import call, read, require, sha, write
from scene_runtime.admission import admit, recipe_valid
from scene_runtime.fixture import prepare
from scene_runtime.representations import geometry, fluid_request


def inspect(root, tool):
    root=Path(root).resolve()
    record=read(root/'result.json')
    require(record['schema']=='physics_scene_sr1_result/v1','result schema')
    for name,digest in record['files'].items():
        p=root/name
        require(p.resolve().is_relative_to(root) and not p.is_symlink() and sha(p)==digest,'result artifact changed: '+name)
    scene,package=admit(root/'compiled',record['bundle_sha256'],tool)
    g=geometry(root/'compiled',scene,package)
    require(g==read(root/'representations.json'),'representation changed')
    return dict(schema='physics_scene_sr1_inspection/v1',scene_id=scene['scene_id'],object_id=g['object_id'],
                bundle_sha256=record['bundle_sha256'],representations=g,physical_coupling=False,
                participants=dict(collision='recorded diagnostic',gas='recorded obstacle control',render='observation only'),
                verification=record['verification'])


def render_request(root):
    return dict(schema_version='ray_tracing_agent_render_request_v1',run_id='scene_runtime_sr1',
        scene=dict(runtime_scene_path='compiled/scene_runtime.json'),volume=dict(enabled=False),
        render=dict(start_frame=0,frame_count=1,width=320,height=240,normalized_t=0,temporal_frames=1,integrator_3d='direct_light'),
        inspection=dict(camera_position=dict(x=1.2,y=-.6,z=.65),camera_look_at=dict(x=.5,y=.5,z=.1875),
            environment_light_mode='ambient',ambient_strength=.7,background_brightness=.12,object_audit_max_dimension=320),
        resources=dict(max_workers=1),output=dict(root='render',overwrite=False),
        progress=dict(summary_path='render_summary.json',progress_path='render_progress.json'))


def run(output, recipe, ball, fluid, renderer, tool, ball_driver, pack_io):
    recipe_valid(recipe)  # Before output creation or any worker invocation.
    output=Path(output).absolute()
    require(output==output.resolve() and not output.exists(),'fresh physical output required')
    from cfd_evidence import experiment_root
    experiment_root(SCRIPTS.parent, output/'native_attempts')
    tools={n:sha(p) for n,p in dict(ball=ball,fluid=fluid,renderer=renderer,bundle=tool).items()}
    capabilities=call([ball,'capabilities'])
    require(capabilities.get('body_capacity',0)>=2 and capabilities.get('maximum_ticks',0)>=48,'missing collision capability')
    output.mkdir(parents=True,exist_ok=False)
    # An interrupted directory is not an accepted result: result.json publishes last.
    prepare(output,recipe,ball)
    publish=output/'publish.json'
    initial=call([tool,'publish',publish,output/'initial_compiled'])
    scene,package=admit(output/'initial_compiled',initial['bundle_sha256'],tool)
    geometry(output/'initial_compiled',scene,package)
    rigid=call([sys.executable,'-B',ball_driver,'--backend',ball,'--pack-io',pack_io,'run',
        '--scene',output/'initial_compiled/scene_runtime.json','--assets',output/'assets/asset_set.json',
        '--store',output/'rigid','--expected-head','none','--ticks','48'])
    write(output/'rigid_receipt.json',rigid)
    revision=rigid['result_revision']
    bundle=output/'rigid/results'/revision
    require(bundle.is_dir(),'immutable result bundle missing')
    author=read(output/'authoring.json')
    author['extensions']['ray_tracing']=dict(rigid_result=dict(schema='ray_rigid_result_binding_v1',
        bundle_path='../rigid/results/'+revision,result_revision=revision))
    (output/'authoring.json').write_text(json.dumps(author,sort_keys=True,allow_nan=False)+'\n')
    # Bind retained result payloads too; the renderer's existing reader uses their normal container layout.
    request=read(publish)
    for p in sorted(bundle.rglob('*')):
        if p.is_file():
            request['dependencies'].append(dict(kind='rigid_result',identity=str(p.relative_to(bundle)),path=str(p)))
    publish.write_text(json.dumps(request,sort_keys=True)+'\n')
    final=call([tool,'publish',publish,output/'compiled'])
    repeated=call([tool,'publish',publish,output/'determinism_compiled'])
    require(final==repeated,'compiler nondeterministic')
    scene,package=admit(output/'compiled',final['bundle_sha256'],tool)
    g=geometry(output/'compiled',scene,package)
    # All three consumers now receive the same final verified runtime path.
    collision=call([ball,'run',output/'compiled/scene_runtime.json',output/'assets/asset_set.json','48'])
    write(output/'collision.json',collision)
    frames=collision['frames']
    first=next(b for b in frames[0]['bodies'] if b['object_id']==recipe['object_id'])
    require(all(next(b for b in f['bodies'] if b['object_id']==recipe['object_id'])==first for f in frames),'static block moved')
    impulse=sum(f['impulse_kg_mps'] for f in frames)
    require(impulse>0,'probe did not collide')
    from open_atmosphere import run as gas_run
    from coupling.solid_box import topology, blocked_faces
    request=fluid_request(package)
    previous_root=os.environ.get('PHYSICS_SIM_EXPERIMENT_ROOT')
    os.environ['PHYSICS_SIM_EXPERIMENT_ROOT']=str(output/'native_attempts')
    try:
        gas=gas_run(request,fluid)
    finally:
        if previous_root is None:os.environ.pop('PHYSICS_SIM_EXPERIMENT_ROOT',None)
        else:os.environ['PHYSICS_SIM_EXPERIMENT_ROOT']=previous_root
    mask=topology(request);blocked=blocked_faces(request,mask);data=gas['state']['data']
    require(gas['fields']['solid_mask']==mask and sum(mask)==64,'native solid identity')
    require(all(data['face_velocity_m_s'][i]==0 for i in blocked),'blocked native flow')
    require(all(v==0 for key in ('energy_j','smoke_kg','pressure_pa','face_velocity_m_s') for v in data[key]),'zero-source state changed')
    require(data['steps']==20 and abs(data['time_s']-.1)<1e-14,'native time')
    write(output/'gas.json',gas);write(output/'representations.json',g)
    write(output/'render_request.json',render_request(output))
    for mode,summary in [('--preflight','preflight.json'),('--render','render_summary.json')]:
        p=subprocess.run([str(renderer),'--request',str(output/'render_request.json'),mode,'--summary',str(output/summary)],capture_output=True,timeout=180)
        (output/(mode[2:]+'.log')).write_bytes(p.stdout+p.stderr)
        require(p.returncode==0,'render consumer refused: '+(p.stdout+p.stderr).decode(errors='replace')[-1500:])
    ver=dict(static_pose_preserved=True,collision_impulse_kg_m_s=impulse,solid_cells=sum(mask),blocked_faces=len(blocked),
             gas_steps=data['steps'],gas_time_s=data['time_s'],deterministic_bundle=True,geometry_parity=True,
             rendered=True,physical_coupling=False)
    files={str(p.relative_to(output)):sha(p) for p in sorted(output.rglob('*')) if p.is_file()}
    require(tools=={n:sha(p) for n,p in dict(ball=ball,fluid=fluid,renderer=renderer,bundle=tool).items()},'consumer executable changed during run')
    write(output/'result.json',dict(schema='physics_scene_sr1_result/v1',bundle_sha256=final['bundle_sha256'],
        files=files,verification=ver,tools=tools))
    return inspect(output,tool)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    dest=p.add_mutually_exclusive_group(required=True)
    dest.add_argument('--output',type=Path);dest.add_argument('--inspect',type=Path)
    p.add_argument('--recipe',type=Path,default=SCRIPTS.parent/'tests/fixtures/scene_runtime_sr1/recipe.json')
    p.add_argument('--bundle-tool',type=Path,required=True)
    for n in ('ball-native','fluid-worker','renderer','ball-driver','pack-io'):
        p.add_argument('--'+n,type=Path)
    a=p.parse_args()
    if a.inspect:
        result=inspect(a.inspect,a.bundle_tool.resolve())
    else:
        for n in ('ball_native','fluid_worker','renderer','ball_driver','pack_io'):
            if getattr(a,n) is None:p.error('--'+n.replace('_','-')+' required for run')
        result=run(a.output,read(a.recipe),a.ball_native.resolve(),a.fluid_worker.resolve(),a.renderer.resolve(),
                   a.bundle_tool.resolve(),a.ball_driver.resolve(),a.pack_io.resolve())
    print(json.dumps(result,sort_keys=True,allow_nan=False))


if __name__=='__main__':
    main()
