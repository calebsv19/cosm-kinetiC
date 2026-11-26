"""Prescribed gas exchange controls and spatial combustion qualification."""
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from chemistry_combustion_exchange import CombustionExchange, example
from chemistry_workspace import execute, packet, restore


def reference(config, end):
    """Independent RK4 integration of methane, oxygen and cumulative oxidation."""
    exchange = config['exchange_rate_s']
    rates = [z['rate_m3_mol_s']/z['volume_m3'] for z in config['zones']]
    feed = config['zones'][0]['solid']
    initial = [*config['zones'][0]['initial_mol'][:2],*config['zones'][1]['initial_mol'][:2],0.,0.]
    steps = 4000
    dt = end/steps

    def derivative(time, state):
        fuel0,oxygen0,fuel1,oxygen1,_,_ = state
        release = feed['feed_mol']*feed['release_rate_s']*math.exp(-feed['release_rate_s']*time)
        oxidation = [rates[0]*fuel0*oxygen0,rates[1]*fuel1*oxygen1]
        f = exchange*(fuel1-fuel0)
        o = exchange*(oxygen1-oxygen0)
        return (release+f-oxidation[0],o-2.*oxidation[0],
                -f-oxidation[1],-o-2.*oxidation[1],*oxidation)

    for i in range(steps):
        t = i*dt
        a = derivative(t,initial)
        b = derivative(t+.5*dt,[x+.5*dt*k for x,k in zip(initial,a)])
        c = derivative(t+.5*dt,[x+.5*dt*k for x,k in zip(initial,b)])
        d = derivative(t+dt,[x+dt*k for x,k in zip(initial,c)])
        initial = [x+dt*(p+2.*q+2.*r+s)/6. for x,p,q,r,s in zip(initial,a,b,c,d)]
    return initial[-2:]


class CombustionExchangeTests(unittest.TestCase):
    def test_passive_exchange_and_zero_exchange(self):
        config = example()
        isolated = CombustionExchange(dict(config,exchange_rate_s=0.))
        isolated.advance(100)
        self.assertEqual(isolated.report()['combustion']['zone_extent_mol'],[0.,0.])

        config['zones'][0]['solid']['release_rate_s'] = 0.
        for zone in config['zones']:
            zone['rate_m3_mol_s'] = 0.
        config['zones'][1]['initial_temperature_k'] = 900.
        passive = CombustionExchange(config)
        start = passive.rows(passive.state)
        passive.advance(100)
        final = passive.rows(passive.state)
        remaining = math.exp(-2.*config['exchange_rate_s'])
        for i in (0,1):
            self.assertAlmostEqual(final[0][i]-final[1][i],(start[0][i]-start[1][i])*remaining,delta=2e-16)
        # Use the initial model energies and subtract the
        # separately accounted stationary solid energy before testing exchange.
        left,right = passive.zones
        start_solid = left.internal_energy([0.]*5+start[0][5:7],650.)
        report = passive.report()
        end_solid = left.internal_energy([0.]*5+final[0][5:7],report['thermal']['temperature_k'][0])
        self.assertAlmostEqual(final[0][-2]+final[1][-2],start[0][-2]+start[1][-2],delta=1e-10)
        # The stationary lump takes up heat when warmer gas reaches it.
        self.assertGreater(end_solid,start_solid)
        self.assertGreater(report['thermal']['temperature_k'][0],650.)
        self.assertLess(report['thermal']['temperature_k'][1],900.)

    def test_reacting_exchange_matches_rk4_and_reopens(self):
        expected = reference(example(),1.)
        errors = []
        for dt in (.04,.02,.01,.005):
            config = example()
            for zone in config['zones']:
                zone['dt_s'] = dt
            model = CombustionExchange(config)
            model.advance(round(1./dt))
            report = model.report()
            budgets = report['combustion']
            observed = budgets['zone_extent_mol']
            errors.append(max(abs(x-y) for x,y in zip(observed,expected)))
            if dt==.01:
                expected_checkpoint = packet(model)
            self.assertGreater(min(observed),0.)
            self.assertLess(max(map(abs,budgets['element_residual_mol'])),1e-15)
            self.assertLess(abs(budgets['energy_residual_j']),1e-10)
            self.assertAlmostEqual(report['totals_mol'][6],.010*(-math.expm1(-1.5)),delta=1e-16)
        self.assertLess(errors[-1],5e-8)
        for a,b in zip(errors,errors[1:]):
            self.assertGreater(a/b,3.8)
        print('two-zone oxidation RK4 errors under timestep halving',errors)
        path = ROOT/'data/chemistry/methane_two_zone_v1.json'
        opened = execute(None,dict(token=1,action='open',args=dict(path=path)))['session']
        staged = execute(None,dict(token=2,action='advance',args=dict(session=opened,steps=55)))['session']
        resumed = restore(None,staged)
        resumed.advance(45)
        self.assertEqual(packet(resumed),expected_checkpoint)


if __name__=='__main__':
    unittest.main()
