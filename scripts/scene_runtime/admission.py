"""Fail-closed admission for one static block. Extensions alone confer no support."""
import math
from pathlib import Path
from .common import call, read, require, sha, vector

CAPABILITIES = {'static_convex_collision', 'aligned_insulated_gas_obstacle', 'mesh_observation'}
RECIPE_KEYS = {'schema','scene_id','object_id','material_id','coordinate_system','lower_m','upper_m',
               'grid','required_capabilities','fluid_steps','fluid_dt_s','collision_ticks'}


def recipe_valid(r):
    require(type(r) is dict and set(r)==RECIPE_KEYS, 'recipe schema keys')
    require(r['schema']=='physics_scene_sr1_recipe/v1', 'unsupported recipe schema')
    require(r['coordinate_system']=='right_handed_z_up_meters', 'coordinate frame mismatch')
    require((r['scene_id'],r['object_id'],r['material_id'])==('sr1_static_block_v1','sr_block','sr_inert'), 'fixture identity')
    require(type(r['required_capabilities']) is list and len(r['required_capabilities'])==3 and
            set(r['required_capabilities'])==CAPABILITIES, 'required capability unsupported or missing')
    lo,hi=vector(r['lower_m']),vector(r['upper_m'])
    require(r['grid']==[16]*3, 'unsupported grid')
    require(all(0<a<b<1 and a*16==round(a*16) and b*16==round(b*16) for a,b in zip(lo,hi)), 'unaligned or invalid box')
    require(all(b-a==.25 for a,b in zip(lo,hi)), 'only the qualified closed cube is supported')
    require(r['fluid_steps']==20 and r['fluid_dt_s']==.005 and r['collision_ticks']==48, 'unsupported cadence or horizon')
    return r


def admit(bundle, expected, tool):
    bundle=Path(bundle)
    call([tool,'verify',bundle,expected])
    scene, package=read(bundle/'scene_runtime.json'),read(bundle/'scene_package.json')
    require(package['schema']=='physics_scene_sr1_package/v1', 'unsupported package')
    r=recipe_valid(package['recipe'])
    require(scene['schema_family']=='codework_scene' and scene['schema_variant']=='scene_runtime_v1' and scene['schema_version']==1, 'runtime schema')
    require(scene['unit_system']=='meters' and scene['world_scale']==1 and scene['space_mode_default']=='3d', 'unit or world scale mismatch')
    require(scene['scene_id']==r['scene_id'] and not scene['hierarchy'] and not scene['constraints'], 'scene identity/hierarchy/constraints')
    require(len(scene['objects'])==2 and {o['object_id'] for o in scene['objects']}=={r['object_id'],'sr_probe'}, 'participant object set')
    require(scene['extensions']['sr1']==dict(schema='physics_scene_sr1_binding/v1',object_id=r['object_id']), 'scene binding')
    rigid=scene['extensions']['rigid_scene']
    require(rigid['coordinate_system']==r['coordinate_system'] and rigid['rate_numerator']==240 and rigid['rate_denominator']==1, 'collision frame/clock')
    target=next(o for o in scene['objects'] if o['object_id']==r['object_id'])
    binding=next(b for b in rigid['bindings'] if b['object_id']==r['object_id'])
    center=[(a+b)/2 for a,b in zip(r['lower_m'],r['upper_m'])]
    require(target['object_type']=='mesh_asset_instance' and target['dimensional_mode']=='full_3d', 'unsupported representation')
    require(target['transform']==dict(position=dict(zip('xyz',center)),rotation=dict.fromkeys('xyz',0),scale=dict.fromkeys('xyz',1)), 'transform mismatch or duplicate pose writer')
    require(target['material_ref']==dict(id=r['material_id']), 'material binding')
    require(set(target['extensions'])=={'line_drawing'} and binding['role']=='static' and binding['motion_owner']=='authored', 'conflicting target writer')
    require(binding['linear_velocity_mps']==[0,0,0] and binding['angular_velocity_radps']==[0,0,0], 'static target velocity')
    files=package['asset_files']['sr_block_asset']
    require(target['extensions']['line_drawing']['runtime_mesh_path']==files['visible.json'], 'visual dependency binding')
    for assets in package['asset_files'].values():
        for path in assets.values():
            q=bundle/path
            require(q.resolve().is_relative_to(bundle.resolve()) and sha(q)==Path(path).name, 'asset payload path/digest')
    catalog=read(bundle/package['catalog_path'])
    m=next(a for a in catalog['assets'] if a['asset_id']=='sr_block_asset')
    require(binding['mesh_asset_id']==target['geometry_ref']['id']==m['mesh_asset_id'] and
            all(binding[k]==m[k] for k in ('source_sha256','mesh_sha256','collision_sha256','source_center_m','principal_to_source')), 'native identity mismatch')
    require(sha(bundle/files['source.stl'])==m['source_sha256'] and sha(bundle/files['visible.json'])==m['mesh_sha256'], 'visible/source digest')
    return scene, package
