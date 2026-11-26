"""Fit one first-order MaCFP PMMA reaction using only FSRI nitrogen tests."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

GAS_CONSTANT = 8.31446261815324
SPECIFIC_HEAT = 2200.  # Published MaCFP NIST property set, J/kg/K.
FIT_RATES = (10, 30)
HOLDOUT_RATE = 20


def read_trace(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream)
        next(reader)
        next(reader)
        return [tuple(float(x) for x in row) for row in reader if row and all(row)]


def rate(temperature, log_prefactor, activation):
    return math.exp(log_prefactor-activation/(GAS_CONSTANT*temperature))


def load_runs(directory, heating_rate):
    runs = []
    for repeat in (1, 2, 3):
        suffix = f'N2_{heating_rate}K_{repeat}.csv'
        tga = directory/f'FSRI_TGA_{suffix}'
        dsc = directory/f'FSRI_DSC_{suffix}'
        trace = read_trace(tga)
        initial = mean(m for _,t,m in trace if 350.<=t<=375.)
        runs.append((tga,dsc,[(time,t,m/initial) for time,t,m in trace]))
    return runs


def mass_curve(trace, log_prefactor, activation):
    time0, temperature0, _ = trace[0]
    previous_rate = rate(temperature0,log_prefactor,activation)
    dose = 0.
    yield 1.
    for time, temperature, _ in trace[1:]:
        current_rate = rate(temperature,log_prefactor,activation)
        dose += .5*(previous_rate+current_rate)*(time-time0)
        yield math.exp(-dose)
        time0,previous_rate = time,current_rate


def mse(trace, log_prefactor, activation):
    return mean((prediction-mass)**2 for prediction,(_,t,mass) in
                zip(mass_curve(trace,log_prefactor,activation),trace) if 450.<=t<=740.)


def fit_parameters(traces):
    # Parameterize rate at 650 K to reduce Arrhenius parameter correlation.
    def objective(log_rate, energy_kj):
        activation = energy_kj*1000.
        log_a = log_rate+activation/(GAS_CONSTANT*650.)
        return mean(mse(tr,log_a,activation) for tr in traces)

    center = (-4.,190.)
    for dk,de in ((.5,20.),(.1,4.),(.025,1.),(.005,.2),(.001,.04)):
        center = min(((center[0]+i*dk,center[1]+j*de)
                      for i in range(-5,6) for j in range(-5,6)
                      if 80.<=center[1]+j*de<=350.),key=lambda point:objective(*point))
    log_rate,energy_kj = center
    energy = energy_kj*1000.
    return log_rate+energy/(GAS_CONSTANT*650.),energy


def reaction_heat(trace, dsc):
    # Files are paired samples with the same time/temperature grid. Subtract
    # the measured exhausted-sample baseline and the remaining solid's Cp*dT.
    # The residual is apparent gasification heat, measured per mass converted.
    data = read_trace(dsc)
    if len(trace)!=len(data) or any(abs(a-b)>1e-7 or abs(t-u)>1e-7
                                    for (a,t,_),(b,u,_) in zip(trace,data)):
        raise ValueError(f'unpaired DSC/TGA samples: {dsc}')
    baseline = mean(q for _,t,q in data if 755.<=t<=795.)
    paired = [(a,t,max(0.,m),1000.*(q-baseline))
              for (a,t,m),(_,_,q) in zip(trace,data) if 485.<=t<=780.]
    energy = math.fsum(.5*((q1+q0)*(t1-t0)-SPECIFIC_HEAT*(m1+m0)*(k1-k0))
                       for (t0,k0,m0,q0),(t1,k1,m1,q1) in zip(paired,paired[1:]))
    return energy/(paired[0][2]-paired[-1][2])


def calibrate(directory):
    training = [run for speed in FIT_RATES for run in load_runs(directory,speed)]
    held_out = load_runs(directory,HOLDOUT_RATE)
    log_a,activation = fit_parameters([trace for _,_,trace in training])
    training_files = {tga for tga,_,_ in training}
    results = []
    for tga,dsc,trace in training+held_out:
        train = tga in training_files
        results.append(dict(file=tga.name, role='fit' if train else 'holdout',
            tga_sha256=hashlib.sha256(tga.read_bytes()).hexdigest(),
            dsc_sha256=hashlib.sha256(dsc.read_bytes()).hexdigest() if train else None,
            mass_fraction_rmse=math.sqrt(mse(trace,log_a,activation)),
            apparent_heat_j_kg=reaction_heat(trace,dsc) if train else None,
            terminal_mass_fraction=mean(m for _,t,m in trace if 780.<=t<=800.)))
    return dict(log_prefactor=log_a, activation_j_mol=activation,
                heat_j_kg=mean(r['apparent_heat_j_kg'] for r in results if r['role']=='fit'),
                cp_j_kg_k=SPECIFIC_HEAT, runs=results)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fsri_directory',type=Path)
    args = parser.parse_args()
    print(json.dumps(calibrate(args.fsri_directory),indent=2))
