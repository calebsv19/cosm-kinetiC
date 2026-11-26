"""Scene-bound composition of the existing two-participant transactional host."""
import argparse
import json
from pathlib import Path
import sys
if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scene_runtime.common import read,sha,require
from scene_runtime.heat_binding import validate,scene_binding
from scene_runtime.heat_observation import observe
from scene_runtime.sr1 import inspect as inspect_sr1
from coupling.framework import Framework,ref
from numeric_digest_stream import digest

class SceneHeat(Framework):
    def __init__(self,descriptor,store):
        self.descriptor_path=Path(descriptor).resolve();self.descriptor=validate(read(self.descriptor_path))
        d=self.descriptor;inspect_sr1(Path(d['experiment']),Path(d['verifier']))
        super().__init__(d['configuration'],store)
        # Extend the existing frozen binding, not its acceptance/journal logic.
        # This necessarily creates a new run identity and refuses old journals.
        self.binding['scene_runtime']=scene_binding(d);self.binding_digest=digest(self.binding)
        self.base_plan.update(plan_id=ref(self.binding),plan_ref=ref({'binding':self.binding_digest}))
        self.clock(dict(self.base_plan,initial_id=1,initial_validation=1,initial_checkpoints=[1,2],history=[]))

    def input_hashes(self):
        files=super().input_hashes();d=self.descriptor
        files['scene/descriptor']=sha(self.descriptor_path)
        files['scene/verifier']=sha(d['verifier'])
        for name in ('coupling/inert_cases.py','coupling/wind_presets.py','coupling/wind_sensitivity.py','coupling/driven_wind_qualification.py','coupling/scenario.py','coupling/qualification.py','fire_fluid_spatial.py'):
            files['scene/recipe/'+name]=sha(Path(__file__).resolve().parents[1]/name)
        for name in ('heat_binding.py','heat_host.py','heat_observation.py','sr1.py','admission.py','representations.py','common.py'):
            files['scene/adapter/'+name]=sha(Path(__file__).parent/name)
        parent=Path(d['experiment']);result=read(parent/'result.json')
        files['scene/result']=sha(parent/'result.json')
        for name in result['files']:files['scene/payload/'+name]=sha(parent/name)
        return files

    def observation(self):return observe(self.inspect(),self.descriptor)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--descriptor',type=Path,required=True);p.add_argument('--store',type=Path,required=True)
    p.add_argument('operation',choices=('init','inspect','step'));p.add_argument('--revision',type=int);p.add_argument('--operation-id');a=p.parse_args()
    host=SceneHeat(a.descriptor,a.store)
    if a.operation=='init':host.initialize()
    elif a.operation=='step':
        require(a.revision is not None and a.operation_id is not None,'step requires predecessor and operation ID');host.step(a.revision,a.operation_id)
    print(json.dumps(host.observation(),sort_keys=True,allow_nan=False))
if __name__=='__main__':main()
