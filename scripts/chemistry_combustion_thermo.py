"""GRI-Mech 3.0 NASA7 ideal-gas energy data for the RC8 benchmark."""
import math

R = 8.31446261815324
TEMPERATURE_MIN = 500.
TEMPERATURE_MAX = 3500.
SPECIES = ('CH4', 'O2', 'CO2', 'H2O', 'N2')

# NASA7 a1 through a6. Entropy and reverse kinetics are outside this model.
# https://cantera.org/3.2/examples/input/gri30.html
NASA = (
    ((5.14987613,-.0136709788,4.91800599e-5,-4.84743026e-8,1.66693956e-11,-10246.6476),
     (.074851495,.0133909467,-5.73285809e-6,1.22292535e-9,-1.01815230e-13,-9468.34459)),
    ((3.78245636,-.00299673416,9.84730201e-6,-9.68129509e-9,3.24372837e-12,-1063.94356),
     (3.28253784,.00148308754,-7.57966669e-7,2.09470555e-10,-2.16717794e-14,-1088.45772)),
    ((2.35677352,.00898459677,-7.12356269e-6,2.45919022e-9,-1.43699548e-13,-48371.9697),
     (3.85746029,.00441437026,-2.21481404e-6,5.23490188e-10,-4.72084164e-14,-48759.1660)),
    ((4.19864056,-.00203643410,6.52040211e-6,-5.48797062e-9,1.77197817e-12,-30293.7267),
     (3.03399249,.00217691804,-1.64072518e-7,-9.70419870e-11,1.68200992e-14,-30004.2971)),
    ((3.298677,.0014082404,-3.9632220e-6,5.6415150e-9,-2.4448540e-12,-1020.8999),
     (2.926640,.0014879768,-5.6847600e-7,1.0097038e-10,-6.7533510e-15,-922.7977)),
)


def polynomial_energy(t, coefficients):
    a,b,c,d,e,f = coefficients
    return R*(f+t*(a-1.+t*(b/2.+t*(c/3.+t*(d/4.+t*e/5.)))))


# Match the pieces at 1000 K to eliminate rounding jumps in the tabulated fits.
JOIN = tuple(polynomial_energy(1000.,lo)-polynomial_energy(1000.,hi) for lo,hi in NASA)


def gas_energy(amounts, temperature):
    high = temperature > 1000.
    return math.fsum(n*(polynomial_energy(temperature, fits[high])+(offset if high else 0.))
                     for n,fits,offset in zip(amounts,NASA,JOIN))
