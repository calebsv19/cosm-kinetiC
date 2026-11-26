"""SR3 closed static-face binding. Native numerical and receiver owners stay intact."""
import copy
from pathlib import Path
from .common import read,require,sha,write
from .sr1 import inspect as inspect_sr1

SCHEMA='physics_scene_inert_exchange/v1'
VARIANTS=('reference','exchange_off','delivery_cutoff','gas_half','fire_half','exchange_half','packet','cooling')
ROLES={'fire':'live_source','fluid':'live','object':'fluid_substate','particle':'recorded_observer','collision':'diagnostic','render':'observer'}

def create(path,experiment,verifier,workers,variant='reference'):
    from coupling.inert_cases import recipe
    require(variant in VARIANTS,'SR3 variant')
    experiment=Path(experiment).resolve();verifier=Path(verifier).resolve()
    result=inspect_sr1(experiment,verifier)
    package=read(experiment/'package.json');geometry=read(experiment/'representations.json')
    region=next(r for r in geometry['regions'] if r['region_id']=='sr_block/x_minus')
    c=recipe(tuple(map(str,workers)),live=True)
    c['source']['run_id']='scene-runtime-sr3-reference'
    if variant=='exchange_off':c['fluid']['inert_object']['h_w_m2_k']=0
    if variant=='cooling':c['fluid']['inert_object']['initial_temperature_k']=305.
    if variant=='delivery_cutoff':c['source_delivery']={'schema':'fire_fluid_delivery_cutoff/v1','active_windows':6}
    if variant=='gas_half':c['fluid']['momentum_dt_s']=.0025;c['periods'][1]=[1,400]
    if variant in ('fire_half','exchange_half'):
        c['source']['dt_s']=.01;c['periods'][0]=[1,100]
    if variant=='exchange_half':c['periods'][2]=[1,20];c['windows']=24
    if variant=='packet':c['native_packet_steps']=7
    d=dict(schema=SCHEMA,experiment=str(experiment),verifier=str(verifier),variant=variant,
           scene_digest=read(experiment/'result.json')['bundle_sha256'],geometry_digest=sha(experiment/'representations.json'),
           object_id='sr_block',material_id='sr_inert',region=region,frame='right_handed_z_up_meters',
           roles=ROLES,law=dict(schema='prescribed_isothermal_capacity/v1',capacity_j_k=10.,
               h_w_m2_k=0. if variant=='exchange_off' else 2.,initial_temperature_k=305. if variant=='cooling' else 300.,support_depth_m=.125),configuration=c)
    validate(d);write(path,d);return d

def validate(d):
    from coupling.inert_cases import recipe
    keys={'schema','experiment','verifier','variant','scene_digest','geometry_digest','object_id','material_id','region','frame','roles','law','configuration'}
    require(type(d) is dict and set(d)==keys and d['schema']==SCHEMA,'SR3 descriptor keys/schema')
    require(d['variant'] in VARIANTS,'SR3 variant')
    require(d['roles']==ROLES,'unsupported participant role')
    require((d['object_id'],d['material_id'],d['frame'])==('sr_block','sr_inert','right_handed_z_up_meters'),'SR3 object/frame identity')
    geometry=read(Path(d['experiment'])/'representations.json')
    require(d['geometry_digest']==sha(Path(d['experiment'])/'representations.json'),'SR3 geometry digest')
    require(d['scene_digest']==read(Path(d['experiment'])/'result.json')['bundle_sha256'],'SR3 scene digest')
    require(d['region']==next(r for r in geometry['regions'] if r['region_id']=='sr_block/x_minus'),'SR3 region identity')
    require(d['region']['normal']==[-1,0,0] and d['region']['origin_m']==[.375,.5,.1875] and d['region']['area_m2']==.0625,'SR3 region orientation/area')
    c=d['configuration'];workers=tuple(c[k] for k in ('growth_root','fire_worker','fluid_worker','clock_worker'))
    expected=recipe(workers,live=True);expected['source']['run_id']='scene-runtime-sr3-reference'
    v=d['variant']
    if v=='exchange_off':expected['fluid']['inert_object']['h_w_m2_k']=0
    if v=='cooling':expected['fluid']['inert_object']['initial_temperature_k']=305.
    if v=='delivery_cutoff':expected['source_delivery']={'schema':'fire_fluid_delivery_cutoff/v1','active_windows':6}
    if v=='gas_half':expected['fluid']['momentum_dt_s']=.0025;expected['periods'][1]=[1,400]
    if v in ('fire_half','exchange_half'):expected['source']['dt_s']=.01;expected['periods'][0]=[1,100]
    if v=='exchange_half':expected['periods'][2]=[1,20];expected['windows']=24
    if v=='packet':expected['native_packet_steps']=7
    require(c==expected,'SR3 physical recipe/cadence mismatch')
    o=c['fluid']['inert_object']
    require(d['law']==dict(schema='prescribed_isothermal_capacity/v1',capacity_j_k=o['capacity_j_k'],h_w_m2_k=o['h_w_m2_k'],initial_temperature_k=o['initial_temperature_k'],support_depth_m=o['support_depth_m']),'SR3 law/configuration mismatch')
    return d


def support_cells(d):
    # x_minus spans y=[6,10), z=[1,5); two gas layers precede x=6.
    cells=[x+16*(y+16*z) for z in range(1,5) for y in range(6,10) for x in range(4,6)]
    require(len(cells)==32 and 16*(1/16)**2==d['region']['area_m2'],'SR3 support/face area')
    return cells

def scene_binding(d):
    bound={k:copy.deepcopy(d[k]) for k in ('schema','scene_digest','geometry_digest','object_id','material_id','region','frame','roles','law')}
    bound['support_cells']=support_cells(d);bound['support_volume_m3']=32/16**3
    bound['native_axis']=0;bound['native_side']=-1
    return bound
