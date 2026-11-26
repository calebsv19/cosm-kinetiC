"""One qualified shape recipe; numerical geometry preparation stays with Ball."""
import math
from pathlib import Path
from .common import call, encoded, sha, write

FACES = [(0,2,1),(0,3,2),(4,5,6),(4,6,7),(0,1,5),(0,5,4),
         (1,2,6),(1,6,5),(2,3,7),(2,7,6),(3,0,4),(3,4,7)]


def cube(path, size):
    a = size/2
    vertices = [(-a,-a,-a),(a,-a,-a),(a,a,-a),(-a,a,-a),
                (-a,-a,a),(a,-a,a),(a,a,a),(-a,a,a)]
    lines = ['solid sr1']
    for face in FACES:
        lines += ['facet normal 0 0 0', 'outer loop']
        lines += ['vertex '+' '.join(format(x, '.17g') for x in vertices[i]) for i in face]
        lines += ['endloop', 'endfacet']
    path.write_text('\n'.join(lines+['endsolid sr1', '']))


def quaternion(m):
    t = m[0]+m[4]+m[8]
    if t > 0:
        s = math.sqrt(t+1)*2
        return [s/4, (m[7]-m[5])/s, (m[2]-m[6])/s, (m[3]-m[1])/s]
    i = max(range(3), key=lambda k:m[k*3+k]); j=(i+1)%3; k=(i+2)%3
    s = math.sqrt(1+m[i*3+i]-m[j*3+j]-m[k*3+k])*2
    q=[0.,0.,0.,0.];q[i+1]=s/4;q[0]=(m[k*3+j]-m[j*3+k])/s
    q[j+1]=(m[j*3+i]+m[i*3+j])/s;q[k+1]=(m[k*3+i]+m[i*3+k])/s
    return q


def prepare(root, recipe, ball):
    assets = root/'assets'; assets.mkdir()
    size = recipe['upper_m'][0]-recipe['lower_m'][0]
    for name, edge in [('sr_block_asset', size), ('sr_probe_asset', .025)]:
        cube(assets/(name+'.stl'), edge)
        call([ball, 'prepare', assets/(name+'.stl'), name, assets/name])
    aset = {'schema':'ball_rigid_asset_set_v1', 'assets':[
        {'asset_id':n, 'root':n} for n in ('sr_block_asset','sr_probe_asset')]}
    write(assets/'asset_set.json', aset)
    catalog = call([ball,'catalog',assets/'asset_set.json'])
    write(root/'catalog.json', catalog)
    deps = []
    asset_files = {}
    for name in ('sr_block_asset','sr_probe_asset'):
        asset_files[name] = {}
        for path in sorted((assets/name).iterdir()):
            if not path.is_file():
                raise ValueError('asset preparation produced a non-file')
            identity = name+'/'+path.name
            deps.append(dict(kind='rigid_asset', identity=identity, path=str(path)))
            asset_files[name][path.name] = 'dependencies/rigid_asset/'+sha(path)
    deps.append(dict(kind='catalog',identity='ball_catalog',path=str(root/'catalog.json')))
    center = [(a+b)/2 for a,b in zip(recipe['lower_m'],recipe['upper_m'])]
    objects, bindings = [], []
    for index, name in enumerate(('sr_block_asset','sr_probe_asset')):
        m = next(a for a in catalog['assets'] if a['asset_id']==name)
        pos = center if index==0 else [recipe['lower_m'][0]-.05,center[1],center[2]]
        objid = recipe['object_id'] if index==0 else 'sr_probe'
        objects.append(dict(object_id=objid,object_type='mesh_asset_instance',space_mode_intent='3d',
            dimensional_mode='full_3d',geometry_ref=dict(kind='mesh_asset',id=m['mesh_asset_id']),
            material_ref=dict(id=recipe['material_id']),
            transform=dict(position=dict(zip('xyz',pos)),rotation=dict.fromkeys('xyz',0),scale=dict.fromkeys('xyz',1)),
            flags=dict(visible=index==0,locked=index==0,selectable=True),
            extensions=dict(line_drawing=dict(runtime_mesh_path=asset_files[name]['visible.json']))))
        binding = {k:v for k,v in m.items() if k not in ('asset_id','shape','child_count','inertia_per_kg')}
        binding.update(object_id=objid,body_id=41+index,role='static' if index==0 else 'dynamic',
            motion_owner='authored' if index==0 else 'simulation',collides=True,collision_asset_id=name,
            orientation_wxyz=quaternion(m['principal_to_source']),linear_velocity_mps=[0,0,0] if index==0 else [.5,0,0],
            angular_velocity_radps=[0,0,0],mass_kg=0 if index==0 else .01,
            principal_inertia_kgm2=[v*(0 if index==0 else .01) for v in m['inertia_per_kg']],restitution=0,friction=0)
        bindings.append(binding)
    scene=dict(schema_family='codework_scene',schema_variant='scene_authoring_v1',schema_version=1,
        scene_id=recipe['scene_id'],space_mode_intent='3d',space_mode_default='3d',unit_system='meters',world_scale=1,
        objects=objects,hierarchy=[],materials=[dict(material_id=recipe['material_id'])],
        lights=[dict(light_id='sr_review_light',kind='sphere',position=dict(x=10,y=-10,z=10),radius=.001,
                     intensity=1,falloff_distance=30,color=dict(r=1,g=1,b=1),enabled=True,moving=False)],
        cameras=[],constraints=[],
        extensions=dict(rigid_scene=dict(schema='core_rigid_scene_v1',coordinate_system=recipe['coordinate_system'],
            rate_numerator=240,rate_denominator=1,origin_tick=0,end_tick=recipe['collision_ticks'],gravity_mps2=[0,0,0],
            contact_policy='min_restitution_geometric_friction_v1',bindings=bindings),
            sr1=dict(schema='physics_scene_sr1_binding/v1',object_id=recipe['object_id'])))
    package=dict(schema='physics_scene_sr1_package/v1',recipe=recipe,asset_files=asset_files,
                 catalog_path='dependencies/catalog/'+sha(root/'catalog.json'))
    write(root/'authoring.json',scene);write(root/'package.json',package)
    request=dict(authoring=str(root/'authoring.json'),package=str(root/'package.json'),dependencies=deps)
    write(root/'publish.json',request)
    return request
