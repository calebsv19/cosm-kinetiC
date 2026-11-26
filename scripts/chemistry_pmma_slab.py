"""1D shrinking MaCFP PMMA slab with conservative heat and volatile ledgers."""
import math

from chemistry_pmma_calibrate import rate
from chemistry_pmma_enthalpy import SensibleHeat

SIGMA = 5.670374419e-8
PMMA_K = .20
EMISSIVITY = .90
CONVECTION = 13.5
INSULATION_K = ((533.15,.0576),(811.15,.085),(1089.15,.125),(1366.15,.183))
INSULATION_CP = ((300.,765.3),(500.,1021.1),(800.,1212.8),(900.,1171.1),(1600.,1283.4))
FLUX_RAMP = {25: (.9326,.9521,.9770,.9916,.9977,1.,1.0008),
             50: (.9401,.9598,.9831,.9946,.9987,1.,1.0004)}
RAMP_TIMES = (5.,35.,90.,150.,210.,270.,450.)


def interpolate(x, points):
    if x<=points[0][0]:
        return points[0][1]
    for (a,fa),(b,fb) in zip(points,points[1:]):
        if x<=b:
            return fa+(fb-fa)*(x-a)/(b-a)
    return points[-1][1]


def heat_solve(temperature, capacity, conductance, front_flux, front_slope, dt):
    """Backward Euler on cell temperatures, with frozen coefficients."""
    diagonal = [c/dt for c in capacity]
    rhs = [d*t for d,t in zip(diagonal,temperature)]
    diagonal[0] += front_slope
    rhs[0] += front_flux+front_slope*temperature[0]
    for i,g in enumerate(conductance):
        diagonal[i] += g
        diagonal[i+1] += g
    for i,g in enumerate(conductance):
        factor = g/diagonal[i]
        diagonal[i+1] -= g*factor
        rhs[i+1] += rhs[i]*factor
    rhs[-1] /= diagonal[-1]
    for i in range(len(conductance)-1,-1,-1):
        rhs[i] = (rhs[i]+conductance[i]*rhs[i+1])/diagonal[i]
    return rhs


def absorbed_radiation(incident, absorption, cell_width, cells):
    """Split the entering beam between the slab cells and opaque backing."""
    optical_depth = absorption*cell_width
    cell_fraction = -math.expm1(-optical_depth)
    absorbed = [incident*math.exp(-i*optical_depth)*cell_fraction for i in range(cells)]
    return [*absorbed,incident*math.exp(-cells*optical_depth)]


def surface_exchange(front, incident, emissivity, gas, wall, convection):
    slope = convection+4.*emissivity*SIGMA*front**3
    flux = emissivity*(incident+SIGMA*(wall**4-front**4))+convection*(gas-front)
    return flux,slope


def remap(mass, enthalpy):
    """Conservatively project an extensive field onto the new mass grid."""
    total = math.fsum(mass)
    width = total/len(mass)
    ends = []
    position = 0.
    for amount in mass:
        position += amount
        ends.append(position)
    out = []
    source = 0
    position = 0.
    for i in range(1,len(mass)+1):
        end = i*width if i<len(mass) else ends[-1]
        pieces = []
        while position<end:
            if ends[source]<=position:
                source += 1
                continue
            right = min(end,ends[source])
            pieces.append((right-position)*(enthalpy[source]/mass[source]))
            position = right
        out.append(math.fsum(pieces))
    # Use the same total sensible enthalpy despite floating-point rebinning.
    out[-1] += math.fsum(enthalpy)-math.fsum(out)
    return total,out


class Slab:
    """Per-unit-area finite volume model exposed to nitrogen and radiant heat.

    An experimental heater_fraction(time_s, flux_id) can supply the incident
    fraction of the case's steady heat flux at each step midpoint. An optional
    bond (density, conductivity) replaces the resistance associated with the
    adhesive surrogate at the rear without changing its mass or heat ledger.
    The optional PMMA conductivity table uses (kelvin, W/(m K)) pairs and
    holds the endpoint values outside the tabulated temperature range.
    An optional PMMA heat-capacity table uses (kelvin, J/(kg K)) pairs
    with integrated sensible enthalpy during diffusion and mass transfer.
    """

    def __init__(self, material, case, cells=24, backing_cells=24, *,
                 reactions=None, absorption=None, convection=CONVECTION, heater_fraction=None,
                 bond=None, pmma_conductivity=None, pmma_heat_capacity=None):
        if cells<4 or backing_cells<4:
            raise ValueError('PMMA grid needs at least four cells per material')
        self.material = material
        self.case = case
        self.pmma_conductivity = None
        if pmma_conductivity is not None:
            points = tuple(tuple(pair) for pair in pmma_conductivity)
            if (not points or
                any(not (math.isfinite(t) and t>0. and math.isfinite(k) and k>0.)
                    for t,k in points) or
                any(a[0]>=b[0] for a,b in zip(points,points[1:]))):
                raise ValueError('PMMA conductivity needs increasing temperatures and positive values')
            self.pmma_conductivity = points
        self.cells = cells
        self.cp = material['cp_j_kg_k']
        self.emissivity = material.get('emissivity',EMISSIVITY)
        if not math.isfinite(convection) or convection<0.:
            raise ValueError('invalid PMMA convection coefficient')
        self.convection = convection
        self.heater_fraction = heater_fraction
        if not (math.isfinite(self.cp) and self.cp>0. and 0.<self.emissivity<=1.):
            raise ValueError('invalid PMMA heat capacity or emissivity')
        self.area = math.pi*(case['diameter_m']/2.)**2
        self.initial_solid = case['pmma_kg']/self.area
        self.epoxy = case['epoxy_kg']/self.area
        self.density = self.initial_solid/case['thickness_m']
        self.solid = self.initial_solid+self.epoxy
        self.bond_fraction = self.epoxy/self.solid
        self.bond_resistivity = None
        if bond is not None:
            density, conductivity = bond
            if not all(math.isfinite(value) and value>0. for value in bond):
                raise ValueError('bond density and conductivity must be positive and finite')
            self.bond_resistivity = self.density/(density*conductivity)
        self.reactions = reactions
        self.absorption = absorption
        self.components = None
        if reactions is not None:
            # One row per pool, including the nonreacting fraction.
            self.components = [[self.solid*fraction/cells]*cells
                               for fraction,_,_,_ in reactions]
        # Use the published equivalent-PMMA treatment of the supplemental epoxy.
        self.temperature = [case['initial_k']]*(cells+backing_cells+1)
        self.back_dx = .02852/backing_cells
        self.back_mass = 256.*self.back_dx
        self.back_energy = 0.
        self.volatile = 0.
        self.volatile_heat = 0.
        self.numerical_tail_mass = 0.
        self.numerical_tail_energy = 0.
        self.surface_energy = 0.
        self.solid_energy = 0.
        self.time = 0.
        self.reference = case['initial_k']
        self.heat_curve = (None if pmma_heat_capacity is None else
                           SensibleHeat(pmma_heat_capacity,self.reference))

    def solid_k(self, temperature):
        points = self.pmma_conductivity
        if points is None:
            return PMMA_K
        if temperature >= points[-1][0]:
            return points[-1][1]
        return interpolate(temperature,points)

    def rear_path_resistance(self, near, far, bond_depth, pmma_k):
        adhesive = max(0.,min(far,bond_depth)-near)
        return (far-near-adhesive)/pmma_k+adhesive*self.bond_resistivity

    def bond_temperature(self, fraction):
        """Interpolate through the rear adhesive from its backing-side face."""
        dx = self.solid/(self.cells*self.density)
        depth = dx*self.cells*self.bond_fraction
        position = fraction*depth
        index = min(self.cells-1,max(0,math.floor(self.cells-.5-position/dx)))
        far = (self.cells-index-.5)*dx
        near = max(0.,far-dx)
        left,right = self.temperature[index:index+2]
        r_left = self.rear_path_resistance(position,far,depth,self.solid_k(left))
        r_right = self.rear_path_resistance(near,position,depth,self.solid_k(right))
        if index == self.cells-1:
            r_right += .5*self.back_dx/interpolate(right,INSULATION_K)
        return (left*r_right+right*r_left)/(r_left+r_right)

    def step(self,dt):
        live = self.cells if self.solid>0. else 0
        start = self.temperature
        mass = self.solid/self.cells
        dx = mass/self.density
        cp_back = [interpolate(t,INSULATION_CP) for t in start[live:-1]]
        widths = [dx]*live+[self.back_dx]*len(cp_back)+[.00635]
        solid_k = ([PMMA_K]*live if self.pmma_conductivity is None else
                   [self.solid_k(t) for t in start[:live]])
        conductivity = solid_k+[interpolate(t,INSULATION_K) for t in start[live:-1]]+[100.]
        curve = self.heat_curve
        solid_capacity = ([mass*self.cp]*live if curve is None else
                          [mass*curve.capacity(t) for t in start[:live]])
        solid_enthalpy = ([curve.enthalpy(t) for t in start[:live]]
                          if curve is not None else None)
        capacity = solid_capacity+[self.back_mass*c for c in cp_back]+[2700.*.00635*890.]
        conductance = [2./(widths[i]/conductivity[i]+widths[i+1]/conductivity[i+1])
                       for i in range(len(start)-1)]
        if live and self.bond_resistivity is not None:
            depth = dx*live*self.bond_fraction
            for i in range(live-1,-1,-1):
                far = (live-i-.5)*dx
                near = max(0.,far-dx)
                if near >= depth:
                    break
                if self.pmma_conductivity is None:
                    resistance = self.rear_path_resistance(near,far,depth,PMMA_K)
                else:
                    face = far-.5*dx
                    resistance = self.rear_path_resistance(face,far,depth,solid_k[i])
                    if i < live-1:
                        resistance += self.rear_path_resistance(near,face,depth,solid_k[i+1])
                if i == live-1:
                    resistance += .5*self.back_dx/conductivity[live]
                conductance[i] = 1./resistance
        flux_id = self.case['flux_kw_m2']
        midpoint = self.time+.5*dt
        if self.heater_fraction is None:
            fraction = interpolate(midpoint,tuple(zip(RAMP_TIMES,FLUX_RAMP[flux_id])))
        else:
            fraction = self.heater_fraction(midpoint,flux_id)
            if not math.isfinite(fraction) or fraction<0.:
                raise ValueError('invalid incident heater flux fraction')
        incident = 1000.*self.case['mean_flux_kw_m2']*fraction
        front = start[0]
        emissivity = self.emissivity if live else .92
        flux,slope = surface_exchange(front,incident,emissivity,self.case['gas_k'],
                                      self.case['wall_k'],self.convection)
        deposited = 0.
        if live and self.absorption is not None:
            # Keep convection and thermal emission at the surface, moving
            # only the incident heater beam into the solid.
            incident *= emissivity
            flux -= incident
            sources = absorbed_radiation(incident,self.absorption,dx,live)
            deposited = math.fsum(sources)
            if curve is None:
                start = [t+dt*q/c for t,q,c in zip(start,sources,capacity)]+start[live+1:]
            else:
                solid_enthalpy = [h+dt*q/mass for h,q in zip(solid_enthalpy,sources)]
                start = ([curve.temperature(h) for h in solid_enthalpy]+
                         [start[live]+dt*sources[-1]/capacity[live]]+start[live+1:])
                solid_capacity = [mass*curve.capacity(t) for t in start[:live]]
                capacity[:live] = solid_capacity
        resistance = .5*widths[0]/conductivity[0]
        factor = 1./(1.+resistance*slope)
        front_slope = slope*factor
        front_flux = flux*factor-front_slope*(start[0]-front)
        warmed = heat_solve(start,capacity,conductance,front_flux,front_slope,dt)
        self.surface_energy += dt*(deposited+front_flux-front_slope*(warmed[0]-start[0]))
        self.back_energy += math.fsum(c*(new-old) for c,new,old in
                                      zip(capacity[live:],warmed[live:],self.temperature[live:]))
        if live:
            if curve is not None:
                solid_enthalpy = [h+c/mass*(end-begin) for h,c,begin,end in
                                  zip(solid_enthalpy,solid_capacity,start,warmed)]
                warmed[:live] = [curve.temperature(h) for h in solid_enthalpy]
            remaining,enthalpy = self.decompose(warmed[:live],mass,dt,solid_enthalpy)
            # The late tail becomes numerically very thin. Continue resolving
            # it until one part in 10,000 of the initial layer remains.
            self.solid = math.fsum(remaining)
            self.solid_energy = math.fsum(enthalpy)
            if self.solid<1e-4*(self.initial_solid+self.epoxy):
                self.numerical_tail_mass = self.solid
                self.numerical_tail_energy = self.solid_energy
                self.solid = self.solid_energy = 0.
                self.temperature = warmed[live:]
            else:
                self.solid,mapped = remap(remaining,enthalpy)
                if self.components is not None:
                    self.components = [remap(remaining,pool)[1] for pool in self.components]
                new_capacity = self.solid*self.cp/self.cells
                if curve is None:
                    self.temperature = [self.reference+e/new_capacity for e in mapped]+warmed[live:]
                else:
                    specific_mass = self.solid/self.cells
                    self.temperature = [curve.temperature(e/specific_mass) for e in mapped]+warmed[live:]
        else:
            self.temperature = warmed
        if not all(200.<t<1800. and math.isfinite(t) for t in self.temperature):
            raise ValueError('PMMA slab temperature outside admitted range')
        self.time += dt

    def decompose(self, temperatures, mass, dt, sensible_enthalpy=None):
        remaining,enthalpy = [],[]
        for i,t in enumerate(temperatures):
            sensible = (self.cp*(t-self.reference) if sensible_enthalpy is None
                        else sensible_enthalpy[i])
            available = max(0.,mass*sensible)
            if self.components is None:
                heat = self.material['heat_j_kg']
                requested = mass*(-math.expm1(-dt*rate(t,self.material['log_prefactor'],
                                                       self.material['activation_j_mol'])))
                released = min(requested,available/(heat+max(0.,sensible)))
                reaction_heat = released*heat
                remaining.append(mass-released)
            else:
                requested = [self.components[j][i]*(-math.expm1(-dt*rate(t,log_a,activation)))
                             if log_a is not None else 0.
                             for j,(_,log_a,activation,_) in enumerate(self.reactions)]
                demand = math.fsum(amount*(heat+max(0.,sensible)) for amount,(*_,heat)
                                   in zip(requested,self.reactions))
                scale = min(1.,available/demand) if demand else 1.
                transfers = [amount*scale for amount in requested]
                released = math.fsum(transfers)
                reaction_heat = math.fsum(amount*reaction[3] for amount,reaction
                                          in zip(transfers,self.reactions))
                for pool,amount in zip(self.components,transfers):
                    pool[i] -= amount
                remaining.append(math.fsum(pool[i] for pool in self.components))
            enthalpy.append(remaining[-1]*sensible-reaction_heat)
            self.volatile += released
            self.volatile_heat += reaction_heat+released*sensible
        return remaining,enthalpy

    def report(self, bond_position=.5):
        back = self.temperature[0]
        if self.solid>0. and self.bond_resistivity is not None:
            back = self.bond_temperature(bond_position)
        elif self.solid>0.:
            left,right = self.temperature[self.cells-1:self.cells+1]
            r_left = .5*self.solid/(self.cells*self.density*self.solid_k(left))
            r_right = .5*self.back_dx/interpolate(right,INSULATION_K)
            back = (left*r_right+right*r_left)/(r_left+r_right)
        return dict(time_s=self.time,numerical_tail_kg=self.numerical_tail_mass*self.area,pmma_kg=max(0.,self.solid-self.epoxy)*self.area,
                    back_temperature_k=back,volatile_kg=self.volatile*self.area,
                    mass_residual_kg=(self.solid+self.volatile+self.numerical_tail_mass-
                                      self.initial_solid-self.epoxy)*self.area,
                    energy_residual_j=(self.solid_energy+self.back_energy+self.volatile_heat-
                                       self.surface_energy+self.numerical_tail_energy)*self.area)
