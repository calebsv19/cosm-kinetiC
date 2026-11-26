"""Capture a single parcel into a film beneath a resolved moist gas layer."""
import copy
import hashlib
import math
from pathlib import Path

from chemistry_droplet_carrier import AIR_MOLAR_MASS
from chemistry_film_capture import FilmCapture, SCHEMA as BASE_SCHEMA
from chemistry_reactor import digest
from chemistry_resolved_gas import ResolvedGas
from chemistry_stefan_interface import MOLAR_MASS, StefanInterface
from chemistry_wall_film import example as film_example

SCHEMA = 'rc7-resolved-film-capture/v1'


def example():
    film = film_example(8)
    height = 60e-6
    film.update(width_m=2e-5, deposit=dict(cell=4,mass_kg=0.,total_energy_j=0.))
    film['carrier'].update(length_m=.001,area_m2=film['width_m']*height,dt_s=14e-9)
    return dict(schema=SCHEMA, film=film, n=film['n'], chemistry=film['chemistry'],
                droplet=dict(position_m=.0005625,velocity_m_s=.01,radius_m=4e-6,
                             temperature_k=301.15,count=1),
                center_height_m=18e-6,approach_speed_m_s=.08,
                gas_height_m=height, layers=4)


class ResolvedFilmCapture(FilmCapture):
    def __init__(self, library, config):
        if set(config)!=set(example()) or config['schema']!=SCHEMA:
            raise ValueError('resolved film capture configuration')
        layers,height = config['layers'],config['gas_height_m']
        if (type(layers) is not int or not 4<=layers<=32 or type(height) not in (int,float)
                or not 50e-6<=height<=1e-3):
            raise ValueError('resolved film gas mesh bounds')
        base = dict(config, schema=BASE_SCHEMA)
        del base['layers'],base['gas_height_m']
        prior = FilmCapture(library,base)
        self.__dict__.update(prior.__dict__)
        self.config = copy.deepcopy(config)
        self.adapter = digest([prior.adapter,*[hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ('chemistry_resolved_film_capture.py','chemistry_resolved_gas.py')]])
        heights = self.film.fields(self.film.state)[0]
        self.floor = heights[0]
        if (any(h!=self.floor for h in heights) or
                not math.isclose(self.film.gas.area,self.film.width*height,rel_tol=1e-12)):
            raise ValueError('resolved film requires a flat start and matching gas and film width')
        self.mesh = ResolvedGas(self.film.cells,layers,self.film.dx,height,
                                self.film.gas.volume/layers,self.film.gas.latent,self.dt)
        self.normal_specific_ke = 0.
        self.mesh_start = self.film_end+6
        self.normal = self.mesh_start+5*self.film.cells*layers
        cells = []
        for _ in range(layers):
            for i in range(0,self.gas_end,4):
                dry,vapor,px,e = prior.state[i:i+4]
                cells.extend([dry/layers,vapor/layers,px/layers,0.,e/layers])
        # The legacy carrier prefix stores the bottom-row projection used by
        # the film and impact geometry. The resolved cells own gas inventory.
        self.state = [*prior.state[:-6],*cells,-self.initial_drop_mass*self.speed,0.,0.,0.,0.,*prior.state[-6:]]
        self.state[:self.gas_end] = self.bottom_projection(self.gas_cells(self.state))
        self.baseline = self.totals(self.state)
        self.initial_normal = self.normal_total(self.state)
        self.validate(self.state)

    def gas_cells(self,state):
        return [state[i:i+5] for i in range(self.mesh_start,self.normal,5)]

    def bottom_projection(self,cells):
        projected = []
        for dry,vapor,px,pz,e in cells[:self.film.cells]:
            kinetic = .5*pz*pz/(dry+vapor)
            projected.extend(self.mesh.layers*q for q in (dry,vapor,px,e-kinetic))
        return projected

    def parcel_stencil(self,x,z):
        # Linear interpolation in height with a one-sided boundary stencil.
        layer = min(self.mesh.layers-1.,max(0.,(z-self.floor)/self.mesh.dz-.5))
        lower = min(int(layer),self.mesh.layers-2)
        upper_weight = layer-lower
        return [(i+j*self.film.cells,wx*wz) for i,wx in self.flight.stencil(x)
                for j,wz in ((lower,1.-upper_weight),(lower+1,upper_weight))]

    def parcel_exchange(self,state,fields,gas_rates):
        mass,px,energy,x,evap,cond = state[self.film_end:self.mesh_start]
        pz = state[self.normal]
        u,w = px/mass,pz/mass
        thermal = energy-.5*px*u
        exchange = copy.copy(self.flight.exchange)
        radius = self.flight.particle([*state[:self.gas_end],mass,px,energy,x,evap,cond],0)[4]
        stencil = self.parcel_stencil(x,state[-6])
        density,ug,wg,t,p,y = (math.fsum(fields[i][k]*weight for i,weight in stencil) for k in range(6))
        exchange.gas_density,exchange.ambient,exchange.pressure,exchange.y_outer = density,t,p,y
        slip = math.hypot(ug-u,wg-w)
        viscosity = self.flight.viscosity
        beta = 6.*math.pi*viscosity*radius
        if (max(2*radius*density*slip/viscosity,2*radius*slip/exchange.config['diffusivity_m2_s'],
                2*radius*density*1010.*slip/exchange.config['conductivity_w_m_k'])>.1 or
                self.dt*beta/mass>.25):
            raise ValueError('resolved film parcel drag or transport bound')
        dm,du,evaporated,condensed,*_ = exchange.derivative([mass,thermal,0.,0.,0.,0.,0.])
        fx,fz = beta*(ug-u),beta*(wg-w)
        dpx,dpz = fx+u*dm,fz+w*dm
        de = du+u*fx+.5*u*u*dm
        normal_de = w*fz+.5*w*w*dm
        for i,weight in stencil:
            gas_rates[i][1] -= weight*dm
            gas_rates[i][2] -= weight*dpx
            gas_rates[i][3] -= weight*dpz
            gas_rates[i][4] -= weight*(de+normal_de)
        return [dm,dpx,de,u,evaporated,condensed],dpz,w,-dpz

    def derivative(self,state):
        cells = self.gas_cells(state)
        fields = [self.mesh.fields(cell) for cell in cells]
        gas_rates,bottom,top = self.mesh.rates(cells,fields)
        projection = self.bottom_projection(cells)
        film_rate = self.film.derivative([*projection,*state[self.gas_end:self.film_end]])
        periodic = self.film.gas.derivative(projection)
        for i in range(self.film.cells):
            gas_rates[i][1] += film_rate[4*i+1]-periodic[4*i+1]
            gas_rates[i][4] += film_rate[4*i+3]-periodic[4*i+3]
        parcel,pz,w,exchange = [0.]*6,0.,0.,0.
        if state[-5]==0.:
            parcel,pz,w,exchange = self.parcel_exchange(state,fields,gas_rates)
        # The prefix is rebuilt after each integration from conserved cells.
        return [*([0.]*self.gas_end),*film_rate[self.gas_end:],*parcel,
                *(q for row in gas_rates for q in row),pz,0.,bottom,top,exchange,
                w,0.,0.,0.,0.,0.]

    def integrate(self,state,dt):
        result = super().integrate(state,dt)
        result[:self.gas_end] = self.bottom_projection(self.gas_cells(result))
        return result

    def capture(self,state,time):
        state = state.copy()
        pz = state[self.normal]
        state[self.film_end+2] += .5*pz*pz/state[self.film_end]
        state[self.normal:self.normal+2] = [0.,pz]
        return super().capture(state,time)

    def totals(self,state):
        mass,px,energy = state[self.film_end:self.film_end+3]
        dry,vapor,gas_px,_,gas_energy = (math.fsum(v) for v in zip(*self.gas_cells(state)))
        drop_ke = .5*state[self.normal]**2/mass if mass else 0.
        return (dry,math.fsum([vapor,mass,*state[self.gas_end:self.gas_end+self.film.cells]]),
                math.fsum((gas_px,px,state[-2])),
                math.fsum([gas_energy,energy,drop_ke,*state[self.gas_end+self.film.cells:self.film_end-3]]))

    def normal_total(self,state):
        return math.fsum([*(cell[3] for cell in self.gas_cells(state)),*state[self.normal:self.normal+4]])

    def validate(self,state):
        if len(state)!=self.normal+11 or not all(math.isfinite(v) for v in state):
            raise ValueError('resolved film state shape or value')
        time,captured,_,_,evap_at_impact = state[-5:]
        mass,px,energy,_,evap,cond = state[self.film_end:self.mesh_start]
        pz,impact = state[self.normal:self.normal+2]
        if (min(time,captured,evap,cond,evap_at_impact)<0. or
                (time==0. and (any(state[-4:]) or impact or self.clearance(state)<=0. or
                               state[-6]+self.flight.particle(self.flight_state(state),0)[4]>=self.floor+self.config['gas_height_m'])) or
                (time>0. and (captured<=0. or any((mass,px,pz,energy)) or evap_at_impact>state[self.film_end-3]))):
            raise ValueError('resolved film impact state')
        if state[:self.gas_end]!=self.bottom_projection(self.gas_cells(state)):
            raise ValueError('resolved film bottom projection')
        heights = self.film.fields(state[:self.film_end])[0]
        if max(abs(h-self.floor) for h in heights)>.1*self.mesh.dz:
            raise ValueError('resolved film fixed gas boundary excursion')
        self.derivative(state)
        parcel_error = math.fsum((mass,captured,evap,-cond,-self.initial_drop_mass))
        film_error = self.film.phase_residual(state[:self.film_end])-captured
        if (abs(parcel_error)>2e-10*self.initial_drop_mass or
                abs(film_error)>2e-10*self.film.initial_film_mass or
                abs(self.normal_total(state)-self.initial_normal)>1e-23 or
                any(abs(r)>2e-10*max(abs(b),f) for r,b,f in zip(
                    self.residuals(state),self.baseline,(1e-18,1e-18,1e-16,1e-12)))):
            raise ValueError('resolved film conservation ledger')

    def checkpoint(self):
        payload = super().checkpoint()['payload']
        payload['schema'] = SCHEMA
        return dict(payload=payload,sha256=digest(payload))

    def restore(self,packet):
        payload = packet['payload']
        tick = payload['tick']
        if type(tick) is int and len(payload['state'])==len(self.state) and payload['state'][-5]>tick*self.dt:
            raise ValueError('resolved film impact after checkpoint')
        StefanInterface.restore(self,packet)

    def report(self):
        report = super().report()
        state = self.state
        gas = self.gas_cells(state)
        fields = [self.mesh.fields(c) for c in gas]
        pz,impact,bottom,top,exchange = state[self.normal:self.normal+5]
        mass = state[self.film_end]
        report['wall_film']['gas_vapor_kg'] = math.fsum(c[1] for c in gas)
        del report['wall_film']['gas_momentum_residual_kg_m_s']
        report['resolved_gas'] = dict(layers=self.mesh.layers, dz_m=self.mesh.dz,
            pressure_pa=[f[4] for f in fields],normal_velocity_m_s=[f[2] for f in fields],
            bottom_pressure_pa=[self.mesh.wall_pressure(f,-1.) for f in fields[:self.film.cells]],
            top_pressure_pa=[self.mesh.wall_pressure(f,1.) for f in fields[-self.film.cells:]],
            droplet_normal_velocity_m_s=pz/mass if mass else None,
            bottom_pressure_impulse_kg_m_s=bottom,top_pressure_impulse_kg_m_s=top,
            droplet_impact_impulse_kg_m_s=impact,parcel_impulse_into_gas_kg_m_s=exchange,
            normal_momentum_residual_kg_m_s=self.normal_total(state)-self.initial_normal,
            gas_normal_exchange_residual_kg_m_s=math.fsum([*(c[3] for c in gas),bottom,top,-exchange]))
        return report
