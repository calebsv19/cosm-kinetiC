"""Closed methane oxidation with an optional finite synthetic solid feedstock."""
import copy
import hashlib
import math
from pathlib import Path

from chemistry_combustion_thermo import R, SPECIES, TEMPERATURE_MIN, TEMPERATURE_MAX, gas_energy
from chemistry_reactor import digest
from chemistry_stefan_interface import StefanInterface

SCHEMA = 'rc8-combustion/v1'
GAS_STOICHIOMETRY = (-1.,-2.,1.,2.,0.)
ATOMS = ((1,4,0,0),(0,0,2,0),(1,0,2,0),(0,2,1,0),(0,0,0,2),(2,4,0,0),(1,0,0,0))
ATOMIC_KG_MOL = (.012011,.001008,.015999,.014007)
SOLID_SPECIES = ('synthetic_C2H4_solid','carbon_residue')
SOLID_REFERENCE_K = 500.
SOLID_FEED_CV = 45.
RESIDUE_CV = 12.


def example(fuel=.012, oxygen=.030, solid=None):
    species = SPECIES if solid is None else SPECIES+SOLID_SPECIES
    return dict(schema=SCHEMA, n=[1,1,1], chemistry={'species':[{'id':s} for s in species]},
                volume_m3=.005, initial_temperature_k=650.,
                initial_mol=[fuel,oxygen,0.,0.,.18], rate_m3_mol_s=.2,
                dt_s=.01, solid=copy.deepcopy(solid))


def bounded(value, lower, upper, name):
    if type(value) not in (int,float) or not lower<=value<=upper:
        raise ValueError(f'combustion {name} bounds')
    return value


def oxidation_delta(fuel, oxygen, rate_dt_per_volume):
    # Integrate dxi/dt = k*[CH4]*[O2]*V exactly at fixed gas volume.
    # In limiting-reactant units, dx/dt = -2*k*x*(x+gap)/V.
    limiting = min(fuel,.5*oxygen)
    gap = abs(fuel-.5*oxygen)
    scaled_time = 2.*rate_dt_per_volume
    integral = -math.expm1(-scaled_time*gap)/gap if gap>1e-100 else scaled_time
    fraction = ((limiting+gap)*integral)/(1.+limiting*integral)
    return limiting*min(1.,fraction)


class Combustion:
    def __init__(self, config):
        if set(config)!=set(example()) or config['schema']!=SCHEMA:
            raise ValueError('combustion configuration')
        solid = config['solid']
        if config['n']!=[1,1,1] or config['chemistry']!=example(solid=solid)['chemistry']:
            raise ValueError('combustion display configuration')
        self.config = copy.deepcopy(config)
        self.volume = bounded(config['volume_m3'],1e-6,10.,'volume')
        self.dt = bounded(config['dt_s'],1e-6,1.,'timestep')
        self.rate = bounded(config['rate_m3_mol_s'],0.,1000.,'reaction rate')
        self.initial_temperature = bounded(config['initial_temperature_k'],TEMPERATURE_MIN,TEMPERATURE_MAX,'temperature')
        initial = config['initial_mol']
        if not isinstance(initial,list) or len(initial)!=len(SPECIES):
            raise ValueError('combustion initial species shape')
        self.initial = tuple(bounded(n,0.,100.,'initial inventory') for n in initial)
        self.feed = self.release_rate = self.release_heat = 0.
        if solid is not None:
            if not isinstance(solid,dict) or set(solid)!={'feed_mol','release_rate_s','release_energy_j_mol'}:
                raise ValueError('combustion solid configuration')
            self.feed = bounded(solid['feed_mol'],0.,100.,'solid inventory')
            self.release_rate = bounded(solid['release_rate_s'],0.,1000.,'solid release rate')
            self.release_heat = bounded(solid['release_energy_j_mol'],0.,200000.,'solid release energy')
        self.feed_reference_energy = gas_energy((1.,0.,0.,0.,0.),SOLID_REFERENCE_K)-self.release_heat
        self.state = [0.,0.]  # Oxidation and solid conversion extents in mol.
        self.tick = 0
        self.elements = self.element_totals(self.inventory(self.state))
        self.energy = self.internal_energy(self.inventory(self.state),self.initial_temperature)
        self.engine = digest([hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                              for name in ('chemistry_combustion.py','chemistry_combustion_thermo.py')])
        self.adapter = 'one-cell-combustion'
        self.validate(self.state)

    def inventory(self, state):
        oxidation,release = state
        # Form limiting inventories directly to avoid cancellation at depletion.
        gas = [n+oxidation*nu for n,nu in zip(self.initial,GAS_STOICHIOMETRY)]
        gas[0] = (self.initial[0]+release)-oxidation
        return [*gas,self.feed-release,release]

    @staticmethod
    def element_totals(inventory):
        return [math.fsum(n*a for n,a in zip(inventory,column)) for column in zip(*ATOMS)]

    def internal_energy(self, inventory, temperature):
        feed,residue = inventory[-2:]
        rise = temperature-SOLID_REFERENCE_K
        return math.fsum((gas_energy(inventory[:5],temperature),
                          feed*(self.feed_reference_energy+SOLID_FEED_CV*rise),
                          residue*RESIDUE_CV*rise))

    def temperature(self, inventory, energy):
        low,high = TEMPERATURE_MIN,TEMPERATURE_MAX
        if not self.internal_energy(inventory,low)<=energy<=self.internal_energy(inventory,high):
            raise ValueError('combustion energy outside temperature range')
        for _ in range(52):
            mid = .5*(low+high)
            if self.internal_energy(inventory,mid)<energy:
                low = mid
            else:
                high = mid
        return .5*(low+high)

    def validate(self, state):
        if (len(state)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or v<0. for v in state)
                or (not self.rate and state[0]) or (not self.release_rate and state[1])):
            raise ValueError('combustion extent state')
        inventory = self.inventory(state)
        if min(inventory)<0.:
            raise ValueError('combustion depleted inventory')
        return self.readout(inventory,self.energy)

    def readout(self, inventory, energy):
        temperature = self.temperature(inventory,energy)
        pressure = math.fsum(inventory[:5])*R*temperature/self.volume
        if not 1e4<=pressure<=2e6:
            raise ValueError('combustion pressure outside 10 kPa to 2 MPa')
        return inventory,temperature,pressure

    def advance(self, steps):
        if type(steps) is not int or not 0<=steps<=10000 or self.tick+steps>2**53:
            raise ValueError('combustion step count')
        oxidation,release = self.state
        half_release = -math.expm1(-.5*self.release_rate*self.dt)
        combustion_time = self.rate*self.dt/self.volume
        for _ in range(steps):
            release += (self.feed-release)*half_release
            if half_release:
                self.validate([oxidation,release])
            fuel,oxygen,*_ = self.inventory([oxidation,release])
            oxidation = min(self.initial[0]+release,.5*self.initial[1],
                            oxidation+oxidation_delta(fuel,oxygen,combustion_time))
            if half_release:
                self.validate([oxidation,release])
            release += (self.feed-release)*half_release
            self.validate([oxidation,release])
        self.state = [oxidation,release]
        self.tick += steps

    def checkpoint(self):
        payload = dict(schema=SCHEMA,config=digest(self.config),adapter=self.adapter,
                       engine=self.engine,state=self.state.copy(),tick=self.tick)
        return dict(payload=payload,sha256=digest(payload))

    restore = StefanInterface.restore

    def report(self):
        inventory,temperature,pressure = self.validate(self.state)
        element_residual = [a-b for a,b in zip(self.element_totals(inventory),self.elements)]
        energy_residual = self.internal_energy(inventory,temperature)-self.energy
        solid = self.config['solid'] is not None
        displayed = inventory if solid else inventory[:5]
        total_mass = math.fsum(a*b for a,b in zip(self.element_totals(inventory),ATOMIC_KG_MOL))
        return dict(tick=self.tick,time_s=self.tick*self.dt,totals_mol=displayed,
                    concentration_mol_m3=[[v/self.volume for v in displayed]],
                    extent_mol=self.state.copy() if solid else self.state[:1],
                    thermal=dict(temperature_k=[temperature],property_id='GRI-Mech 3.0 NASA7',
                                 internal_ledger_residual_j=energy_residual),
                    combustion=dict(temperature_k=temperature,pressure_pa=pressure,
                        elements=['C','H','O','N'],element_residual_mol=element_residual,
                        mass_kg=total_mass,mass_residual_kg=math.fsum(
                            a*b for a,b in zip(element_residual,ATOMIC_KG_MOL)),
                        internal_energy_j=self.energy,energy_residual_j=energy_residual,
                        gas_mol=math.fsum(inventory[:5]),feed_remaining_mol=inventory[-2],
                        carbon_residue_mol=inventory[-1]))
