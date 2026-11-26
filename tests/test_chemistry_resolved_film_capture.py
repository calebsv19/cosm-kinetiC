"""Rigid-wall acoustic convergence and a continuous gas/drop/film budget."""
import math
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from chemistry_droplet_carrier import AIR_CV, AIR_R
from chemistry_resolved_film_capture import ResolvedFilmCapture, example
from chemistry_resolved_gas import REFERENCE_PRESSURE, ResolvedGas
from chemistry_stefan_interface import REFERENCE_K
from chemistry_workspace import packet, restore

LIBRARY = os.environ['CHEMISTRY_WATER_INTERFACE_LIBRARY']


class ResolvedFilmTests(unittest.TestCase):
    def test_rigid_wall_standing_wave(self):
        height = 60e-6
        t0 = 298.15
        gamma = 1.+AIR_R/AIR_CV
        rho0 = REFERENCE_PRESSURE/(AIR_R*t0)
        sound = math.sqrt(gamma*AIR_R*t0)
        amplitude = 10.
        end = height/(4.*sound)
        errors = []
        for count in (8,16,32):
            steps = count
            volume = 1e-9*height/count
            dt = end/steps
            mesh = ResolvedGas(1,count,1e-3,height,volume,0.,dt)
            angle = [math.pi*(i+.5)/count for i in range(count)]
            state = []
            for phase in angle:
                p = REFERENCE_PRESSURE+amplitude*math.cos(phase)
                mass = rho0*(p/REFERENCE_PRESSURE)**(1./gamma)*volume
                t = p*volume/(mass*AIR_R)
                state.append([mass,0.,0.,0.,mass*AIR_CV*(t-REFERENCE_K)])
            start = [math.fsum(x) for x in zip(*state)]
            wall = 0.

            def rate(rows):
                fields = [mesh.fields(row) for row in rows]
                return mesh.rates(rows,fields)

            for _ in range(steps):
                first,low,high = rate(state)
                predictor = [[q+dt*r for q,r in zip(row,d)] for row,d in zip(state,first)]
                second,low2,high2 = rate(predictor)
                state = [[q+.5*dt*(a+b) for q,a,b in zip(row,d1,d2)]
                         for row,d1,d2 in zip(state,first,second)]
                wall += .5*dt*(low+high+low2+high2)
            fields = [mesh.fields(row) for row in state]
            phase = math.pi/4.
            exact_p = [amplitude*math.cos(a)*math.cos(phase) for a in angle]
            exact_w = [amplitude*math.sin(a)*math.sin(phase)/(rho0*sound) for a in angle]
            error = max(max(abs(f[4]-REFERENCE_PRESSURE-p)/amplitude,
                            abs(f[2]-w)*rho0*sound/amplitude) for f,p,w in zip(fields,exact_p,exact_w))
            errors.append(error)
            expected_wall_p = REFERENCE_PRESSURE+amplitude*math.cos(phase)
            self.assertAlmostEqual(mesh.wall_pressure(fields[0],-1.),expected_wall_p,delta=3.)
            total = [math.fsum(x) for x in zip(*state)]
            self.assertAlmostEqual(total[0],start[0],delta=1e-35)
            self.assertAlmostEqual(total[4],start[4],delta=1e-28)
            self.assertAlmostEqual(total[3]+wall,0.,delta=1e-28)
        print('normalized standing-wave errors at 8, 16, 32 layers',errors)
        self.assertLess(errors[2],.05)
        self.assertGreater(errors[0],1.6*errors[1])
        self.assertGreater(errors[1],1.6*errors[2])

    def test_drop_impact_exchange_and_reopen(self):
        model = ResolvedFilmCapture(LIBRARY,example())
        model.advance(3000)
        before = model.report()
        self.assertFalse(before['film_capture']['captured'])
        gas = before['resolved_gas']
        self.assertLess(gas['parcel_impulse_into_gas_kg_m_s'],-1e-15)
        self.assertNotEqual(gas['bottom_pressure_pa'],gas['top_pressure_pa'])
        self.assertGreater(max(gas['normal_velocity_m_s'])-min(gas['normal_velocity_m_s']),1e-5)
        reopened = restore(LIBRARY,packet(model))
        model.advance(1200)
        reopened.advance(1200)
        self.assertEqual(packet(model),packet(reopened))
        impact = model.report()
        self.assertTrue(impact['film_capture']['captured'])
        model.advance(1800)
        final = model.report()
        event = final['film_capture']
        gas = final['resolved_gas']
        self.assertEqual(event['airborne_water_kg'],0.)
        self.assertGreater(event['captured_water_kg'],2e-13)
        self.assertGreater(event['film_evaporated_after_impact_kg'],1e-16)
        self.assertEqual(gas['droplet_impact_impulse_kg_m_s'],
                         impact['resolved_gas']['droplet_impact_impulse_kg_m_s'])
        self.assertLess(gas['droplet_impact_impulse_kg_m_s'],-1e-14)
        self.assertLess(abs(gas['normal_momentum_residual_kg_m_s']),5e-24)
        self.assertLess(abs(gas['gas_normal_exchange_residual_kg_m_s']),5e-24)
        self.assertLess(abs(event['water_residual_kg']),1e-23)
        self.assertLess(abs(event['energy_residual_j']),1e-20)
        old,new = (r['wall_film']['height_m'] for r in (impact,final))
        self.assertLess(new[4],old[4])
        self.assertGreater(new[3],old[3])
        self.assertGreater(new[5],old[5])
        self.assertEqual(packet(restore(LIBRARY,packet(model))),packet(model))
        print('capture time (s), end film peak (m)',event['capture_time_s'],max(new))


if __name__=='__main__':
    unittest.main()
