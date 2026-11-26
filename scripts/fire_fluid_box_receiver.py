#!/usr/bin/env python3
"""Local joint box Fire and floor receiver demonstration with durable replay."""
import argparse
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import zlib

from coupling.box_fire_exchange import BoxExchange
from coupling.checkpoint_store import CheckpointStore, canonical, sha
from coupling.inert_cases import recipe
from open_atmosphere import SCHEMA, run


def checked(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(raw):
    return base64.b64encode(raw).decode('ascii')


def decoded(value):
    return base64.b64decode(value,validate=True)


class Scene:
    def __init__(self, workers, output, variant, windows):
        from fire_source.box_surface import BoxSurface
        from fire_source.contract import RULES
        self.workers,self.output,self.variant,self.windows=workers,output,variant,windows
        self.rates=dict.fromkeys(RULES,0.)
        self.rates.update(burn_rate=.35,heat_per_burn=4.,heat_diffusion=.025,heat_cooling=.1,
                          ignition_threshold=.10,ignition_gain=8.,burn_cooling=.5,
                          ash_per_fuel=.7,smoke_per_fuel=.15)
        self.surface=BoxSurface((6,6,4),(10,10,8),.0625,.02,self.rates,workers[1],
                                seam_rate=0. if variant=='disconnected' else 10.)
        fluid=recipe(workers,live=True)['fluid']
        fluid['solid_box'].update(lower_m=[.375,.375,.25],upper_m=[.625,.625,.5])
        fluid['inert_object'].update(schema='physics_sim_floor_receiver/v1',axis=2,side=1,
            floor_bounds_ij=[10,6,14,10],capacity_j_k=.03,
            h_w_m2_k=0. if variant in ('transfer-off','disconnected') else 15.,
            support_depth_m=.25)
        self.threshold=.02
        self.fuel_kg_m2=.001
        self.heat_j_kg=40000.
        self.smoke_kg_kg=.05
        self.gas_steps=40 if variant=='time-half' else 20
        self.periods=[[1,50],[1,10*self.gas_steps],[1,10]]
        fluid['momentum_dt_s']=.1/self.gas_steps
        # Match the native surface/gas clocks to the shared planner.
        self.fluid=fluid
        self.exchange=BoxExchange(self.surface,fluid)
        self.binding=dict(variant=variant,windows=windows,periods=self.periods,fluid=fluid,rates=self.rates,
            seam_rate=self.surface.seam_rate,ignition_rise_k=self.threshold,
            fuel_kg_m2=self.fuel_kg_m2,heat_j_kg=self.heat_j_kg,smoke_kg_kg=self.smoke_kg_kg,
            worker_sha256=[hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in workers[1:]],
            adapter_sha256=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (
                Path(__file__),Path(__file__).parent/'coupling/box_fire_exchange.py',
                Path(workers[0])/'scripts/fire_source/box_surface.py',
                Path(workers[0])/'scripts/fire_source/combustible_receiver.py')])
        self.identity=sha(canonical(self.binding))
        self.store=CheckpointStore(output/'journal',self.identity,end_step=windows,
            selected_steps=sorted({min(v,windows) for v in (1,5,10,15,20,windows)}),
            limit=48*1024**2,payload_limit=4*1024**2,genesis_limit=1024**2,index_limit=1024**2)

    def initialize(self):
        from fire_source.combustible_receiver import initial
        self.output.mkdir(parents=True,exist_ok=False)
        # The ordinary clock worker admits at most 32 windows. Compose
        # adjacent plans in the same rational timebase without resetting gas
        # or surface state at a plan boundary.
        plans = []
        for first in range(0,self.windows,32):
            request=dict(periods=self.periods,windows=min(32,self.windows-first),
                         domain=10,plan_id=11+first,plan_ref=12+first,held_return=0,
                         initial_id=1,initial_validation=1,initial_checkpoints=[1,2],history=[])
            path=self.output/f'clock-request-{first}.json'
            path.write_bytes(canonical(request))
            clock=subprocess.run([self.workers[3],str(path)],capture_output=True,timeout=10)
            checked(clock.returncode==0,clock.stderr.decode(errors='replace'))
            plan=json.loads(clock.stdout)
            schedule=plan['schedule']
            checked(len(schedule)==request['windows'],'joint clock window count')
            for n,w in enumerate(schedule):
                checked(w['fire_steps']==5 and w['fluid_steps']==self.gas_steps and
                        w['begin']*10==n*plan['rate'] and w['end']*10==(n+1)*plan['rate'],
                        'joint clock cadence')
            plans.append(dict(first_window=first,clock=plan))
        (self.output/'clock.json').write_bytes(canonical(plans))
        (self.output/'configuration.json').write_bytes(canonical(self.binding))
        gas=run(dict(self.fluid,schema=SCHEMA,state=None,steps=[]),self.workers[2])['state']
        receiver=initial(self.workers[1],.0625,.02,self.rates,5,5)
        checkpoint=dict(gas=gas,faces={k:encoded(v) for k,v in self.surface.initial().items()},
            receiver=encoded(receiver),latched=False,ignition={},edge_first={},fuel={},
            transfer_peak_j=0.,window=0)
        self.store.create()
        self.publish(checkpoint,None,{})

    def publish(self, checkpoint, parent, observations, fault=None):
        raw=canonical(checkpoint)
        return self.store.append(zlib.compress(raw,1),step=checkpoint['window'],
            checkpoint_digest=sha(raw),parent_checkpoint_digest=parent['checkpoint_digest'] if parent else None,
            observations=observations,expected_revision=parent['revision'] if parent else None,fault=fault)

    def step(self, parent, previous):
        from fire_source.combustible_receiver import advance
        from fire_source.contract import areas, state_decode
        window=previous['window']+1
        gas=previous['gas']
        faces={k:decoded(v) for k,v in previous['faces'].items()}
        receiver=decoded(previous['receiver'])
        ignition=dict(previous['ignition'])
        edge_first=dict(previous['edge_first'])
        cumulative=dict(previous['fuel'])
        latched=previous['latched']
        wind=None if self.variant=='wind-off' else self.exchange.wind(gas)
        peak_wind=max((abs(v) for face in wind.values() for row in face for v in row),default=0.) if wind else 0.
        energy,smoke=[0.]*self.exchange.count,[0.]*self.exchange.count
        per_face={}
        seam_roundoff=0.
        for tick in range(1,6):
            t=(window-1)*5+tick
            faces,consumed,seams,roundoff=self.surface.advance(faces,wind)
            seam_roundoff+=roundoff
            for a,_,b,_,q in seams:
                route=f'{a}>{b}' if q>0 else f'{b}>{a}'
                if route not in edge_first:edge_first[route]=t*.02
            q,m,ledger=self.exchange.deposit(self.surface,consumed,self.fuel_kg_m2,
                                            self.heat_j_kg,self.smoke_kg_kg)
            receiver,rc,latched=advance(self.workers[1],receiver,
                gas['data']['inert_object'],300.,self.threshold,latched)
            receiver_areas=areas(dict(width=5,height=5,cell_size_m=.0625))
            mass=math.fsum(a*b*self.fuel_kg_m2 for a,b in zip(receiver_areas,rc,strict=True))
            if mass:
                # Receiver patch covers exactly 4x4 gas cells at the floor.
                for j in range(6,10):
                    for i in range(10,14):
                        q[j*16+i]+=mass*self.heat_j_kg/16
                        m[j*16+i]+=mass*self.smoke_kg_kg/16
            ledger['floor-receiver']=dict(fuel_kg=mass,heat_j=mass*self.heat_j_kg,smoke_kg=mass*self.smoke_kg_kg)
            for name,values in ledger.items():
                row=per_face.setdefault(name,dict.fromkeys(values,0.))
                for key,value in values.items():row[key]+=value
                cumulative[name]=cumulative.get(name,0.)+values['fuel_kg']
            for name,raw in {**faces,'floor-receiver':receiver}.items():
                if name not in ignition and max(state_decode(raw)['fields']['burn'])>.01:
                    ignition[name]=t*.02
            energy=[a+b for a,b in zip(energy,q,strict=True)]
            smoke=[a+b for a,b in zip(smoke,m,strict=True)]
        checked(abs(seam_roundoff)<1e-7,'surface seam conservation')
        for values,key in ((energy,'heat_j'),(smoke,'smoke_kg')):
            checked(math.isclose(math.fsum(values),math.fsum(v[key] for v in per_face.values()),
                rel_tol=1e-12,abs_tol=1e-15),'combined source ledger')
        steps=[dict(energy_j=[v/self.gas_steps for v in energy],
                    smoke_kg=[v/self.gas_steps for v in smoke])]*self.gas_steps
        result=run(dict(self.fluid,schema=SCHEMA,state=gas,steps=steps),self.workers[2])
        gas=result['state']
        checked(gas['data']['steps']==window*self.gas_steps,'accepted gas clock')
        receiver_state=gas['data']['inert_object']
        transfer=receiver_state['gas_to_object_j']
        checkpoint=dict(gas=gas,faces={k:encoded(v) for k,v in faces.items()},
            receiver=encoded(receiver),latched=latched,ignition=ignition,edge_first=edge_first,
            fuel=cumulative,transfer_peak_j=max(previous['transfer_peak_j'],transfer),window=window)
        render_states={**faces,'floor-receiver':receiver}
        burn={k:[round(v*255) for v in state_decode(raw)['fields']['burn']]
              for k,raw in render_states.items()}
        plume=[round(1e10*math.fsum(gas['data']['smoke_kg'][(z*16+y)*16+x] for y in range(16)))
               for z in range(16) for x in range(16)]
        observations=dict(time_s=window/10,ignition=ignition,edge_first=edge_first,per_face=per_face,
            signed_receiver_heat_j=transfer,receiver_temperature_k=receiver_state['temperature_k'],
            receiver_heat_shortfall_j=max(0.,self.fluid['inert_object']['capacity_j_k']*self.threshold-
                                             checkpoint['transfer_peak_j']),
            budgets=result['budgets'],seam_proxy_roundoff=seam_roundoff,return_wind_max_m_s=peak_wind,
            burn_u8=burn,smoke_xz_1e10kg=plume,wind_parent_digest=previous['gas']['digest'])
        return checkpoint,observations


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--variant',choices=('connected','disconnected','wind-off','transfer-off','time-half'),default='connected')
    parser.add_argument('--windows',type=int,default=30)
    parser.add_argument('--through',type=int)
    parser.add_argument('--fail-window',type=int)
    args=parser.parse_args()
    checked(1<=args.windows<=60,'scene window limit')
    workers=tuple(os.environ[k] for k in ('FIRE_FLUID_GROWTH_ROOT','FIRE_FLUID_FIRE_WORKER',
                                         'FIRE_FLUID_OPEN_WORKER','FIRE_FLUID_CLOCK_WORKER'))
    sys.path.insert(0,str(Path(workers[0])/'scripts'))
    output=args.output.resolve()
    os.environ['PHYSICS_SIM_EXPERIMENT_ROOT']=str(output/'attempts')
    scene=Scene(workers,output,args.variant,args.windows)
    if not output.exists():scene.initialize()
    end=args.windows if args.through is None else args.through
    checked(1<=end<=args.windows,'stop window')
    while True:
        record,raw=scene.store.read()
        raw=zlib.decompress(raw)
        checked(sha(raw)==record['checkpoint_digest'],'joint accepted state digest')
        state=json.loads(raw)
        if state['window']>=end:break
        checkpoint,observations=scene.step(record,state)
        if checkpoint['window']==args.fail_window:
            def fail(phase):
                if phase=='before_commit':raise RuntimeError('injected prepublication failure')
            try:
                scene.publish(checkpoint,record,observations,fail)
            except RuntimeError as error:
                checked(str(error)=='injected prepublication failure','unexpected publication failure')
                checked(scene.store.read()[0]==record,'failed publication changed accepted head')
                print(f'rollback verified at window {checkpoint["window"]}',flush=True)
            else:
                raise ValueError('publication refusal did not fire')
            candidate,repeat=scene.step(record,state)
            checked(canonical(candidate)==canonical(checkpoint) and repeat==observations,'retry differs')
        scene.publish(checkpoint,record,observations)
        print(json.dumps(dict(window=checkpoint['window'],ignition=checkpoint['ignition'],
            heat_j=observations['signed_receiver_heat_j'])),flush=True)
    print(json.dumps(scene.store.audit()),flush=True)


if __name__=='__main__':
    main()
