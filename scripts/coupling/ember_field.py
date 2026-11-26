"""Read-only audit and query for the retained grounded-box ember field clip."""
from bisect import bisect_left
import gzip
import json
import math
from pathlib import Path

from coupling.checkpoint_store import CheckpointStore, sha
from coupling.open_boundaries import face, layout
from coupling.solid_box import topology
from coupling.velocity import sample_mac
from surface_sources.growth_fire_v1 import require

RATE = 1_000_000
CLIP_LIMIT = 8 * 1024**2


def integer_tick(seconds):
    tick = round(seconds*RATE)
    require(tick/RATE==seconds,'time must fit integer microseconds')
    return tick


def read_clip(source):
    source = Path(source).resolve()
    expected = json.loads((source/'acceptance.json').read_bytes())['ember_input']
    path = source/'ember-input.json.gz'
    require(path.stat().st_size<=2*1024**2,'ember compressed bound')
    compressed = path.read_bytes()
    require(sha(compressed)==expected['compressed_sha256'],'ember compressed hash')
    from io import BytesIO
    with gzip.GzipFile(fileobj=BytesIO(compressed)) as stream:
        raw = stream.read(CLIP_LIMIT+1)
    require(len(raw)<=CLIP_LIMIT and sha(raw)==expected['sha256'],'ember input hash/bound')
    packet = json.loads(raw)
    case = source/'sustained/touch-off'
    policy = json.loads((case/'journal/owner.json').read_bytes())
    journal = CheckpointStore(case/'journal',**{k:v for k,v in policy.items() if k!='schema'})
    binding = json.loads((case/'configuration.json').read_bytes())
    require(packet['schema']=='local_fire_fluid_ember_input/v1' and packet['scene']=='touch-off'
        and packet['binding']==journal.binding and packet['configuration']==binding['fluid']
        and packet['worker_sha256']==binding['worker_sha256'][1],'ember input provenance')
    require(journal.audit()['head']['observations']['ignition']=={},'ember control floor must stay dark')
    records = journal.records()
    config = packet['configuration']
    require(config['grid']==[16,16,16] and config['length_m']==[1,1,1]
        and config['boundary_policy']['horizontal']=='ambient_open_xy'
        and config['boundary_policy']['vertical']=='solid_bottom_open_top'
        and config['solid_box']['schema']=='physics_sim_grounded_box/v1','ember field profile')
    mask = topology(config)
    expected_velocity,_ = layout(config)
    samples = packet['samples']
    require([sample['window'] for sample in samples]==list(range(12,25)),'ember field windows')
    for sample in samples:
        number = sample['window']
        row = records[number]
        require(sample['time_s']==number/10 and sample['joint_record_sha256']==row['record_sha256']
            and sample['joint_checkpoint_sha256']==row['checkpoint_digest'],'ember sample provenance')
        velocity, temperature = sample['velocity_m_s'],sample['temperature_k']
        require(len(velocity)==expected_velocity and len(temperature)==len(mask)
            and all(math.isfinite(v) for v in velocity)
            and all(math.isfinite(t) and t>0 for t in temperature),'ember field shape and values')
        require(not any(velocity[8192:8448]),'ember floor normal velocity')
        # Independent native-face divergence, including all three explicit high faces.
        for q,solid in enumerate(mask):
            if solid:
                continue
            i,j,k = q%16,(q//16)%16,q//256
            delta = [velocity[face(config['grid'],a,i+(a==0),j+(a==1),k+(a==2),True)]
                     -velocity[a*4096+q] for a in range(3)]
            require(abs(16*math.fsum(delta))<1e-8,'ember field divergence')
    return Clip(packet,expected['sha256'])


class Clip:
    def __init__(self, packet, digest):
        self.packet = packet
        self.digest = digest
        self.config = packet['configuration']
        self.samples = packet['samples']
        self.ticks = [integer_tick(sample['time_s']) for sample in self.samples]

    def clear(self, point, radius=0.):
        require(len(point)==3 and math.isfinite(radius) and radius>=0 and
                all(math.isfinite(p) and radius<=p<=n-radius
                    for p,n in zip(point,self.config['length_m'],strict=True)),'ember domain clearance')
        box = self.config['solid_box']
        distance = math.sqrt(math.fsum(max(a-p,0.,p-b)**2 for p,a,b in zip(
            point,box['lower_m'],box['upper_m'],strict=True)))
        require(distance>radius,'ember grounded box clearance')

    def at(self, tick, point):
        require(type(tick) is int and self.ticks[0]<=tick<=self.ticks[-1],'ember query time coverage')
        self.clear(point)
        high = bisect_left(self.ticks,tick)
        low = high if self.ticks[high]==tick else high-1
        first = self.samples[low]
        second = self.samples[high]
        weight = 0. if low==high else (tick-self.ticks[low])/(self.ticks[high]-self.ticks[low])
        grid,length = self.config['grid'],self.config['length_m']
        def velocity(sample):
            return sample_mac(sample['velocity_m_s'],grid,length,point,
                              solid_floor=True,lateral_open=True,_validated=True)
        a,b = velocity(first),velocity(second)
        # Temperature probe deliberately reports containing-cell value. A native
        # trajectory adapter must declare and qualify its own interpolation.
        i,j,k = [min(n-1,int(x*n/l)) for x,n,l in zip(point,grid,length,strict=True)]
        q = (k*grid[1]+j)*grid[0]+i
        t0,t1 = first['temperature_k'][q],second['temperature_k'][q]
        return dict(bracket=[self.ticks[low],self.ticks[high]],weight=weight,
                    velocity_m_s=[x+(y-x)*weight for x,y in zip(a,b,strict=True)],
                    temperature_k=t0+(t1-t0)*weight)
