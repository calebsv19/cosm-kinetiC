"""Projection of accepted extensive gas/object values; never advances a solver."""
import math
from .common import require

def observe(cp,d):
    from .heat_binding import support_cells
    f=cp['fluid'];data=f['state']['data'];obj=data['inert_object'];law=d['law'];budget=f['budgets']['energy_j']
    require(all(f['fields']['solid_mask'][q]==0 for q in support_cells(d)),'SR3 thermal support overlaps solid')
    rise=(obj['temperature_k']-law['initial_temperature_k'])+obj['temperature_correction_k']
    stored=law['capacity_j_k']*rise;consumed=obj['gas_to_object_j']
    gas=math.fsum(data['energy_j']);total=gas+stored
    expected=data['initial_energy_j']+data['input_energy_j']+budget['inflow']-budget['outflow']
    require(abs(stored-consumed)<=1e-9,'accepted object storage/consumed Q mismatch')
    require(abs(total-expected)<=1e-9,'accepted gas/object extensive closure')
    require(obj['steps']==data['steps'] and obj['time_s']==data['time_s'],'accepted object/gas clock')
    delivered=cp['evidence'].get('transferred',dict(energy_transferred_j=0,smoke_transferred_kg=0))
    source_frame=cp['source']['frame'];incoming=source_frame['totals']['energy_transferred_j'] if source_frame else 0.
    return dict(schema='physics_scene_inert_observation/v1',revision=cp['revision'],checkpoint_digest=cp['digest'],binding_digest=cp['binding_digest'],scene_digest=d['scene_digest'],object_id=d['object_id'],region_id=d['region']['region_id'],
        time_s=data['time_s'],time_ticks=cp['evidence']['window_ticks'][1],ticks_per_second=cp['evidence']['rate'],gas_steps=data['steps'],
        temperature_k=obj['temperature_k'],temperature_correction_k=obj['temperature_correction_k'],object_rise_k=rise,
        object_stored_j=stored,gas_to_object_consumed_j=consumed,gas_stored_j=gas,source_input_j=data['input_energy_j'],
        reservoir_inflow_j=budget['inflow'],reservoir_outflow_j=budget['outflow'],gas_object_closure_j=total-expected,
        source_frame_incoming_j=incoming,source_frame_delivered_j=delivered['energy_transferred_j'],roles=d['roles'])
