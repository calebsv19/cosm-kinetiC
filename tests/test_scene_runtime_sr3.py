#!/usr/bin/env python3
"""Bounded scene-bound conservative exchange, native controls and process recovery."""
import argparse
import copy
from contextlib import closing
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import select
import shutil
import signal
import sqlite3
import subprocess
import sys
import zlib
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT.parents[1]/'bin')]
from scene_runtime.common import read,write,sha,require
from scene_runtime.heat_binding import create,VARIANTS
from scene_runtime.heat_host import SceneHeat
from scene_runtime.heat_observation import observe
from coupling.live_gust import retire_attempts
from numeric_digest_stream import digest
LIMITS=read(ROOT/'tests/fixtures/scene_runtime_sr3/limits.json')

def rows(host):
    with sqlite3.connect(host.path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        return [host.journal.decode(row[0]) for row in db.execute('select payload from checkpoints order by revision')]

def native_controls(workers,root,check):
    from coupling.inert_cases import recipe
    from coupling.solid_box import topology
    from open_atmosphere import run,SCHEMA
    c=copy.deepcopy(recipe(workers,live=True)['fluid']);c['buoyancy']['enabled']=False
    c['wind_forcing']['knots'][0]['speed_m_s']=0;c['properties']['conductivity_w_m_k']=0
    n=4096;mask=topology(c);cg=1.2*1005/4096;zero=[0.]*n
    request=dict(c,schema=SCHEMA,state=None,steps=[dict(energy_j=zero,smoke_kg=zero)])
    request['initial_energy_j']=[0. if mask[q] else cg for q in range(n)]
    os.environ['PHYSICS_SIM_EXPERIMENT_ROOT']=str(root/'attempts')
    warm=run(request,workers[2]);q=warm['state']['data']['inert_object']['gas_to_object_j']
    gas_capacity=32*cg;capacity=10.;conductance=2*.0625;dt=.005
    exact=(1/(1/gas_capacity+1/capacity))*(-math.expm1(-conductance*dt*(1/gas_capacity+1/capacity)))
    check(abs(q-exact)<=LIMITS['native_independent_exchange_absolute_error_j'],'independent simultaneous heat ODE reference')
    check(q>0,'positive native low-face transfer')
    cool=copy.deepcopy(request);cool['initial_energy_j']=zero;cool['inert_object']['initial_temperature_k']=305.
    cooled=run(cool,workers[2]);qc=cooled['state']['data']['inert_object']['gas_to_object_j']
    check(abs(qc+5*exact)<=LIMITS['native_independent_exchange_absolute_error_j'] and qc<0,'negative native cooling and independent ODE')
    off=copy.deepcopy(request);off['inert_object']['h_w_m2_k']=0
    a=run(off,workers[2]);plain=copy.deepcopy(off);plain.pop('inert_object');b=run(plain,workers[2]);data=copy.deepcopy(a['state']['data']);obj=data.pop('inert_object')
    check(data==b['state']['data'] and obj['gas_to_object_j']==0,'low-box h0 exact omission parity')
    write(root/'controls.json',dict(native_warming_q_j=q,independent_q_j=exact,warming_error_j=q-exact,native_cooling_q_j=qc,cooling_error_j=qc+5*exact,omission_bitwise=True))
    retire_attempts(root/'attempts',root/'attempt-receipts')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--workers',type=Path,required=True);p.add_argument('--lane',choices=('strict','sanitized'),required=True);p.add_argument('--sr1',type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False);checks=[];workers=read(a.workers)[a.lane]
    def check(ok,name):
        if not ok:raise AssertionError(name)
        checks.append(name)
    def compact(root):retire_attempts(root/'attempts',root/'attempt-receipts')
    def setup(variant):
        root=a.output/variant;root.mkdir();descriptor=root/'descriptor.json'
        create(descriptor,a.sr1/'experiment',a.sr1/'tools/scene_bundle_tool',workers,variant)
        return root,descriptor
    output={};histories={};paths={}
    # Every gate is frozen before any selected numerical run.
    write(a.output/'limits.json',LIMITS)
    control=a.output/'native-controls';control.mkdir();native_controls(workers,control,check)
    for variant in VARIANTS:
        root,descriptor=setup(variant);paths[variant]=descriptor
        os.environ['PHYSICS_SIM_EXPERIMENT_ROOT']=str(root/'attempts');host=SceneHeat(descriptor,root/'joint');host.initialize();records=[host.observation()];compact(root)
        for rev in range(host.config['windows']):
            receipt=host.step(rev,'sr3-window-'+str(rev));cp=host.inspect();records.append(observe(cp,host.descriptor))
            check(receipt['checkpoint_digest']==cp['digest'],variant+' accepted receipt')
            compact(root)
        history=rows(host);histories[variant]=history;output[variant]=records
        check(len(history)==host.config['windows']+1,variant+' complete accepted chain')
        check(max(abs(row['gas_object_closure_j']) for row in records)<LIMITS['gas_object_absolute_closure_j'],variant+' signed whole inventory closure')
        check(abs(math.fsum(row['source_frame_delivered_j'] for row in records)-records[-1]['source_input_j'])<1e-10,variant+' delivered versus consumed source ledger')
        write(root/'observations.json',records)
        print(variant,records[-1]['object_rise_k'],records[-1]['gas_to_object_consumed_j'],flush=True)
    check(output['reference'][-1]['object_rise_k']>LIMITS['minimum_reference_object_rise_k'],'declared small native object signal')
    check(all(row['object_rise_k']==0 and row['gas_to_object_consumed_j']==0 for row in output['exchange_off']),'live exchange disabled control')
    check(output['cooling'][-1]['gas_to_object_consumed_j']<0,'live joint signed cooling')
    cutoff=output['delivery_cutoff'];check(all(row['source_frame_delivered_j']==0 and row['source_frame_incoming_j']>0 for row in cutoff[7:]),'source valve incoming versus delivered distinction')
    check(cutoff[-1]['source_input_j']==cutoff[6]['source_input_j'],'source cutoff stops gas source debit')
    check(all(x['fluid']['state']==y['fluid']['state'] and x['source']==y['source'] for x,y in zip(histories['reference'],histories['packet'])),'native packet partition exact physical parity')
    # Refinement comparisons use exact rational common times, not observation FPS.
    comparisons=[]
    for first,second,label in [('reference','gas_half','gas-step half'),('fire_half','exchange_half','exchange-period half')]:
        right={Fraction(v['time_ticks'],v['ticks_per_second']):v for v in output[second]}
        errors=[]
        for coarse in output[first]:
            time=Fraction(coarse['time_ticks'],coarse['ticks_per_second']);fine=right[time]
            if time<Fraction(str(LIMITS['refinement_compare_from_s'])):continue
            qe=abs(coarse['gas_to_object_consumed_j']-fine['gas_to_object_consumed_j'])/max(abs(fine['gas_to_object_consumed_j']),LIMITS['refinement_heat_floor_j'])
            ge=abs(coarse['gas_stored_j']-fine['gas_stored_j'])/max(abs(fine['gas_stored_j']),LIMITS['refinement_gas_floor_j'])
            errors.append(dict(time=str(time),heat_relative=qe,gas_relative=ge))
        check(max(e['heat_relative'] for e in errors)<=LIMITS['refinement_max_consumed_heat_relative_difference'],label+' frozen heat sensitivity gate')
        check(max(e['gas_relative'] for e in errors)<=LIMITS['refinement_max_gas_energy_relative_difference'],label+' frozen gas sensitivity gate')
        comparisons.append(dict(comparison=label,coarse=first,fine=second,common_times=errors))
    write(a.output/'refinement.json',comparisons)
    # Same descriptor means identical joint binding across independent stores.
    descriptor=paths['reference'];root=a.output/'recovery';root.mkdir();os.environ['PHYSICS_SIM_EXPERIMENT_ROOT']=str(root/'attempts')
    host=SceneHeat(descriptor,root/'joint');host.initialize()
    for rev in range(6):host.step(rev,'sr3-window-'+str(rev));compact(root)
    prefix=rows(host);before=[p['digest'] for p in prefix];check(before==[p['digest'] for p in histories['reference'][:7]],'independent joint prefix equality')
    old=host.inspect();captured=[]
    def reject(cp):
        captured.append(cp['digest']);(root/'refused-candidate.zlib').write_bytes(zlib.compress(json.dumps(cp,separators=(',',':')).encode()));raise RuntimeError('SR3 injected after native computation before publication')
    try:host.step(6,'sr3-window-6',before_publish=reject)
    except RuntimeError as error:check('SR3 injected' in str(error),'injected publication failure observed')
    else:raise AssertionError('publication failure ignored')
    check(host.inspect()==old and [p['digest'] for p in rows(host)]==before,'all participant clock/field/Q states rolled back')
    check(captured==[histories['reference'][7]['digest']],'staged candidate matches uninterrupted exchange')
    with sqlite3.connect(host.path) as db:check(db.execute('select count(*) from operations where id=?',('sr3-window-6',)).fetchone()[0]==0,'rejected operation absent')
    compact(root)
    # Child actually pauses after reopening the accepted checkpoint; kill only
    # this owned fresh process, then reopen all three native states elsewhere.
    code="import sys,signal;sys.path.insert(0,sys.argv[1]);from scene_runtime.heat_host import SceneHeat;h=SceneHeat(sys.argv[2],sys.argv[3]);print(h.inspect()['digest'],flush=True);signal.pause()"
    child=subprocess.Popen([sys.executable,'-B','-c',code,str(ROOT/'scripts'),str(descriptor.resolve()),str((root/'joint').resolve())],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        ready=select.select([child.stdout],[],[],60)[0];check(bool(ready),'new process reached accepted checkpoint')
        check(child.stdout.readline().decode().strip()==old['digest'],'new process exact accepted head');child.kill();check(child.wait(timeout=10)==-signal.SIGKILL,'owned process killed at accepted boundary')
    finally:
        if child.poll() is None:child.kill();child.wait()
        child.stdout.close();child.stderr.close()
    # Keep one complete mid-run journal for the next workflow checkpoint.
    selected=a.output/'selected-checkpoint';selected.mkdir()
    with sqlite3.connect(host.path.resolve().as_uri()+'?mode=ro',uri=True) as source,sqlite3.connect(selected/'joint.sqlite3') as destination:source.backup(destination)
    code="import sys,os;sys.path.insert(0,sys.argv[1]);from scene_runtime.heat_host import SceneHeat;h=SceneHeat(sys.argv[2],sys.argv[3]);h.step(6,'sr3-window-6');os._exit(77)"
    crash=subprocess.run([sys.executable,'-B','-c',code,str(ROOT/'scripts'),str(descriptor.resolve()),str((root/'joint').resolve())],capture_output=True,timeout=120)
    check(crash.returncode==77,'commit with lost response simulated in new process')
    host=SceneHeat(descriptor,root/'joint');cp=host.inspect();check(cp['digest']==histories['reference'][7]['digest'],'same-request readback after ambiguous commit')
    first=host.step(6,'sr3-window-6');same=host.step(6,'sr3-window-6');check(first==same and host.inspect()==cp,'duplicate exchange returns exact receipt without Q debit')
    for revision,op,message in [(7,'sr3-window-6','operation identity conflict'),(6,'different-stale','stale joint predecessor'),(8,'out-of-order','stale joint predecessor')]:
        old=host.inspect()
        try:host.step(revision,op)
        except ValueError as error:check(message in str(error),message)
        else:raise AssertionError(message+' admitted')
        check(host.inspect()==old,message+' preserves all accepted state')
    compact(root)
    for rev in range(7,12):host.step(rev,'sr3-window-'+str(rev));compact(root)
    check([p['digest'] for p in rows(host)]==[p['digest'] for p in histories['reference']],'all 13 full joint digests equal after process recovery')
    # Invalid participant/frame/region/law must fail before any worker or DB.
    from unittest.mock import patch
    original=read(descriptor)
    for kind in ('participant','region','frame','law','recipe','scene'):
        d=copy.deepcopy(original)
        if kind=='participant':d['roles']['particle']='live'
        if kind=='region':d['region']['normal']=[1,0,0]
        if kind=='frame':d['frame']='y_up'
        if kind=='law':d['law']['h_w_m2_k']=3
        if kind=='recipe':d['configuration']['fluid']['inert_object']['capacity_j_k']=11
        if kind=='scene':d['scene_digest']='0'*64
        path=a.output/('invalid-'+kind+'.json');write(path,d);store=a.output/('invalid-'+kind)
        with patch('subprocess.run',side_effect=AssertionError('worker invoked before admission')):
            try:SceneHeat(path,store)
            except ValueError:pass
            else:raise AssertionError('invalid '+kind+' admitted')
        check(not store.exists(),'invalid '+kind+' refused before worker/store')
    # Old generic journal remains bound to its original exact envelope.
    from coupling.framework import Framework
    legacy_root=a.output/'legacy-joint';generic=Framework(original['configuration'],legacy_root);generic.initialize();before=sha(generic.path)
    try:SceneHeat(descriptor,legacy_root).inspect()
    except ValueError as error:check('joint binding mismatch' in str(error),'old journal refuses scene-envelope migration')
    else:raise AssertionError('old journal silently migrated')
    check(sha(generic.path)==before,'old journal bytes unchanged');compact(root)
    write(a.output/'result.json',dict(status='passed',checks=len(checks),gates=checks,lane=a.lane,source_bound=True,region_id='sr_block/x_minus',reference=output['reference'][-1],refinement=comparisons,power_loss_claim=False,independent_thermal_participant=False))
    print('PASS SR3',a.lane,len(checks),'checks',flush=True)
if __name__=='__main__':main()
