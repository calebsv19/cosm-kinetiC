"""Finite-volume moist Euler gas, periodic along the film and sealed in height."""
import math

from chemistry_droplet_carrier import AIR_CV, AIR_R
from chemistry_stefan_interface import CV, R, REFERENCE_K

REFERENCE_PRESSURE = 101325.


class ResolvedGas:
    def __init__(self, nx, layers, dx, height, volume, latent, dt):
        self.nx = nx
        self.layers = layers
        self.dx = dx
        self.dz = height/layers
        self.volume = volume
        self.latent = latent
        self.dt = dt

    def fields(self, cell):
        dry,vapor,px,pz,energy = cell
        if dry <= 0. or vapor < 0.:
            raise ValueError('resolved gas inventory')
        mass = dry+vapor
        u,w = px/mass,pz/mass
        capacity = dry*AIR_CV+vapor*CV
        gas_constant = dry*AIR_R+vapor*R
        t = REFERENCE_K+(energy-self.latent*vapor-.5*(px*u+pz*w))/capacity
        pressure = gas_constant*t/self.volume
        if not (283.15 <= t <= 323.15 and 70000. <= pressure <= 120000. and
                max(abs(u),abs(w)) <= 2.):
            raise ValueError('resolved gas state bounds')
        sound = math.sqrt((1.+gas_constant/capacity)*pressure*self.volume/mass)
        return mass/self.volume,u,w,t,pressure,vapor/mass,sound

    def face(self, left, right, a, b, axis, spacing):
        ul,ur = a[axis],b[axis]
        wave = max(abs(ul)+a[-1],abs(ur)+b[-1])
        flux = [.5*(l*ul+r*ur-wave*(r-l))/spacing for l,r in zip(left,right)]
        flux[axis+1] += .5*(a[4]+b[4]-2.*REFERENCE_PRESSURE)*self.volume/spacing
        flux[4] += .5*(a[4]*ul+b[4]*ur)*self.volume/spacing
        return flux

    def wall_pressure(self, field, side):
        # Mirror normal velocity in the Rusanov flux. Other wall fluxes vanish.
        rho,_,normal,_,pressure,_,sound = field
        return pressure+rho*normal**2+side*rho*(abs(normal)+sound)*normal

    def rates(self, cells, fields):
        if self.dt*max((abs(u)+c)/self.dx+(abs(w)+c)/self.dz
                       for _,u,w,_,_,_,c in fields) > .4:
            raise ValueError('resolved gas acoustic timestep bound')
        rates = [[0.]*5 for _ in cells]
        for i,left in enumerate(cells):
            j = i+1 if (i+1)%self.nx else i+1-self.nx
            for k,flux in enumerate(self.face(left,cells[j],fields[i],fields[j],1,self.dx)):
                rates[i][k] -= flux
                rates[j][k] += flux
            j = i+self.nx
            if j < len(cells):
                for k,flux in enumerate(self.face(left,cells[j],fields[i],fields[j],2,self.dz)):
                    rates[i][k] -= flux
                    rates[j][k] += flux
        bottom = [self.wall_pressure(f,-1.) for f in fields[:self.nx]]
        top = [self.wall_pressure(f,1.) for f in fields[-self.nx:]]
        area = self.volume/self.dz
        bottom_force = [(p-REFERENCE_PRESSURE)*area for p in bottom]
        top_force = [(p-REFERENCE_PRESSURE)*area for p in top]
        for i,(low,high) in enumerate(zip(bottom_force,top_force)):
            rates[i][3] += low
            rates[i-len(top)][3] -= high
        return rates,-math.fsum(bottom_force),math.fsum(top_force)
