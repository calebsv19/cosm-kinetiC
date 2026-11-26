#!/usr/bin/env python3
"""Kill an advancing fresh process after commit; ordinary CLI resume/retry proof."""
import argparse,json,os,select,signal,sqlite3,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT.parents[1]/'bin')]
from scene_runtime.common import write,read
from scene_runtime.heat_host import SceneHeat
from coupling.live_gust import retire_attempts

def clone(source,target):
 target.mkdir(parents=True,exist_ok=False)
 with sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True) as src,sqlite3.connect(target/'joint.sqlite3') as dest:src.backup(dest)
def digests(host):
 with sqlite3.connect(host.path) as db:return [host.journal.decode(v[0])['digest'] for v in db.execute('select payload from checkpoints order by revision')]
def main():
 p=argparse.ArgumentParser();p.add_argument('--qualified',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
 descriptor=(a.qualified/'reference/descriptor.json').resolve();reference=SceneHeat(descriptor,a.qualified/'reference/joint');expected=digests(reference)
 clone(a.qualified/'selected-checkpoint/joint.sqlite3',a.output/'killed-joint');os.environ['PHYSICS_SIM_EXPERIMENT_ROOT']=str((a.output/'attempts').resolve())
 code="import sys,signal;sys.path.insert(0,sys.argv[1]);from scene_runtime.heat_host import SceneHeat;h=SceneHeat(sys.argv[2],sys.argv[3]);h.step(6,'sr3-window-6');print(h.inspect()['digest'],flush=True);signal.pause()"
 child=subprocess.Popen([sys.executable,'-B','-c',code,str(ROOT/'scripts'),str(descriptor),str((a.output/'killed-joint').resolve())],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 try:
  assert select.select([child.stdout],[],[],120)[0],'fresh advancing child timeout'
  accepted=child.stdout.readline().decode().strip();assert accepted==expected[7],(accepted,child.stderr.read() if child.poll() is not None else '')
  child.kill();assert child.wait(timeout=10)==-signal.SIGKILL
 finally:
  if child.poll() is None:child.kill();child.wait()
  child.stdout.close();child.stderr.close()
 host=SceneHeat(descriptor,a.output/'killed-joint');assert host.inspect()['digest']==expected[7]
 receipt=host.step(6,'sr3-window-6');assert host.inspect()['digest']==expected[7]
 for rev in range(7,12):host.step(rev,'sr3-window-'+str(rev));retire_attempts(a.output/'attempts',a.output/'attempt-receipts')
 assert digests(host)==expected
 clone(a.qualified/'selected-checkpoint/joint.sqlite3',a.output/'cli-joint');cli=[sys.executable,'-B',str(ROOT/'scripts/scene_runtime/heat_host.py'),'--descriptor',str(descriptor),'--store',str((a.output/'cli-joint').resolve())]
 observed=json.loads(subprocess.check_output(cli+['inspect'],text=True));assert observed['revision']==6
 request=cli+['step','--revision','6','--operation-id','cli-window-6'];first=json.loads(subprocess.check_output(request,text=True));repeat=json.loads(subprocess.check_output(request,text=True));assert first==repeat and first['checkpoint_digest']==expected[7]
 retire_attempts(a.output/'attempts',a.output/'attempt-receipts')
 write(a.output/'result.json',dict(status='passed',checks=['fresh process advanced a conservative window and published expected head','SIGKILL after accepted native exchange','fresh reopen retained complete accepted state','same killed-process request reuses receipt without another Q debit','all 13 joint digests equal after continued recovery','ordinary headless CLI inspected midpoint','ordinary CLI step and same-request retry exact'],after_kill_digest=accepted,duplicate_receipt=receipt,cli_before=observed,cli_after=first,power_loss_claim=False))
 print('PASS advancing-process and ordinary CLI recovery: 7 checks')
if __name__=='__main__':main()
