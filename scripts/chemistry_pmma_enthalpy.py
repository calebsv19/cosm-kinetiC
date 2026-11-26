"""Piecewise-linear heat capacity with conservative enthalpy conversion."""
from bisect import bisect_right
import math


class SensibleHeat:
    def __init__(self, points, reference_k):
        self.temperatures, self.capacities = zip(*points)
        if (any(not (math.isfinite(t) and t > 0. and math.isfinite(c) and c > 0.)
                for t, c in zip(self.temperatures, self.capacities, strict=True))
            or any(a >= b for a, b in zip(self.temperatures, self.temperatures[1:]))):
            raise ValueError('PMMA heat capacity needs increasing temperatures and positive values')
        self.slopes = tuple((d-c)/(b-a) for a,b,c,d in
                            zip(self.temperatures,self.temperatures[1:],
                                self.capacities,self.capacities[1:]))
        self.integral = [0.]
        for a,b,c,d in zip(self.temperatures,self.temperatures[1:],
                           self.capacities,self.capacities[1:]):
            self.integral.append(self.integral[-1]+(b-a)*.5*(c+d))
        self.reference = self.absolute_enthalpy(reference_k)

    def capacity(self, temperature):
        i = bisect_right(self.temperatures,temperature)-1
        if i < 0:
            return self.capacities[0]
        if i == len(self.slopes):
            return self.capacities[-1]
        return self.capacities[i]+self.slopes[i]*(temperature-self.temperatures[i])

    def absolute_enthalpy(self, temperature):
        i = max(0,bisect_right(self.temperatures,temperature)-1)
        dt = temperature-self.temperatures[i]
        slope = self.slopes[i] if dt > 0. and i < len(self.slopes) else 0.
        return self.integral[i]+dt*(self.capacities[i]+.5*slope*dt)

    def enthalpy(self, temperature):
        return self.absolute_enthalpy(temperature)-self.reference

    def temperature(self, enthalpy):
        absolute = enthalpy+self.reference
        i = max(0,bisect_right(self.integral,absolute)-1)
        delta = absolute-self.integral[i]
        cp = self.capacities[i]
        slope = self.slopes[i] if delta > 0. and i < len(self.slopes) else 0.
        return self.temperatures[i]+2.*delta/(cp+math.sqrt(cp*cp+2.*slope*delta))
