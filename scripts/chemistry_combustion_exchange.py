"""Two equal closed zones with prescribed conservative gas exchange."""
import copy
import hashlib
import math
from pathlib import Path

from chemistry_combustion import (
    ATOMIC_KG_MOL, GAS_STOICHIOMETRY, Combustion, bounded, example as chamber_example,
    oxidation_delta,
)
from chemistry_combustion_thermo import gas_energy
from chemistry_reactor import digest
from chemistry_stefan_interface import StefanInterface

SCHEMA = 'rc8-combustion-exchange/v1'
GAS_SPECIES = len(GAS_STOICHIOMETRY)
INVENTORY_SIZE = GAS_SPECIES+2
ZONE_SIZE = INVENTORY_SIZE+2


def example():
    fuel = chamber_example(.002,0.,dict(feed_mol=.010,release_rate_s=1.5,release_energy_j_mol=30000.))
    oxidizer = chamber_example(0.,.030)
    return dict(schema=SCHEMA,n=[2,1,1],chemistry=fuel['chemistry'],
                exchange_rate_s=1.2,zones=[fuel,oxidizer])


class CombustionExchange:
    def __init__(self, config):
        if set(config)!=set(example()) or config['schema']!=SCHEMA or config['n']!=[2,1,1]:
            raise ValueError('two-zone combustion configuration')
        self.config = copy.deepcopy(config)
        if not isinstance(config['zones'],list) or len(config['zones'])!=2:
            raise ValueError('combustion requires two zones')
        self.zones = [Combustion(zone) for zone in config['zones']]
        left,right = self.zones
        chemistry = next((zone.config['chemistry'] for zone in self.zones if zone.config['solid'] is not None),
                         left.config['chemistry'])
        if left.volume!=right.volume or left.dt!=right.dt or config['chemistry']!=chemistry:
            raise ValueError('combustion zones require equal volumes, timesteps and matching display')
        self.dt = left.dt
        exchange = bounded(config['exchange_rate_s'],0.,1000.,'exchange rate')
        # Each scalar difference decays as exp(-2*exchange*t). This is a half step.
        self.exchange_fraction = -.5*math.expm1(-exchange*self.dt)
        self.state = [q for zone in self.zones for q in (*zone.inventory(zone.state),zone.energy,0.)]
        self.tick = 0
        self.baseline = self.totals(self.state)
        self.engine = digest([left.engine,hashlib.sha256(Path(__file__).read_bytes()).hexdigest()])
        self.adapter = 'two-zone-combustion'
        self.validate(self.state)

    @staticmethod
    def rows(state):
        return state[:ZONE_SIZE],state[ZONE_SIZE:]

    def totals(self, state):
        left,right = self.rows(state)
        elements = [math.fsum(values) for values in zip(
            *(Combustion.element_totals(row[:INVENTORY_SIZE]) for row in (left,right)))]
        return [*elements,math.fsum((left[-2],right[-2]))]

    def mix(self, left, right):
        if not self.exchange_fraction:
            return
        # Only the gas fraction and its current formation-inclusive internal
        # energy cross the exchange boundary. The resident solids stay put.
        temperatures = [zone.readout(row[:INVENTORY_SIZE],row[-2])[1]
                        for zone,row in zip(self.zones,(left,right))]
        energies = [gas_energy(row[:GAS_SPECIES],t) for row,t in zip((left,right),temperatures)]
        for i in range(GAS_SPECIES):
            moved = self.exchange_fraction*(left[i]-right[i])
            left[i] -= moved
            right[i] += moved
        moved_energy = self.exchange_fraction*(energies[0]-energies[1])
        left[-2] -= moved_energy
        right[-2] += moved_energy

    def react(self, zone, row):
        half_release = -math.expm1(-.5*zone.release_rate*self.dt)
        moved = row[5]*half_release
        row[5] -= moved
        row[6] += moved
        row[0] += moved
        zone.readout(row[:INVENTORY_SIZE],row[-2])
        extent = oxidation_delta(row[0],row[1],zone.rate*self.dt/zone.volume)
        for i,nu in enumerate(GAS_STOICHIOMETRY):
            row[i] += extent*nu
        row[-1] += extent
        zone.readout(row[:INVENTORY_SIZE],row[-2])
        moved = row[5]*half_release
        row[5] -= moved
        row[6] += moved
        row[0] += moved

    def validate(self, state):
        if len(state)!=2*ZONE_SIZE or any(type(v) not in (int,float) or not math.isfinite(v) for v in state):
            raise ValueError('combustion exchange state shape or value')
        for zone,row in zip(self.zones,self.rows(state)):
            if (min(row[:INVENTORY_SIZE])<0. or row[-1]<0. or (not zone.rate and row[-1]) or
                    (not zone.release_rate and row[6]) or abs(math.fsum(row[5:7])-zone.feed)>2e-10*zone.feed):
                raise ValueError('combustion exchange local inventory')
            zone.readout(row[:INVENTORY_SIZE],row[-2])
        if any(abs(a-b)>2e-10*max(abs(b),floor) for a,b,floor in
               zip(self.totals(state),self.baseline,(1e-15,1e-15,1e-15,1e-15,1.))):
            raise ValueError('combustion exchange conservation ledger')
        # O2 consumption can only come from the two oxidation extents.
        left,right = self.rows(state)
        depletion = math.fsum((*(zone.initial[1] for zone in self.zones),-left[1],-right[1]))
        if abs(depletion-2.*math.fsum((left[-1],right[-1])))>2e-10*max(self.baseline[2],1e-15):
            raise ValueError('combustion exchange extent ledger')

    def advance(self, steps):
        if type(steps) is not int or not 0<=steps<=10000 or self.tick+steps>2**53:
            raise ValueError('combustion exchange step count')
        left,right = self.rows(self.state)
        for _ in range(steps):
            self.mix(left,right)
            for zone,row in zip(self.zones,(left,right)):
                self.react(zone,row)
            self.mix(left,right)
            self.validate(left+right)
        self.state = left+right
        self.tick += steps

    def checkpoint(self):
        payload = dict(schema=SCHEMA,config=digest(self.config),adapter=self.adapter,
                       engine=self.engine,state=self.state.copy(),tick=self.tick)
        return dict(payload=payload,sha256=digest(payload))

    restore = StefanInterface.restore

    def report(self):
        rows = self.rows(self.state)
        fields = [zone.readout(row[:INVENTORY_SIZE],row[-2]) for zone,row in zip(self.zones,rows)]
        temperatures = [f[1] for f in fields]
        pressures = [f[2] for f in fields]
        species = len(self.config['chemistry']['species'])
        amounts = [row[:species] for row in rows]
        totals = self.totals(self.state)
        residuals = [a-b for a,b in zip(totals,self.baseline)]
        reconstructed_energy = math.fsum(zone.internal_energy(row[:INVENTORY_SIZE],temperature)
                                         for zone,row,temperature in zip(self.zones,rows,temperatures))
        energy_residual = reconstructed_energy-self.baseline[-1]
        extent = [math.fsum(row[-1] for row in rows)]
        if species>GAS_SPECIES:
            extent.append(math.fsum(row[6] for row in rows))
        return dict(tick=self.tick,time_s=self.tick*self.dt,
                    totals_mol=[math.fsum(values) for values in zip(*amounts)],
                    concentration_mol_m3=[[q/zone.volume for q in row] for zone,row in zip(self.zones,amounts)],
                    extent_mol=extent,
                    thermal=dict(temperature_k=temperatures,property_id='GRI-Mech 3.0 NASA7',
                                 internal_ledger_residual_j=energy_residual),
                    combustion=dict(temperature_k=max(temperatures),pressure_pa=max(pressures),
                                    zone_pressure_pa=pressures,zone_extent_mol=[row[-1] for row in rows],
                                    element_residual_mol=residuals[:4],
                                    mass_residual_kg=math.fsum(a*b for a,b in zip(residuals,ATOMIC_KG_MOL)),
                                    internal_energy_j=totals[-1],energy_residual_j=energy_residual))
