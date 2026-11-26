"""Closed-form controls for the PMMA calibration and slab operators."""
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from chemistry_pmma_calibrate import mass_curve
from chemistry_pmma_enthalpy import SensibleHeat
from chemistry_pmma_slab import Slab, absorbed_radiation, heat_solve, remap


class PMMATests(unittest.TestCase):
    def test_constant_temperature_rate(self):
        trace = [(time,650.,0.) for time in (0.,1.,3.,6.,10.)]
        result = list(mass_curve(trace,math.log(.2),0.))
        for (time,*_),observed in zip(trace,result):
            self.assertAlmostEqual(observed,math.exp(-.2*time),places=14)

    def test_implicit_conduction_matches_two_cell_reference(self):
        dt,capacity,conductance = .5,10.,2.
        first,second = heat_solve([400.,300.],[capacity]*2,[conductance],0.,0.,dt)
        expected_difference = 100./(1.+2.*dt*conductance/capacity)
        self.assertAlmostEqual(first-second,expected_difference,places=12)
        self.assertAlmostEqual(first+second,700.,places=12)

    def test_remap_preserves_energy_with_depleted_cell(self):
        total,energy = remap([0.,1.5,.5],[0.,3.,4.])
        self.assertEqual(total,2.)
        self.assertAlmostEqual(math.fsum(energy),7.,places=14)
        expected = [4./3.,4./3.,13./3.]
        for result,target in zip(energy,expected):
            self.assertAlmostEqual(result,target,places=14)

    def test_heated_slab_decomposes_with_separate_ledgers(self):
        case = dict(pmma_kg=.026689,epoxy_kg=.001565,diameter_m=.0699,
                    thickness_m=.0059,initial_k=293.15,gas_k=298.15,
                    wall_k=289.15,flux_kw_m2=50,mean_flux_kw_m2=49.3)
        material = dict(log_prefactor=25.41,activation_j_mol=160720.,
                        heat_j_kg=891000.,cp_j_kg_k=2200.)
        parallel = [(.35,25.,160000.,800000.),(.64,26.,165000.,900000.),(.01,None,0.,0.)]
        for reactions in (None,parallel):
            for absorption in (None,2620.):
                with self.subTest(parallel=reactions is not None,absorption=absorption):
                    slab = Slab(material,case,cells=16,backing_cells=16,
                                reactions=reactions,absorption=absorption)
                    max_energy = max_mass = 0.
                    for _ in range(2400):
                        slab.step(.25)
                        result = slab.report()
                        max_energy = max(max_energy,abs(result['energy_residual_j']))
                        max_mass = max(max_mass,abs(result['mass_residual_kg']))
                    self.assertGreater(result['back_temperature_k'],case['initial_k'])
                    self.assertGreater(result['volatile_kg'],case['pmma_kg'])
                    self.assertLess(result['numerical_tail_kg'],3e-6)
                    self.assertLess(max_mass,1e-12)
                    self.assertLess(max_energy,1e-5)
                    if reactions:
                        self.assertAlmostEqual(math.fsum(slab.components[-1])*slab.area,
                                               .01*(case['pmma_kg']+case['epoxy_kg']),places=14)

    def test_heat_capacity_enthalpy_through_glass_transition(self):
        curve = SensibleHeat(((300.,1000.),(380.,1500.),(400.,2000.),(600.,2500.)),300.)
        self.assertAlmostEqual(curve.enthalpy(400.),135000.)
        self.assertAlmostEqual(curve.enthalpy(390.)-curve.enthalpy(380.),16250.)
        for temperature in (280.,300.,365.,380.,395.,400.,500.,600.,750.):
            self.assertAlmostEqual(curve.temperature(curve.enthalpy(temperature)),temperature)
        falling = SensibleHeat(((300.,2500.),(500.,1000.)),400.)
        self.assertAlmostEqual(falling.temperature(falling.enthalpy(450.)),450.)

    def test_variable_heat_capacity_preserves_transmitted_energy(self):
        case = dict(pmma_kg=.026689,epoxy_kg=.001565,diameter_m=.0699,
                    thickness_m=.0059,initial_k=293.15,gas_k=298.15,
                    wall_k=289.15,flux_kw_m2=50,mean_flux_kw_m2=49.3)
        material = dict(log_prefactor=25.41,activation_j_mol=160720.,
                        heat_j_kg=891000.,cp_j_kg_k=2130.)
        table = ((300.,1300.),(390.,1850.),(410.,2100.),(700.,2860.))
        slab = Slab(material,case,cells=8,backing_cells=8,absorption=300.,
                    pmma_heat_capacity=table)
        seen = []
        for _ in range(500):
            slab.step(.5)
            seen.append(slab.report())
        self.assertGreater(seen[-1]['volatile_kg'],.001)
        self.assertLess(max(abs(row['energy_residual_j']) for row in seen),1e-6)
        self.assertLess(max(abs(row['mass_residual_kg']) for row in seen),1e-12)

    def test_pmma_conductivity_uses_local_temperature_and_series_faces(self):
        case = dict(pmma_kg=.027,epoxy_kg=.002,diameter_m=.0699,
                    thickness_m=.0059,initial_k=293.15,gas_k=298.15,
                    wall_k=289.15,flux_kw_m2=50,mean_flux_kw_m2=49.3)
        material = dict(cp_j_kg_k=2130.,heat_j_kg=900000.,
                        log_prefactor=-1000.,activation_j_mol=0.)
        table = ((300.,.1),(400.,.2))
        slab = Slab(material,case,cells=4,backing_cells=4,pmma_conductivity=table)
        slab.temperature[:5] = [450.,400.,350.,250.,230.]
        self.assertEqual(slab.solid_k(250.),.1)
        self.assertEqual(slab.solid_k(450.),.2)
        dx = slab.solid/(slab.cells*slab.density)
        backing_r = .5*slab.back_dx/.0576
        self.assertAlmostEqual(slab.report()['back_temperature_k'],
                               250.-20.*(.5*dx/.1)/(.5*dx/.1+backing_r))
        with patch('chemistry_pmma_slab.heat_solve',
                   side_effect=lambda temperature,*_:temperature.copy()) as solve:
            slab.step(.001)
        conductance = solve.call_args.args[2]
        self.assertAlmostEqual(conductance[2],1./(.5*dx/.15+.5*dx/.1))
        self.assertAlmostEqual(conductance[3],1./(.5*dx/.1+backing_r))
        with self.assertRaisesRegex(ValueError,'increasing temperatures'):
            Slab(material,case,pmma_conductivity=((300.,.1),(300.,.2)))

    def test_bond_temperature_matches_series_resistance(self):
        case = dict(pmma_kg=.027,epoxy_kg=.002,diameter_m=.0699,
                    thickness_m=.0059,initial_k=293.15,gas_k=298.15,
                    wall_k=289.15,flux_kw_m2=50,mean_flux_kw_m2=49.3)
        material = dict(cp_j_kg_k=2130.)
        density, conductivity = 1150., .08
        for cells in (4,48):
            slab = Slab(material,case,cells=cells,bond=(density,conductivity))
            adhesive_mass = case['epoxy_kg']/slab.area
            depth = adhesive_mass/slab.density
            thickness = adhesive_mass/density
            width = (case['thickness_m']+depth)/cells
            flux = 700.
            cold_face = 400.
            # Steady manufactured profile measured inward from the backing face.
            for i in range(cells):
                position = (cells-i-.5)*width
                resistance = (min(position/depth,1.)*thickness/conductivity+
                              max(0.,position-depth)/.20)
                slab.temperature[i] = cold_face+flux*resistance
            slab.temperature[cells] = cold_face-flux*.5*slab.back_dx/.0576
            for fraction in (0.,.5,1.):
                measured = slab.report(fraction)['back_temperature_k']
                expected = cold_face+fraction*flux*thickness/conductivity
                self.assertAlmostEqual(measured,expected,places=11)

    def test_depth_sources_match_analytic_transmission_on_two_meshes(self):
        incident = 40000.
        for cells in (10,20):
            sources = absorbed_radiation(incident,2620.,.002/cells,cells)
            self.assertAlmostEqual(math.fsum(sources),incident,places=10)
            self.assertAlmostEqual(sources[-1],incident*math.exp(-2620.*.002),places=10)
            self.assertAlmostEqual(math.fsum(sources[:cells//2]),
                                   incident*(1.-math.exp(-2620.*.001)),places=10)


if __name__=='__main__':
    unittest.main()
