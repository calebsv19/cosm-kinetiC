#!/usr/bin/env python3
"""Supplemental immutable-descriptor and resealed joint-state refusal probes."""
import argparse,copy,json,sqlite3,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from scene_runtime.common import read,write,sha
from scene_runtime.heat_host import SceneHeat
from numeric_digest_stream import digest

def main():
 p=argparse.ArgumentParser();p.add_argument('--qualified',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
 descriptor=a.qualified/'reference/descriptor.json';original=descriptor.read_bytes();copy_path=a.output/'descriptor.json';copy_path.write_bytes(original)
 source=SceneHeat(descriptor,a.qualified/'reference/joint');before=sha(source.path)
 host=SceneHeat(copy_path,a.qualified/'reference/joint');host.inspect();copy_path.write_bytes(original+b'\n')
 try:
  try:host.inspect()
  except ValueError as error:assert 'framework input bytes changed' in str(error)
  else:raise AssertionError('descriptor byte drift admitted')
 finally:copy_path.write_bytes(original)
 assert sha(source.path)==before
 corrupt=a.output/'corrupt-joint';corrupt.mkdir()
 with sqlite3.connect(source.path.resolve().as_uri()+'?mode=ro',uri=True) as src,sqlite3.connect(corrupt/'joint.sqlite3') as dest:src.backup(dest)
 with sqlite3.connect(corrupt/'joint.sqlite3') as db:
  revision,payload=db.execute('select revision,payload from checkpoints order by revision desc limit 1').fetchone();cp=source.journal.decode(payload)
  f=cp['fluid'];o=f['state']['data']['inert_object'];o['gas_to_object_j']+=1.;o['temperature_k']+=.1
  f['state']['digest']=digest(f['state']);f['fields']['inert_object']=copy.deepcopy(o);f['digest']=digest(f);cp['evidence']['state_digest']=f['state']['digest'];cp['digest']=digest(cp)
  db.execute('update checkpoints set payload=? where revision=?',(source.journal.encode(cp),revision))
 try:SceneHeat(descriptor,corrupt).inspect()
 except ValueError as error:refusal=str(error)
 else:raise AssertionError('resealed impossible heat inventory admitted')
 assert sha(source.path)==before
 write(a.output/'result.json',dict(status='passed',checks=['byte-identical descriptor copy admits ordinary successful reopen','descriptor byte drift refused','accepted journal unchanged on descriptor refusal','resealed object Q/temperature tamper refused','original accepted journal unchanged'],tamper_refusal=refusal))
 print('PASS supplemental scene admission: 5 checks')
if __name__=='__main__':main()
