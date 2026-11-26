"""Grounded topology admission, native masked sources, and contact energy accounting."""
import copy
import math
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from coupling.inert_cases import recipe
from coupling.solid_box import blocked_faces, topology
from fire_fluid_floor_contact import BURN_ONSET, DX, NEAR, THERMAL, direct_contact, floor_step
from open_atmosphere import SCHEMA, run, validate


class FloorContactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        growth = os.environ.get('FIRE_FLUID_GROWTH_ROOT')
        if not growth:
            raise unittest.SkipTest('set the explicit Fire–Fluid worker environment')
        sys.path.insert(0, str(Path(growth) / 'scripts'))

    def test_grounded_source_and_support_admission(self):
        worker = os.environ['FIRE_FLUID_OPEN_WORKER']
        config = recipe((os.environ['FIRE_FLUID_GROWTH_ROOT'],os.environ['FIRE_FLUID_FIRE_WORKER'],
                         worker,os.environ['FIRE_FLUID_CLOCK_WORKER']), live=True)['fluid']
        config['solid_box'].update(schema='physics_sim_grounded_box/v1',
                                   lower_m=[6*DX,6*DX,0.],upper_m=[10*DX,10*DX,4*DX])
        config['inert_object'].update(schema='physics_sim_floor_receiver/v1',axis=2,side=1,
                                      floor_bounds_ij=[12,6,14,10],support_depth_m=2*DX)
        zero = [0.]*4096
        energy = zero.copy()
        energy[6*16+12] = .01
        request = dict(config,schema=SCHEMA,state=None,
                       steps=[dict(energy_j=energy,smoke_kg=zero)]*2)
        result = run(request,worker)
        mask = topology(request)
        data = result['state']['data']
        self.assertEqual(sum(mask),64)
        self.assertTrue(all(data['face_velocity_m_s'][i]==0 for i in blocked_faces(request,mask)))
        self.assertTrue(all(data['energy_j'][i]==0 for i,solid in enumerate(mask) if solid))
        self.assertGreater(data['inert_object']['gas_to_object_j'],0.)
        first = run(dict(request,steps=request['steps'][:1]),worker)
        resumed = run(dict(request,state=first['state'],steps=request['steps'][1:]),worker)
        self.assertEqual(resumed['state'],result['state'])
        bad = copy.deepcopy(request)
        bad['inert_object']['floor_bounds_ij'] = [6,6,7,7]
        with self.assertRaisesRegex(ValueError,'floor support overlaps solid'):
            validate(bad)
        bad = copy.deepcopy(request)
        bad['steps'][0]['energy_j'][6*16+6] = .01
        with self.assertRaisesRegex(ValueError,'source intersects solid'):
            validate(bad)
        bad = copy.deepcopy(request)
        bad['solid_box']['schema'] = 'physics_sim_stationary_box/v1'
        with self.assertRaises(ValueError):
            validate(bad)
        bad['solid_box']['schema'] = 'physics_sim_grounded_box/v1'
        bad['solid_box']['lower_m'][2] = DX
        with self.assertRaisesRegex(ValueError,'must touch the floor'):
            validate(bad)

    def test_contact_debit_and_reverse_transfer(self):
        from fire_source.box_surface import with_heat
        from fire_source.combustible_receiver import initial
        from fire_source.contract import RULES, areas, state_decode

        raw = initial(os.environ['FIRE_FLUID_FIRE_WORKER'],DX,.02,dict.fromkeys(RULES,0.),5,5)
        area = areas(dict(width=5,height=5,cell_size_m=DX))
        warm = with_heat(raw,[.4]*25)
        cooled,buried,exposed,debit,along = direct_contact(warm,area,0.,0.,.02)
        capacity = math.fsum(area)*THERMAL['box_j_m2_k']
        inverse = 1/capacity+1/THERMAL['buried_j_k']
        expected_debit = .4*THERMAL['kelvin_per_proxy']*(-math.expm1(-THERMAL['contact_w_k']*.02*inverse))/inverse
        self.assertAlmostEqual(debit,expected_debit,delta=3e-10)
        remaining = state_decode(cooled)['fields']['heat'][0]
        previous = state_decode(warm)['fields']['heat'][0]
        self.assertAlmostEqual(debit,(previous-remaining)*capacity*THERMAL['kelvin_per_proxy'],places=14)
        self.assertAlmostEqual(debit,buried*THERMAL['buried_j_k']+exposed*THERMAL['exposed_j_k'],places=14)
        self.assertAlmostEqual(along,exposed*THERMAL['exposed_j_k'],places=14)
        _,_,_,debit,_ = direct_contact(raw,area,.04,.03,.02)
        self.assertLess(debit,0.)

    def test_warm_boundary_keeps_coupling_until_native_ignition(self):
        from fire_source.combustible_receiver import initial
        from fire_source.contract import RULES

        worker = os.environ['FIRE_FLUID_FIRE_WORKER']
        rates = dict.fromkeys(RULES,0.)
        rates.update(burn_rate=.35,heat_per_burn=4.,heat_diffusion=.025,
                     heat_cooling=.1,ignition_threshold=.10,ignition_gain=8.,burn_cooling=.5)
        raw = initial(worker,DX,.02,rates,5,5)
        # The applied temperature keeps rising while the selected edge loses heat
        # to the cold grid. Its first crossing must remain visible in the receipt.
        latched = {}
        for tick in range(30):
            raw,burn,_,latched = floor_step(worker,raw,
                [('contact',.0201+.001*tick,NEAR)],.02,latched)
        self.assertEqual(latched,{'contact':1})
        self.assertTrue(any(burn[i]>BURN_ONSET for i in NEAR))


if __name__ == '__main__':
    unittest.main()
