"""Native floor heat exchange with an independent one-cell reference."""
import copy
import math
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from coupling.inert_cases import recipe
from open_atmosphere import SCHEMA, run, validate


class FloorReceiverTest(unittest.TestCase):
    def test_single_cell_exact_transfer_and_overlap_refusal(self):
        workers=tuple(os.environ[k] for k in ('FIRE_FLUID_GROWTH_ROOT','FIRE_FLUID_FIRE_WORKER',
                                              'FIRE_FLUID_OPEN_WORKER','FIRE_FLUID_CLOCK_WORKER'))
        config=recipe(workers)['fluid']
        config.pop('wind_forcing')
        config['properties']['conductivity_w_m_k']=0.
        config['properties']['tracer_diffusivity_m2_s']=0.
        config['inert_object'].update(schema='physics_sim_floor_receiver/v1',axis=2,side=1,
            floor_bounds_ij=[2,2,3,3],support_depth_m=.0625,capacity_j_k=.1,h_w_m2_k=20.)
        cg=config['properties']['density_kg_m3']*config['properties']['heat_capacity_j_kg_k']*.0625**3
        q=2*16+2
        config['initial_energy_j']=[0.]*4096
        config['initial_energy_j'][q]=cg*10
        zero=[0.]*4096
        request=dict(config,schema=SCHEMA,state=None,steps=[dict(energy_j=zero,smoke_kg=zero)]*5)
        result=run(request,workers[2])
        state=result['state']['data']['inert_object']
        cs=.1
        conductance=20*.0625**2
        expected=10/(1/cg+1/cs)*(-math.expm1(-conductance*(1/cg+1/cs)*.025))
        self.assertAlmostEqual(state['gas_to_object_j'],expected,places=13)
        self.assertAlmostEqual(result['state']['data']['energy_j'][q]+expected,cg*10,places=13)
        self.assertAlmostEqual(state['temperature_k']-300+state['temperature_correction_k'],expected/cs,places=12)
        refused=copy.deepcopy(request)
        refused['inert_object'].update(floor_bounds_ij=[6,6,10,10],support_depth_m=.5)
        with self.assertRaisesRegex(ValueError,'floor support overlaps solid'):
            validate(refused)


if __name__=='__main__':
    unittest.main()
