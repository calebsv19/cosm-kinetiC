"""Bounded solid receiver for an immutable first-impact heat receipt."""
import math
import re

from coupling.checkpoint_store import canonical, sha
from fire_fluid_box_receiver import decoded, encoded
from fire_fluid_floor_contact import BURN_ONSET, DX, deposit_floor, floor_step
from surface_sources.growth_fire_v1 import require

STEP_US = 20_000
START_US = 1_200_000
X0,Y0 = 10*DX,6*DX
FLOOR = 'floor-east-of-box'
SCHEMA = 'local_ember_floor_impact/v1'
CAPACITY_J_K = .03
THRESHOLD_K = .02
DECAY_S = .3
FUEL_KG_M2 = .001
HEAT_J_KG = 40000.
SMOKE_KG_KG = .05
FIELDS = frozenset(('schema','id','launch_id','field_sha256','target','time_us',
                    'position_m','available_j','delivered_j'))


def footprint(position):
    require(type(position) is list and len(position)==3 and
            all(type(v) in (int,float) and math.isfinite(v) for v in position),'impact SI position')
    x,y,z = position
    require(X0<x<X0+4*DX and Y0<y<Y0+4*DX and z==0.,'impact outside exposed floor patch')
    i,j = (x-X0)/DX,(y-Y0)/DX
    ix,iy = math.floor(i),math.floor(j)
    fx,fy = i-ix,j-iy
    return [(5*(iy+b)+ix+a,(fx if a else 1-fx)*(fy if b else 1-fy))
            for b in (0,1) for a in (0,1)]


def seed(worker):
    from fire_source.combustible_receiver import initial
    from fire_source.contract import RULES
    rates = dict.fromkeys(RULES,0.)
    rates.update(burn_rate=.35,heat_per_burn=4.,heat_diffusion=.025,heat_cooling=.1,
                 ignition_threshold=.10,ignition_gain=8.,burn_cooling=.5,
                 ash_per_fuel=.7,smoke_per_fuel=.15)
    return dict(step=0,raw=encoded(initial(worker,DX,.02,rates,5,5)),joules=[0.]*25,
                receipts={},latched={},first={},heat_j=0.,smoke_kg=0.,fuel_kg=0.,
                received_j=0.,loss_j=0.,emission_steps=[])


def advance(worker, state, field_sha, impacts):
    from fire_source.contract import areas
    require(type(impacts) is list and len(impacts)<=8,'impact batch bound')
    step = state['step']+1
    begin = START_US+(step-1)*STEP_US
    end = begin+STEP_US
    joules = state['joules'][:]
    receipts = dict(state['receipts'])
    received = state['received_j']
    for receipt in impacts:
        require(type(receipt) is dict and receipt.keys()==FIELDS and receipt['schema']==SCHEMA
                and receipt['field_sha256']==field_sha and receipt['target']==FLOOR,'impact receipt binding')
        for key in ('id','launch_id'):
            require(type(receipt[key]) is str and re.fullmatch(r'[a-z0-9-]{1,48}',receipt[key]),'impact identity')
        identity = receipt['id']
        fingerprint = sha(canonical(receipt))
        if identity in receipts:
            require(receipts[identity]['sha256']==fingerprint,'conflicting impact retry')
            continue
        require(len(receipts)<16 and not any(v['launch_id']==receipt['launch_id']
                    for v in receipts.values()),'first impact per launch')
        tick = receipt['time_us']
        require(type(tick) is int and START_US<=tick<=begin and begin-tick<STEP_US,'impact delivery clock')
        available,delivered = receipt['available_j'],receipt['delivered_j']
        require(all(type(v) in (int,float) and math.isfinite(v) for v in (available,delivered))
                and 0<=delivered<=available<=.01,'impact energy bound')
        addresses = footprint(receipt['position_m'])
        for index,weight in addresses:
            joules[index] += delivered*weight
        received += delivered
        receipts[identity] = dict(sha256=fingerprint,launch_id=receipt['launch_id'],
                                 applied_us=begin,delivered_j=delivered)
    area = areas(dict(width=5,height=5,cell_size_m=DX))
    routes = [(str(i),q/(a*CAPACITY_J_K/math.fsum(area)),(i,))
              for i,(q,a) in enumerate(zip(joules,area,strict=True)) if q]
    raw,burn,consumed,latched = floor_step(
        worker,decoded(state['raw']),routes,THRESHOLD_K,state['latched'])
    first = dict(state['first'])
    for i,value in enumerate(burn):
        if value>BURN_ONSET:
            first.setdefault(str(i),end)
    retained = [e*math.exp(-.02/DECAY_S) for e in joules]
    loss = state['loss_j']+math.fsum(joules)-math.fsum(retained)
    require(math.isclose(received,loss+math.fsum(retained),rel_tol=1e-12,abs_tol=1e-15),
            'external impact energy conservation')
    deposited_heat,deposited_smoke = [0.]*4096,[0.]*4096
    deposit_floor(consumed,10,deposited_heat,deposited_smoke,FUEL_KG_M2,HEAT_J_KG,SMOKE_KG_KG)
    fuel = math.fsum(a*c*FUEL_KG_M2 for a,c in zip(area,consumed,strict=True))
    require(math.isclose(math.fsum(deposited_heat),fuel*HEAT_J_KG,rel_tol=1e-13)
            and math.isclose(math.fsum(deposited_smoke),fuel*SMOKE_KG_KG,rel_tol=1e-13),
            'receiver combustion source balance')
    # Preserve only nonzero source cells so the evidence is directly replayable.
    emitted = state['emission_steps'][:]
    if fuel:
        cells = [[i,h,s] for i,(h,s) in enumerate(zip(deposited_heat,deposited_smoke,strict=True)) if h or s]
        emitted.append(dict(begin_us=begin,end_us=end,cells=cells))
    return dict(step=step,raw=encoded(raw),joules=retained,receipts=receipts,latched=latched,
                first=first,heat_j=state['heat_j']+fuel*HEAT_J_KG,
                smoke_kg=state['smoke_kg']+fuel*SMOKE_KG_KG,fuel_kg=state['fuel_kg']+fuel,
                received_j=received,loss_j=loss,emission_steps=emitted)
