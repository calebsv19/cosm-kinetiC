#!/usr/bin/env python3
"""Saved-project admission, read-only observation, guarded restore and exact replay."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
from scene_runtime import project
from scene_runtime.common import sha, read, write, require
from coupling.journal import Journal
from numeric_digest_stream import sealed


def run(a):
    output=a.output.resolve();require(not output.exists(),'fresh proof output');output.mkdir(parents=True)
    checks=[]
    def check(name, ok):
        require(ok,name);checks.append(name)
    def refuse(name, action):
        try:action()
        except (ValueError,OSError,sqlite3.DatabaseError):checks.append(name);return
        raise AssertionError('accepted invalid operation: '+name)
    origin=project.inspect(a.project);p=output/'relocated';project.save(a.project,p)
    check('relocated independent project observation',project.inspect(p)==origin)
    check('SR2 time unavailable at SR3 midpoint',not origin['recorded_particle']['available'] and
          not origin['recorded_particle']['consumes_this_sr3_run'])
    before=sha(p/'joint/joint.sqlite3')
    for rev in [6,0,3,6,1,5,2,6]:
        r=project.inspect(p,rev)
        check('exact accepted seek '+str(len(checks)),r['observation']['time_ticks']==20*rev and r['selected_revision']==rev)
    for region in origin['region_ids']:
        check('named region '+region,project.inspect(p,6,region)['selected_region']==region)
    check('repeated and reverse reads preserve journal bytes',sha(p/'joint/joint.sqlite3')==before)
    refuse('fractional time refuses',lambda:project.inspect(p,time_ticks=119))
    refuse('missing accepted time refuses',lambda:project.inspect(p,7))
    refuse('unknown region refuses',lambda:project.inspect(p,6,'invented/face'))
    refuse('occupied save refuses without overwrite',lambda:project.save(p,p))
    # Fresh child, no command search path and any attempted backend spawn fatal.
    script="""import sys,subprocess,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
from scene_runtime.project import inspect
with patch('subprocess.Popen',side_effect=AssertionError('observer launched backend')):
 print(json.dumps(inspect(Path(sys.argv[2]))))
"""
    child=subprocess.run([sys.executable,'-B','-c',script,str(SCRIPTS),str(p)],env=dict(os.environ,PATH=''),capture_output=True,timeout=30)
    check('fresh process without executable lookup/backend invocation',child.returncode==0 and json.loads(child.stdout)==origin)
    # File-unavailable fault on the *exact* native engine paths. Observation
    # must not touch them; advancement must refuse before an accepted write.
    script="""import sys,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
from scene_runtime.project import inspect,resume
p=Path(sys.argv[2]);d=json.loads((p/'exchange.json').read_text())
engines={Path(d['configuration'][k]) for k in ('fire_worker','fluid_worker','clock_worker')}
original=Path.read_bytes
def guarded(path):
 if path in engines:raise FileNotFoundError('selected engine unavailable')
 return original(path)
with patch.object(Path,'read_bytes',guarded):
 report=inspect(p)
 try:resume(p,6,'missing-engine')
 except FileNotFoundError:print(json.dumps(report))
 else:raise AssertionError('missing engine admitted')
"""
    child=subprocess.run([sys.executable,'-B','-c',script,str(SCRIPTS),str(p)],capture_output=True,timeout=30)
    check('missing engines inspect successfully and refuse resume',child.returncode==0 and json.loads(child.stdout)==origin)
    check('missing engine refuses before accepted state changes',sha(p/'joint/joint.sqlite3')==before)
    d=read(p/'exchange.json');j=Journal(d['configuration']['journal_codec'])
    path=p/'scene/representations.json';original=path.read_bytes();path.write_bytes(original+b' ')
    refuse('changed saved dependency refuses',lambda:project.inspect(p));path.write_bytes(original)
    dbpath=p/'joint/joint.sqlite3';dbbytes=dbpath.read_bytes()
    with closing(sqlite3.connect(dbpath)) as db:
        db.execute('DELETE FROM checkpoints WHERE revision=6');db.commit()
    refuse('missing complete checkpoint refuses',lambda:project.inspect(p));dbpath.write_bytes(dbbytes)
    with closing(sqlite3.connect(dbpath)) as db:
        payload=db.execute('SELECT payload FROM checkpoints WHERE revision=6').fetchone()[0]
        cp=j.decode(payload);cp['fluid']['state']['data']['inert_object']['gas_to_object_j']+=1
        cp['fluid']['state']=sealed(cp['fluid']['state']);cp['fluid']=sealed(cp['fluid']);cp=sealed(cp)
        db.execute('UPDATE checkpoints SET payload=? WHERE revision=6',(j.encode(cp),));db.commit()
    refuse('resealed impossible physical inventory refuses',lambda:project.inspect(p));dbpath.write_bytes(dbbytes)
    # Explicit continuation: same transaction host, every accepted digest exact.
    refuse('stale predecessor refuses',lambda:project.resume(p,5,'stale-sr4'))
    check('stale predecessor preserves checkpoint',sha(dbpath)==before)
    receipts=[]
    for predecessor in range(6,12):
        receipt=project.resume(p,predecessor,'sr4-'+str(predecessor))['receipt'];receipts.append(receipt)
        check('resume window '+str(predecessor),receipt['revision']==predecessor+1)
    completed=sha(dbpath)
    duplicate=project.resume(p,6,'sr4-6')['receipt']
    check('lost-response retry returns original receipt',duplicate==receipts[0])
    check('retry does not double debit or move accepted head',sha(dbpath)==completed)
    refuse('conflicting request identity refuses',lambda:project.resume(p,7,'sr4-6'))
    refuse('completed finite schedule refuses advancement',lambda:project.resume(p,12,'beyond-end'))
    root,m,d=project.load(p);rows=project.history(root,m,d)
    with closing(project.database(a.reference/'joint.sqlite3')) as db:
        reference=[j.decode(payload) for (payload,) in db.execute('SELECT payload FROM checkpoints ORDER BY revision')]
    check('all 13 accepted checkpoints match uninterrupted run',[r['digest'] for r in rows]==[r['digest'] for r in reference])
    final=project.inspect(p);check('reference signed energy inventory',final['observation']['gas_to_object_consumed_j']==reference[-1]['fluid']['state']['data']['inert_object']['gas_to_object_j'])
    check('exact SR2 final sample remains a separate branch',final['recorded_particle']['available'] and
          final['recorded_particle']['selected_local_tick']==60 and len(final['recorded_particle']['particles'])==3)
    frozen=output/'complete-saved';project.save(p,frozen)
    check('save and fresh reopen preserve final project',project.inspect(frozen)==final)
    write(output/'result.json',dict(status='passed',checks=len(checks),passed=checks,
        accepted_digests=[r['digest'] for r in rows],observation=final['observation'],
        source_project=str(a.project),complete_project=str(frozen),missing_engine_test='injected exact-path read failure; original workers untouched'))
    print(json.dumps(dict(status='passed',checks=len(checks),output=str(output))))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project',type=Path,required=True)
    p.add_argument('--reference',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    run(p.parse_args())
