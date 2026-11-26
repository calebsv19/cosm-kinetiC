#!/usr/bin/env python3
"""Run matched local box-to-floor gas and direct-contact controls."""
import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import zlib

from coupling.box_fire_exchange import BoxExchange
from coupling.checkpoint_store import CheckpointStore, canonical, sha
from fire_fluid_box_receiver import Scene, checked, decoded, encoded
from open_atmosphere import SCHEMA, run

CASES = {
    'gap-footprint': (2, 6, True, False),
    'gap-footprint-off': (2, 6, False, False),
    'gap-exposed': (2, 12, True, False),
    'gap-exposed-off': (2, 12, False, False),
    'touch-both': (0, 12, True, True),
    'touch-gas': (0, 12, True, False),
    'touch-contact': (0, 12, False, True),
    'touch-off': (0, 12, False, False),
}
DX = .0625
REFERENCE_K = 300.
THERMAL = dict(box_j_m2_k=1., kelvin_per_proxy=.25, buried_j_k=.03,
               exposed_j_k=.03, contact_w_k=.12, floor_w_k=.06)
NEAR = frozenset(j*5+i for j in range(5) for i in range(2))
FAR = frozenset(j*5+i for j in range(5) for i in range(3,5))
ALL = frozenset(range(25))
BURN_ONSET = .01


def exchange_fraction(conductance, dt, first_capacity, second_capacity):
    inverse = 1/first_capacity + 1/second_capacity
    return -math.expm1(-conductance * dt * inverse) / inverse


def direct_contact(raw, areas, buried, exposed, dt):
    """Debit actual stored underside energy and conduct along the floor."""
    from fire_source.box_surface import with_heat
    from fire_source.contract import state_decode

    heat = state_decode(raw)['fields']['heat']
    conversion = THERMAL['kelvin_per_proxy']
    area = math.fsum(areas)
    areal_capacity = THERMAL['box_j_m2_k']
    buried_capacity = THERMAL['buried_j_k']
    exposed_capacity = THERMAL['exposed_j_k']
    box_capacity = area * areal_capacity
    scale = exchange_fraction(THERMAL['contact_w_k'],dt,box_capacity,buried_capacity)
    staged = with_heat(raw,[h-scale*(h-buried/conversion)/box_capacity for h in heat])
    stored = state_decode(staged)['fields']['heat']
    contact_j = areal_capacity*conversion*math.fsum(
        a*(h-s) for a,h,s in zip(areas,heat,stored,strict=True))
    buried += contact_j/buried_capacity
    scale = exchange_fraction(THERMAL['floor_w_k'],dt,buried_capacity,exposed_capacity)
    lateral_j = scale*(buried-exposed)
    return staged, buried-lateral_j/buried_capacity, exposed+lateral_j/exposed_capacity, contact_j, lateral_j


def floor_step(worker, raw, routes, threshold, latched):
    from fire_source import producer
    from fire_source.box_surface import with_heat
    from fire_source.contract import state_decode

    before = state_decode(raw)
    heat = before['fields']['heat'][:]
    latched = dict(latched)
    for name, rise, nodes in routes:
        if rise <= threshold:
            continue
        # Keep a warm boundary coupled until native combustion takes over.
        # A one-tick pulse can diffuse below threshold while the solid stays warm.
        latched.setdefault(name,before['tick']+1)
        boundary_heat = before['rules']['ignition_threshold']*rise/threshold
        for node in nodes:
            if before['fields']['burn'][node] <= BURN_ONSET:
                heat[node] = max(heat[node],boundary_heat)
    if heat != before['fields']['heat']:
        raw = with_heat(raw,heat)
    after, consumed = producer.native(worker,'step-si',raw,1)
    accepted = state_decode(after)
    checked(accepted['tick']==before['tick']+1,'floor native clock')
    checked(all(a-b==c for a,b,c in zip(before['fields']['fuel'],accepted['fields']['fuel'],
                                       consumed[0],strict=True)),'floor native fuel balance')
    return after, accepted['fields']['burn'], consumed[0], latched


def deposit_floor(consumed, floor_x, energy, smoke, fuel_kg_m2, heat_j_kg, smoke_kg_kg):
    for node, loss in enumerate(consumed):
        i,j = node%5,node//5
        mass = loss*fuel_kg_m2*DX**2/4
        for x in range(max(0,i-1),min(4,i+1)):
            for y in range(max(0,j-1),min(4,j+1)):
                cell = (6+y)*16+floor_x+x
                energy[cell] += mass*heat_j_kg
                smoke[cell] += mass*smoke_kg_kg


class Comparison(Scene):
    def __init__(self, workers, output, case, windows, half):
        from fire_source.box_surface import BoxSurface
        from fire_source.contract import HEADER

        super().__init__(workers,output,'time-half' if half else 'connected',windows)
        lower_z,gas_x,gas_on,self.contact_on = CASES[case]
        self.grounded = lower_z == 0
        self.floor_x = 6 if gas_x == 6 else 10
        self.case = case
        self.fluid['solid_box'].update(
            schema='physics_sim_grounded_box/v1' if self.grounded else 'physics_sim_stationary_box/v1',
            lower_m=[6*DX,6*DX,lower_z*DX],upper_m=[10*DX,10*DX,(lower_z+4)*DX])
        self.fluid['inert_object'].update(
            floor_bounds_ij=[gas_x,6,gas_x+(2 if gas_x==12 else 4),10],
            h_w_m2_k=15. if gas_on else 0.,support_depth_m=2*DX)

        class ComparisonSurface(BoxSurface):
            def initial(inner):
                states = super().initial()
                if lower_z == 0:
                    raw = states['z-']
                    states['z-'] = raw[:HEADER.size]+bytes(25*4)+raw[HEADER.size+25*4:]
                return states

        self.surface = ComparisonSurface((6,6,lower_z),(10,10,lower_z+4),DX,.02,self.rates,
                                         workers[1],seam_rate=10.)
        exposed = copy.copy(self.surface)
        exposed.faces = {k:v for k,v in self.surface.faces.items() if not self.grounded or k!='z-'}
        self.exchange = BoxExchange(exposed,self.fluid)
        self.binding.update(case=case,thermal=THERMAL,floor_x=self.floor_x,
                            comparison_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
        self.identity = sha(canonical(self.binding))
        self.store = CheckpointStore(output/'journal',self.identity,end_step=windows,
            selected_steps=sorted({min(v,windows) for v in (1,10,20,30,40,windows)}),
            limit=48*1024**2,payload_limit=4*1024**2,genesis_limit=1024**2,index_limit=1024**2)

    def step(self, parent, previous):
        from fire_source.contract import areas

        window = previous['window']+1
        gas = previous['gas']
        faces = {k:decoded(v) for k,v in previous['faces'].items()}
        receiver = decoded(previous['receiver'])
        wind = self.exchange.wind(gas)
        if self.grounded:
            wind['z-'] = [[0.,0.]]*25
        thermal = previous.get('thermal',{})
        buried,exposed = thermal.get('buried_k',0.),thermal.get('exposed_k',0.)
        contact_j,lateral_j = thermal.get('contact_j',0.),thermal.get('lateral_j',0.)
        gas_object = gas['data']['inert_object']
        rise = gas_object['temperature_k']-REFERENCE_K+gas_object['temperature_correction_k']
        ignitions = dict(previous['ignition'])
        latched = previous['latched'] or {}
        fuel = previous['fuel'].get('floor',0.)
        floor_areas = areas(dict(width=5,height=5,cell_size_m=DX))
        energy, smoke = [0.]*self.exchange.count, [0.]*self.exchange.count
        source_j, source_kg = 0., 0.
        for tick in range(1,6):
            faces,consumed,_,roundoff = self.surface.advance(faces,wind)
            checked(abs(roundoff)<1e-7,'surface seam conservation')
            if self.grounded:
                checked(not any(consumed['z-']),'covered underside burned')
            if self.contact_on:
                faces['z-'],buried,exposed,debit,along = direct_contact(
                    faces['z-'],self.surface.areas['z-'],buried,exposed,self.surface.dt)
                contact_j += debit
                lateral_j += along
            routes = [('gas',rise,ALL if self.floor_x==6 else FAR),
                      ('contact',exposed,NEAR)]
            receiver,burn,floor_consumed,latched = floor_step(
                self.workers[1],receiver,routes,self.threshold,latched)
            time = ((window-1)*5+tick)*self.surface.dt
            for node,value in enumerate(burn):
                if value > BURN_ONSET and str(node) not in ignitions:
                    ignitions[str(node)] = time
            q,m,ledger = self.exchange.deposit(
                self.surface,consumed,self.fuel_kg_m2,self.heat_j_kg,self.smoke_kg_kg)
            deposit_floor(floor_consumed,self.floor_x,q,m,self.fuel_kg_m2,self.heat_j_kg,self.smoke_kg_kg)
            burnt = self.fuel_kg_m2*math.fsum(a*b for a,b in zip(floor_areas,floor_consumed,strict=True))
            fuel += burnt
            mass = math.fsum(r['fuel_kg'] for r in ledger.values())+burnt
            source_j += mass*self.heat_j_kg
            source_kg += mass*self.smoke_kg_kg
            energy = [a+b for a,b in zip(energy,q,strict=True)]
            smoke = [a+b for a,b in zip(smoke,m,strict=True)]
        checked(math.isclose(source_j,math.fsum(energy),rel_tol=1e-12,abs_tol=1e-15)
            and math.isclose(source_kg,math.fsum(smoke),rel_tol=1e-12,abs_tol=1e-15),'gas source balance')
        checked(math.isclose(contact_j,buried*THERMAL['buried_j_k']+exposed*THERMAL['exposed_j_k'],
                             rel_tol=1e-12,abs_tol=1e-15),'contact energy balance')
        checked(math.isclose(lateral_j,exposed*THERMAL['exposed_j_k'],
                             rel_tol=1e-12,abs_tol=1e-15),'floor conduction balance')
        steps = [dict(energy_j=[v/self.gas_steps for v in energy],
                      smoke_kg=[v/self.gas_steps for v in smoke])]*self.gas_steps
        result = run(dict(self.fluid,schema=SCHEMA,state=gas,steps=steps),self.workers[2])
        gas = result['state']
        checked(gas['data']['steps']==window*self.gas_steps,'gas checkpoint clock')
        receipt = gas['data']['inert_object']
        thermal = dict(buried_k=buried,exposed_k=exposed,contact_j=contact_j,lateral_j=lateral_j)
        checkpoint = dict(window=window,gas=gas,faces={k:encoded(v) for k,v in faces.items()},
                          receiver=encoded(receiver),latched=latched,ignition=ignitions,
                          fuel={'floor':fuel},thermal=thermal)
        observations = dict(time_s=window/10,ignition=ignitions,latched=latched,thermal=thermal,
                            floor_fuel_kg=fuel,burn_u8=[round(v*255) for v in burn],
                            gas_heat_j=receipt['gas_to_object_j'],
                            source_heat_j=source_j,source_smoke_kg=source_kg,
                            budgets=result['budgets'])
        return checkpoint,observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case',choices=CASES)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--windows',type=int,default=45)
    parser.add_argument('--through',type=int)
    parser.add_argument('--half-gas-step',action='store_true')
    args = parser.parse_args()
    end = args.windows if args.through is None else args.through
    checked(1<=end<=args.windows<=60,'bounded comparison length')
    workers = tuple(os.environ[k] for k in ('FIRE_FLUID_GROWTH_ROOT','FIRE_FLUID_FIRE_WORKER',
                                            'FIRE_FLUID_OPEN_WORKER','FIRE_FLUID_CLOCK_WORKER'))
    sys.path.insert(0,str(Path(workers[0])/'scripts'))
    output = args.output.resolve()
    os.environ['PHYSICS_SIM_EXPERIMENT_ROOT'] = str(output/'attempts')
    scene = Comparison(workers,output,args.case,args.windows,args.half_gas_step)
    if not output.exists():
        scene.initialize()
    while True:
        record, compressed = scene.store.read()
        raw = zlib.decompress(compressed)
        checked(sha(raw)==record['checkpoint_digest'],'accepted state digest')
        previous = json.loads(raw)
        if previous['window']>=end:
            break
        state,observations = scene.step(record,previous)
        scene.publish(state,record,observations)
        print(json.dumps(observations),flush=True)
    print(json.dumps(scene.store.audit()),flush=True)


if __name__=='__main__':
    main()
