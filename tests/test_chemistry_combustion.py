"""Independent rate, adiabatic thermochemistry, and solid conversion controls."""
import json
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from chemistry_combustion import Combustion, example
from chemistry_combustion_thermo import gas_energy
from chemistry_reactor import digest
from chemistry_workspace import execute, packet, restore

# NIST-JANAF Shomate fits from the five gas pages linked in RC8_RESULT.md.
# Each row gives the upper limit and coefficients A..F, omitting G and H.
SHOMATE = (
    ((1300.,-.703029,108.4773,-42.52157,5.862788,.678565,-76.84376),
     (6000.,85.81217,11.26467,-2.114146,.138190,-26.42221,-153.5327)),
    ((700.,31.32234,-20.23531,57.86644,-36.50624,-.007374,-8.903471),
     (2000.,30.03235,8.772972,-3.988133,.788313,-.741599,-11.32468),
     (6000.,20.91111,10.72071,-2.020498,.146449,9.245722,5.337651)),
    ((1200.,24.99735,55.18696,-33.69137,7.948387,-.136638,-403.6075),
     (6000.,58.16639,2.720074,-.492289,.038844,-6.447293,-425.9186)),
    ((1700.,30.092,6.832514,6.793435,-2.534480,.082139,-250.8810),
     (6000.,41.96426,8.622053,-1.499780,.098119,-11.15764,-272.1797)),
    ((2000.,19.50583,19.88705,-8.598535,1.369784,.527601,-4.935202),
     (6000.,35.51872,1.128728,-.196103,.014662,-4.553760,-18.97091)),
)
GAS_CONSTANT = 8.31446261815324


def shomate_u(amounts, kelvin):
    t = kelvin/1000.
    internal = 0.
    for n,segments in zip(amounts,SHOMATE):
        upper,a,b,c,d,e,f = next(row for row in segments if kelvin<=row[0])
        internal += n*(1000.*(a*t+b*t*t/2.+c*t**3/3.+d*t**4/4.-e/t+f)-GAS_CONSTANT*kelvin)
    return internal


def shomate_final(initial, temperature, products):
    target = shomate_u(initial,temperature)
    lower,upper = 500.,3500.
    for _ in range(52):
        middle = (lower+upper)/2.
        if shomate_u(products,middle)>target:
            upper = middle
        else:
            lower = middle
    return (lower+upper)/2.


def solid_case(dt=.01):
    case = example(.002,.030,dict(feed_mol=.010,release_rate_s=1.5,release_energy_j_mol=30000.))
    case['dt_s'] = dt
    return case


def reference_solid_oxidation(case, end):
    # Integrate only oxidation by classical RK4. Solid release is analytical
    # at every stage, so this does not share the production splitting method.
    feed,release_rate = case['solid']['feed_mol'],case['solid']['release_rate_s']
    fuel,oxygen = case['initial_mol'][:2]
    k = case['rate_m3_mol_s']/case['volume_m3']

    def rate(time, progress):
        released = -feed*math.expm1(-release_rate*time)
        return k*(fuel+released-progress)*(oxygen-2.*progress)

    count = 4000
    dt = end/count
    progress = 0.
    for step in range(count):
        time = step*dt
        a = rate(time,progress)
        b = rate(time+.5*dt,progress+.5*dt*a)
        c = rate(time+.5*dt,progress+.5*dt*b)
        d = rate(time+dt,progress+dt*c)
        progress += dt*(a+2.*b+2.*c+d)/6.
    return progress


class CombustionTests(unittest.TestCase):
    def assert_budget(self, report):
        budgets = report['combustion']
        self.assertLess(max(map(abs,budgets['element_residual_mol'])),1e-15)
        self.assertLess(abs(budgets['mass_residual_kg']),1e-17)
        self.assertLess(abs(budgets['energy_residual_j']),1e-10)
        self.assertGreaterEqual(min(report['totals_mol']),0.)

    def test_fuel_oxygen_stoichiometric_and_inert_cases(self):
        for fuel,oxygen in ((.012,.030),(.020,.024),(.012,.024),(.012,0.),(0.,.024),(.012,.024+2e-16)):
            with self.subTest(fuel=fuel,oxygen=oxygen):
                case = example(fuel,oxygen)
                model = Combustion(case)
                initial = model.report()
                model.advance(100)
                report = model.report()
                limiting,excess = sorted((fuel,oxygen/2.))
                gap = excess-limiting
                # Analytical concentration ratio for unequal feeds. Its
                # equimolar limit uses the reciprocal concentration solution.
                coefficient = 2.*case['rate_m3_mol_s']/case['volume_m3']
                if gap<1e-14:
                    remaining = limiting/(1.+limiting*coefficient)
                else:
                    ratio = limiting/excess*math.exp(-coefficient*gap)
                    remaining = gap*ratio/(1.-ratio)
                expected = limiting-remaining
                self.assertAlmostEqual(report['extent_mol'][0],expected,delta=1e-15)
                self.assertEqual(report['combustion']['gas_mol'],initial['combustion']['gas_mol'])
                self.assert_budget(report)
                if limiting==0.:
                    self.assertEqual(report['totals_mol'],initial['totals_mol'])
                    self.assertEqual(report['combustion']['temperature_k'],initial['combustion']['temperature_k'])

    def test_independent_nist_adiabatic_endpoints_and_depletion(self):
        for fuel,oxygen in ((.012,.030),(.020,.024),(.012,.024)):
            # Large rate-times-dt advances the selected closure to its
            # stoichiometric endpoint while respecting the exact bound.
            case = example(fuel,oxygen)
            case.update(dt_s=1.,rate_m3_mol_s=1000.)
            model = Combustion(case)
            model.advance(2000)
            report = model.report()
            progress = min(fuel,oxygen/2.)
            target = [fuel-progress,oxygen-2.*progress,progress,2.*progress,.18]
            for actual,expected in zip(report['totals_mol'],target):
                self.assertAlmostEqual(actual,expected,delta=3e-9)
            reference = shomate_final(case['initial_mol'],650.,target)
            pressure = math.fsum(target)*GAS_CONSTANT*reference/case['volume_m3']
            self.assertAlmostEqual(report['combustion']['temperature_k'],reference,delta=6.)
            self.assertAlmostEqual(report['combustion']['pressure_pa'],pressure,delta=2200.)
            self.assert_budget(report)
            print('batch endpoint',fuel,oxygen,report['combustion']['temperature_k'],reference)
        h = gas_energy((0.,0.,1.,2.,0.),298.15)-gas_energy((1.,2.,0.,0.,0.),298.15)
        self.assertAlmostEqual(h,-802300.,delta=300.)

    def test_endothermic_release_control_and_oxidation(self):
        config = solid_case()
        config['rate_m3_mol_s'] = 0.
        release = Combustion(config)
        release.advance(100)
        report = release.report()
        expected = .010*(-math.expm1(-1.5))
        self.assertAlmostEqual(report['totals_mol'][0],.002+expected,delta=2e-16)
        self.assertAlmostEqual(report['combustion']['carbon_residue_mol'],expected,delta=2e-16)
        self.assertLess(report['combustion']['temperature_k'],650.)
        self.assert_budget(report)
        reference = reference_solid_oxidation(solid_case(),1.)
        errors = []
        for dt in (.04,.02,.01):
            model = Combustion(solid_case(dt))
            model.advance(round(1./dt))
            report = model.report()
            self.assertAlmostEqual(report['extent_mol'][1],expected,delta=2e-16)
            self.assertGreater(report['combustion']['temperature_k'],650.)
            self.assertGreater(report['combustion']['pressure_pa'],release.report()['combustion']['pressure_pa'])
            self.assert_budget(report)
            errors.append(abs(report['extent_mol'][0]-reference))
        self.assertLess(errors[-1],5e-8)
        for a,b in zip(errors,errors[1:]):
            self.assertGreater(a/b,3.8)
        print('solid oxidation errors under timestep halving',errors)

    def test_workspace_json_restart_and_failed_batch_rollback(self):
        path = ROOT/'data/chemistry/methane_solid_feed_v1.json'
        opened = execute(None,dict(token=1,action='open',args=dict(path=str(path))))['session']
        first = execute(None,dict(token=2,action='advance',args=dict(session=opened,steps=35)))['session']
        reopened = restore(None,json.loads(json.dumps(first)))
        reopened.advance(65)
        direct = restore(None,opened)
        direct.advance(100)
        self.assertEqual(packet(reopened),packet(direct))
        bad = packet(direct)['checkpoint']
        bad['payload']['state'][1] = .011
        bad['sha256'] = digest(bad['payload'])
        with self.assertRaisesRegex(ValueError,'depleted inventory'):
            direct.restore(bad)
        self.assertEqual(packet(direct),packet(reopened))
        hot = example()
        hot['initial_temperature_k'] = 3400.
        model = Combustion(hot)
        before = packet(model)
        with self.assertRaisesRegex(ValueError,'outside temperature range'):
            model.advance(20)
        self.assertEqual(packet(model),before)


if __name__=='__main__':
    unittest.main()
