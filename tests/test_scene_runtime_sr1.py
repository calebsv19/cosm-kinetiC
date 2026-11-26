#!/usr/bin/env python3
"""Independent SR1 geometry, custody, refusal and relocated process readback checks."""
import argparse
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from scene_runtime.common import call, encoded, read, require, sha, write
from scene_runtime.admission import admit, recipe_valid
from scene_runtime.sr1 import inspect, run


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--result',type=Path,required=True)
    p.add_argument('--bundle-tool',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();result=a.result.resolve();a.output.mkdir(parents=True,exist_ok=False)
    before={str(p.relative_to(result)):sha(p) for p in result.rglob('*') if p.is_file()}
    checked=[]
    def check(name,ok):
        require(ok,name);checked.append(name)
    def refusal(name,fn):
        try:fn()
        except (ValueError,KeyError,StopIteration):checked.append(name)
        else:raise AssertionError('accepted invalid case: '+name)
    observed=inspect(result,a.bundle_tool)
    gas=read(result/'gas.json');data=gas['state']['data'];mask=gas['fields']['solid_mask']
    recipe=read(result/'compiled/scene_package.json')['recipe']
    refusal('occupied destination preserved before consumers',lambda:run(result,recipe,None,None,None,None,None,None))
    lo,hi=recipe['lower_m'],recipe['upper_m']
    # Independent cell-center oracle; does not call the production topology adapter.
    expected=[int(all(lo[d]<(v+.5)/16<hi[d] for d,v in enumerate((i,j,k))))
              for k in range(16) for j in range(16) for i in range(16)]
    check('independent native mask / 64 occupied cells',mask==expected and sum(mask)==64)
    check('zero source gas endpoint',all(v==0 for key in ('energy_j','smoke_kg','pressure_pa','face_velocity_m_s') for v in data[key]))
    check('accepted gas clock',data['steps']==20 and abs(data['time_s']-.1)<1e-14)
    collision=read(result/'collision.json');frames=collision['frames']
    bodies=lambda f:next(b for b in f['bodies'] if b['object_id']=='sr_block')
    check('49 exact target poses',len(frames)==49 and all(bodies(f)==bodies(frames[0]) for f in frames))
    check('real collision response',sum(f['impulse_kg_mps'] for f in frames)>0 and
          next(b for b in frames[-1]['bodies'] if b['object_id']=='sr_probe')['velocity_mps'][0]<.5)
    g=observed['representations']
    check('six complete outward face regions',len(g['regions'])==6 and sum(r['area_m2'] for r in g['regions'])==.375 and
          sorted(t for r in g['regions'] for t in r['visual_triangle_indices'])==list(range(12)))
    ray=read(result/'render_summary.json')
    block=next(o for o in ray['evaluated_objects'] if o['object_id']=='sr_block')
    check('renderer reads exact native target pose',block['position']==bodies(frames[0])['position_m'] and block['source_tick']==0)
    check('renderer loaded actual mesh',ray['scene_applied'] and ray['frames_rendered']==1 and
          ray['prepared_scene_cache']['cached_triangle_count']==12 and ray['object_audit'][0]['primary_hit_pixels']>0)
    check('same final runtime consumer',Path(ray['runtime_scene_path'])==result/'compiled/scene_runtime.json')
    for name,edit in [
        ('frame mismatch',lambda r:r.update(coordinate_system='right_handed_y_up_meters')),
        ('unaligned obstacle',lambda r:r['lower_m'].__setitem__(0,.376)),
        ('missing required capability',lambda r:r['required_capabilities'].pop()),
        ('unknown required capability',lambda r:r['required_capabilities'].__setitem__(0,'particle_impact')),
        ('unknown recipe schema',lambda r:r.update(schema='physics_scene_sr1_recipe/v2')),
        ('unadmitted cadence',lambda r:r.update(fluid_dt_s=.01))]:
        changed=copy.deepcopy(recipe);edit(changed);refusal(name,lambda r=changed:recipe_valid(r))
    duplicate=a.output/'duplicate.json';duplicate.write_text('{"unit_system":"meters","unit_system":"feet"}')
    refusal('duplicate keys',lambda:read(duplicate))
    # Recompile semantic mismatches with valid fresh provenance, so digest rejection cannot mask admission errors.
    original=read(result/'publish.json')
    for index,(name,edit) in enumerate([
        ('unit mismatch',lambda s:s.update(unit_system='feet')),
        ('world scale applied twice',lambda s:s.update(world_scale=2)),
        ('object transform mismatch',lambda s:next(o for o in s['objects'] if o['object_id']=='sr_block')['transform']['scale'].update(x=2)),
        ('conflicting pose writer',lambda s:next(o for o in s['objects'] if o['object_id']=='sr_block')['extensions'].update(animation={'enabled':True}))]):
        stage=a.output/('semantic-'+str(index));stage.mkdir()
        scene=read(result/'authoring.json');edit(scene);write(stage/'authoring.json',scene)
        request=dict(original,authoring=str(stage/'authoring.json'));write(stage/'publish.json',request)
        receipt=call([a.bundle_tool,'publish',stage/'publish.json',stage/'compiled'])
        refusal(name,lambda st=stage,rc=receipt:admit(st/'compiled',rc['bundle_sha256'],a.bundle_tool))
    for index,kind in enumerate(('changed','missing','wrong_expected')):
        stage=a.output/('integrity-'+str(index));shutil.copytree(result/'compiled',stage)
        if kind!='wrong_expected':
            payload=next(p for p in (stage/'dependencies').rglob('*') if p.is_file())
            if kind=='missing':payload.unlink()
            else:payload.write_bytes(payload.read_bytes()+b'changed')
        refusal(kind+' dependency refusal',lambda st=stage,k=kind:admit(st,'0'*64 if k=='wrong_expected' else observed['bundle_sha256'],a.bundle_tool))
    relocated=a.output/'relocated';shutil.copytree(result,relocated)
    # Hide the original briefly: a new OS process must need neither original paths nor native solver binaries.
    parked=result.with_name(result.name+'.sr1-readback-hold')
    require(not parked.exists(),'readback hold occupied')
    result.rename(parked)
    try:
        reply=call([sys.executable,'-B',ROOT/'scripts/scene_runtime/sr1.py','--inspect',relocated,'--bundle-tool',a.bundle_tool])
        check('fresh process relocated reopen',reply==observed)
    finally:parked.rename(result)
    after={str(p.relative_to(result)):sha(p) for p in result.rglob('*') if p.is_file()}
    check('all accepted input/result bytes preserved',before==after)
    write(a.output/'verification.json',dict(status='passed',checks=checked,count=len(checked)))
    print(json.dumps(dict(status='passed',checks=len(checked))))


if __name__=='__main__':
    main()
