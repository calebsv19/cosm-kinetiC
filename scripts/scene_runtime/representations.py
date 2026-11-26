"""Explicit SI geometry, face regions and native gas projection for the block."""
from itertools import product
import math
from .common import read, require


def geometry(bundle, scene, package):
    r=package['recipe'];center=[(a+b)/2 for a,b in zip(r['lower_m'],r['upper_m'])]
    mesh=read(bundle/package['asset_files']['sr_block_asset']['visible.json'])
    # Ball's independently prepared visible document is the admitted source geometry.
    vertices=mesh['mesh']['vertices']
    points=vertices
    local=[tuple(p[a] for a in 'xyz') for p in points]
    expected=set(product((-.125,.125),repeat=3))
    require(set(local)==expected and len(mesh['mesh']['triangles'])==12 and mesh['topology_flags']['closed_volume'], 'mesh is not the declared closed cube')
    # Inspect actual triangles rather than trusting local_bounds or a topology label.
    area_by_face={};triangles_by_face={}
    for index,t in enumerate(mesh['mesh']['triangles']):
        a,b,c=[local[t[k]] for k in ('a','b','c')]
        u=[b[i]-a[i] for i in range(3)];v=[c[i]-a[i] for i in range(3)]
        cross=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
        axis=max(range(3),key=lambda i:abs(cross[i]));sign=1 if cross[axis]>0 else -1
        require(all(cross[k]==0 for k in range(3) if k!=axis) and
                all(p[axis]==sign*.125 for p in (a,b,c)), 'invalid face normal/winding')
        key=(axis,sign);area_by_face[key]=area_by_face.get(key,0)+math.sqrt(sum(v*v for v in cross))/2
        triangles_by_face.setdefault(key,[]).append(index)
    require(len(area_by_face)==6 and all(v==.0625 for v in area_by_face.values()), 'face area/coverage mismatch')
    proxy=(bundle/package['asset_files']['sr_block_asset']['collision.bcr3d']).read_text()
    proxy_vertices=[tuple(float.fromhex(x) for x in line.split()[1:]) for line in proxy.splitlines() if line.startswith('v ')]
    require(len(proxy_vertices)==8 and set(proxy_vertices)==expected,'collision proxy geometry mismatch')
    corners=[list(p) for p in product(*zip(r['lower_m'],r['upper_m']))]
    faces=[]
    for axis,name in enumerate('xyz'):
        for sign,label in [(-1,'minus'),(1,'plus')]:
            n=[0,0,0];n[axis]=sign;p=center.copy();p[axis]=r['lower_m' if sign<0 else 'upper_m'][axis]
            faces.append(dict(region_id=r['object_id']+'/'+name+'_'+label,normal=n,origin_m=p,
                              area_m2=area_by_face[(axis,sign)],visual_triangle_indices=triangles_by_face[(axis,sign)]))
    return dict(object_id=r['object_id'],material_id=r['material_id'],coordinate_system=r['coordinate_system'],
                corners_m=corners,volume_m3=.015625,regions=faces,visual_triangles=12)


def fluid_request(package):
    r=package['recipe'];n=16**3
    return dict(schema='physics_sim_open_atmosphere_request/v1',grid=r['grid'],length_m=[1,1,1],
        properties=dict(density_kg_m3=1.2,dynamic_viscosity_pa_s=1.8e-5,heat_capacity_j_kg_k=1005,
                        reference_temperature_k=300,conductivity_w_m_k=0,tracer_diffusivity_m2_s=0),
        momentum_dt_s=r['fluid_dt_s'],initial_face_velocity_m_s=[0.]*(3*n+256),initial_energy_j=[0.]*n,initial_smoke_kg=[0.]*n,
        boundary_policy=dict(schema='physics_sim_open_reservoir_boundary/v1',horizontal='periodic_xy',vertical='solid_bottom_open_top',
            predictor_velocity='no_slip_bottom_zero_gradient_top',pressure_datum_pa=[0,0],inflow_temperature_k=[300,300],
            inflow_smoke_concentration_kg_m3=[0,0],scalar_diffusion='zero_normal_flux'),
        buoyancy=dict(enabled=False,gravity_m_s2=9.81,expansion_per_k=1/300,max_temperature_contrast_fraction=.1),
        solid_box=dict(schema='physics_sim_stationary_box/v1',lower_m=r['lower_m'],upper_m=r['upper_m'],
                       velocity_boundary='no_slip',thermal_boundary='insulated'),state=None,
        steps=[dict(energy_j=[0.]*n,smoke_kg=[0.]*n) for _ in range(r['fluid_steps'])])
