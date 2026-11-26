"""Predict held-out MaCFP PMMA nitrogen tests from a frozen calibration JSON."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

from chemistry_pmma_slab import CONVECTION, EMISSIVITY, Slab

# Leventon and De Lannoye, Table 3, DOI 10.18434/mds2-2940.
# Unknown diameters use the common 6.99 cm diameter. Unknown adhesive mass
# uses the median of the recorded masses (2.1 g), set before comparison.
SAMPLES = {
    (25,'Temp',1): (28.093,1.671,6.99,6.26),
    (25,'Temp',2): (27.750,2.389,6.98,6.15),
    (25,'Temp',3): (26.077,2.100,6.99,5.80),
    (50,'Mass',3): (26.689,1.565,6.99,5.90),
    (50,'Mass',4): (25.643,2.549,6.99,5.65),
    (50,'Mass',5): (28.113,2.176,6.99,6.20),
    (50,'Temp',1): (24.303,2.100,6.99,5.35),
    (50,'Temp',2): (25.136,2.100,6.99,5.52),
    (50,'Temp',3): (27.877,2.100,6.99,6.12),
    (50,'Temp',4): (27.499,1.876,6.98,6.10),
    (50,'Temp',5): (28.187,2.217,6.98,6.25),
}
HOLDOUT_LIMITS = {'Mass': .10, 'Temp': 35.}  # Engineering targets, not measurement uncertainty.


def observations(path, kind, initial_mass):
    with path.open(encoding='utf-8-sig',newline='') as stream:
        reader = csv.reader(stream)
        next(reader)
        next(reader)
        out = []
        for time,*raw in reader:
            samples = [float(v) for v in raw if v.strip()]
            samples = [x for x in samples if math.isfinite(x)]
            if samples:
                observed = mean(samples)
                if kind=='Mass' and observed<.05*initial_mass:
                    # The tared load cell becomes dominated by adhesive near burnout.
                    break
                out.append((float(time),observed))
        return out


def published_reactions(properties):
    """Read the two parallel first-order reactions and the inert fraction."""
    composition = properties['Composition']['Initial Mass Fraction']
    kinetics = properties['Kinetics']
    heat = properties['Thermodynamics']['Heat of Pyrolysis']['Value']
    prefactors = kinetics['Pre-exponential']
    activation = kinetics['Activation Energy']
    if (len(composition)!=3 or not math.isclose(math.fsum(composition),1.,abs_tol=1e-12)
            or any(not 0.<=x<=1. for x in composition)
            or kinetics['Reactants']!=[[1],[2]] or kinetics['Products']!=[[0],[0]]
            or kinetics['Reaction Order']!=[1,1] or kinetics['Solid Yield']!=[0,0]
            or any(len(values)!=2 or any(not math.isfinite(v) or v<=0. for v in values)
                   for values in (heat,prefactors,activation))):
        raise ValueError('expected two parallel first-order PMMA reactions plus inert material')
    return [*( (fraction,math.log(a),e,q) for fraction,a,e,q
               in zip(composition,prefactors,activation,heat)),(composition[-1],None,0.,0.)]


def run_case(directory, material, identity, cells, dt, *, reactions=None, absorption=None,
             convection=CONVECTION, heater_fraction=None, bond=None,
             pmma_conductivity=None, solid_temperature_limit=None, pmma_heat_capacity=None):
    flux,kind,replicate = identity
    mass,epoxy,diameter,thickness = SAMPLES[identity]
    source = directory/f'MaCFP-PMMA_Gasification_q{flux}_{kind}_R{replicate}.csv'
    measured = observations(source,kind,mass)
    inputs = dict(flux_kw_m2=flux,mean_flux_kw_m2={25:24.7,50:49.3}[flux],
                  pmma_kg=mass/1000.,epoxy_kg=epoxy/1000.,diameter_m=diameter/100.,
                  thickness_m=thickness/1000.,initial_k=measured[0][1] if kind=='Temp' else 293.15,
                  gas_k=298.15,wall_k=289.15)
    slab = Slab(material,inputs,cells,cells,reactions=reactions,absorption=absorption,
                convection=convection,heater_fraction=heater_fraction,bond=bond,
                pmma_conductivity=pmma_conductivity,pmma_heat_capacity=pmma_heat_capacity)
    rows = []
    bond_faces = []
    solid_temperature_coverage = []
    max_mass_residual = max_energy_residual = 0.
    for time,observed in measured:
        while slab.time<time-1e-10:
            slab.step(min(dt,time-slab.time))
        modeled = slab.report()
        max_mass_residual = max(max_mass_residual,abs(modeled['mass_residual_kg']))
        max_energy_residual = max(max_energy_residual,abs(modeled['energy_residual_j']))
        predicted = modeled['pmma_kg']*1000. if kind=='Mass' else modeled['back_temperature_k']
        rows.append([time,observed,predicted])
        if solid_temperature_limit is not None and slab.solid>0.:
            live = slab.temperature[:slab.cells]
            solid_temperature_coverage.append(
                [time,max(live),sum(t>solid_temperature_limit for t in live)/slab.cells])
        if kind=='Temp' and bond is not None:
            bond_faces.append([time,slab.report(0.)['back_temperature_k'],
                               slab.report(1.)['back_temperature_k']])
    errors = [prediction-observed for _,observed,prediction in rows]
    rmse = math.sqrt(mean(error**2 for error in errors))
    metric = rmse/mass if kind=='Mass' else rmse
    result = dict(source=source.name,sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                  inputs=inputs,rmse=rmse,normalized_rmse=metric if kind=='Mass' else None,
                  bias=mean(errors),peak_error=max(map(abs,errors)),limit_met=metric<=HOLDOUT_LIMITS[kind],
                  max_mass_residual_kg=max_mass_residual,max_energy_residual_j=max_energy_residual,
                  final_state=slab.report(),history=rows)
    if solid_temperature_coverage:
        result['solid_temperature_coverage'] = solid_temperature_coverage
    if bond_faces:
        result['bond_face_temperatures_k'] = bond_faces
    if kind=='Mass':
        result['t50_s'] = [crossing(rows,i,.5*mass) for i in (1,2)]
    return result


def crossing(rows, column, target):
    for a,b in zip(rows,rows[1:]):
        if a[column]>=target>b[column]:
            return a[0]+(b[0]-a[0])*(a[column]-target)/(a[column]-b[column])
    return None


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('calibration',type=Path)
    parser.add_argument('slab_directory',type=Path)
    parser.add_argument('--cells',type=int,default=24)
    parser.add_argument('--dt',type=float,default=.1)
    parser.add_argument('--published-properties',type=Path)
    parser.add_argument('--reactions',choices=('fitted','published'),default='fitted')
    parser.add_argument('--radiation',choices=('surface','depth'),default='surface')
    parser.add_argument('--published-cp',action='store_true',
                        help='use the published PMMA heat capacity')
    parser.add_argument('--published-emissivity',action='store_true',
                        help='use the published PMMA surface emissivity')
    args = parser.parse_args()
    if not 4<=args.cells<=192 or not 0.<args.dt<=1.:
        parser.error('use 4–192 cells per material and a positive timestep up to one second')
    frozen = args.calibration.read_bytes()
    material = json.loads(frozen)
    reactions = absorption = published_digest = None
    if args.reactions=='published' or args.radiation=='depth' or args.published_cp or args.published_emissivity:
        if args.published_properties is None:
            parser.error('the selected model options require --published-properties')
        properties = args.published_properties.read_bytes()
        published_digest = hashlib.sha256(properties).hexdigest()
        reference = json.loads(properties)
        if args.reactions=='published':
            reactions = published_reactions(reference)
        if args.radiation=='depth':
            absorption = reference['Transport']['Absorption']['Value']
            if not math.isfinite(absorption) or absorption<=0.:
                parser.error('expected a finite positive absorption coefficient')
        if args.published_cp:
            heat_capacity = reference['Thermodynamics']['Heat Capacity']
            if heat_capacity['Form']!='Single Value':
                parser.error('expected a constant PMMA heat capacity')
            material['cp_j_kg_k'] = heat_capacity['Value']
        if args.published_emissivity:
            material['emissivity'] = reference['Transport']['Emissivity']['Value']
    results = [run_case(args.slab_directory,material,key,args.cells,args.dt,
                        reactions=reactions,absorption=absorption) for key in SAMPLES]
    result = dict(calibration_sha256=hashlib.sha256(frozen).hexdigest(),cells=args.cells,
                  dt_s=args.dt,screen_limits=HOLDOUT_LIMITS,runs=results)
    if published_digest is not None:
        result.update(reactions=args.reactions,radiation=args.radiation,
                      published_sha256=published_digest,absorption_m_inv=absorption)
    if args.published_cp or args.published_emissivity:
        result.update(cp_j_kg_k=material['cp_j_kg_k'],
                      emissivity=material.get('emissivity',EMISSIVITY))
    print(json.dumps(result,indent=2))
