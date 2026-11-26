"""RC8 benchmark species on PhysicsSim's periodic native mixture flow."""
import copy
import ctypes as C
import hashlib
import math
from pathlib import Path

from chemistry_combustion import ATOMS, ATOMIC_KG_MOL, GAS_STOICHIOMETRY, bounded, oxidation_delta
from chemistry_combustion_thermo import NASA, R, SPECIES, gas_energy
from chemistry_reactor import digest

SCHEMA = "rc8-solved-flow/v1"
MASS = tuple(math.fsum(a * m for a, m in zip(atoms, ATOMIC_KG_MOL)) for atoms in ATOMS[:5])
WIDTH = 10
Doubles = C.POINTER(C.c_double)


class Caloric(C.Structure):
    _fields_ = [("active", C.c_bool), ("gas_constant", C.c_double),
                ("coefficients", (C.c_double * 6) * 3)]


class Thermo(C.Structure):
    _fields_ = [("pure", Caloric * 5), ("formation", C.c_double * 5)]


class Grid(C.Structure):
    _fields_ = [("n", C.c_int * 3), ("count", C.c_int),
                ("length", C.c_double * 3), ("h", C.c_double * 3),
                ("volume", C.c_double), ("area", C.c_double * 3)]


class Mixture(C.Structure):
    _fields_ = [("grid", Grid), ("thermo", Thermo), ("diffusion", C.c_double),
                ("conductivity", C.c_double), ("state", Doubles), ("candidate", Doubles)]


def thermo_model():
    """Map RC8 molar NASA7 to the native mass-based caloric coefficients."""
    thermo = Thermo()
    anchor = 298.15
    for i, (mass, fits) in enumerate(zip(MASS, NASA)):
        pure = thermo.pure[i]
        pure.active = True
        pure.gas_constant = R / mass
        for band in range(3):
            for k in range(5):
                pure.coefficients[band][k] = pure.gas_constant * fits[band == 2][k]
        # The native caloric owner integrates Cp from the anchor. Add the
        # entire RC8 enthalpy at that anchor, including its formation offset.
        unit = [float(i == j) for j in range(5)]
        thermo.formation[i] = (gas_energy(unit, anchor) + R * anchor) / mass
    return thermo


class Engine:
    def __init__(self, library):
        path = Path(library).resolve()
        self.sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        self.lib = C.CDLL(str(path))
        self.thermo = thermo_model()
        self.init = self.lib.cfd_mixture3d_init
        self.init.argtypes = [C.POINTER(Mixture), C.POINTER(C.c_int), Doubles,
                             C.c_double, C.c_double]
        self.init.restype = C.c_bool
        self.destroy = self.lib.cfd_mixture3d_destroy
        self.destroy.argtypes = [C.POINTER(Mixture)]
        self.destroy.restype = None
        self.step = self.lib.cfd_mixture3d_step
        self.step.argtypes = [C.POINTER(Mixture), Doubles, C.c_double]
        self.step.restype = C.c_bool
        self.primitive = self.lib.cfd_mixture_primitive
        self.primitive.argtypes = [C.POINTER(Thermo), Doubles, Doubles, Doubles, Doubles, Doubles]
        self.primitive.restype = C.c_bool
        self.flux = self.lib.cfd_mixture_flux
        self.flux.argtypes = [C.POINTER(Thermo), Doubles, Doubles, C.c_int, C.c_double,
                              C.c_double, C.c_double, Doubles, Doubles, Doubles]
        self.flux.restype = C.c_bool

    def fields(self, row):
        t, p, c, cv = (C.c_double() for _ in range(4))
        if not self.primitive(C.byref(self.thermo), (C.c_double * WIDTH)(*row),
                              C.byref(t), C.byref(p), C.byref(c), C.byref(cv)):
            raise ValueError("solved flow mixture state refused")
        if not 500 <= t.value <= 1500 or not 1e4 <= p.value <= 2e6:
            raise ValueError("solved flow temperature or pressure outside the benchmark range")
        return t.value, p.value, c.value

    def face(self, left, right, diffusion, spacing):
        flux, diffusive = ((C.c_double * WIDTH)() for _ in range(2))
        speed = C.c_double()
        if not self.flux(C.byref(self.thermo), (C.c_double * WIDTH)(*left),
                         (C.c_double * WIDTH)(*right), 0, diffusion, 0., spacing,
                         flux, diffusive, C.byref(speed)):
            raise ValueError("solved flow face refused")
        return list(flux), list(diffusive)


def conserved(mole_fractions, pressure, temperature, velocity):
    moles = [x * (pressure / (R * temperature)) for x in mole_fractions]
    partial = [n * mass for n, mass in zip(moles, MASS)]
    rho = math.fsum(partial)
    energy = gas_energy(moles, temperature) + .5 * rho * math.fsum(v * v for v in velocity)
    return [rho, *(rho * v for v in velocity), energy, *partial]


def example(nx=16, dt=2e-6, diffusion=.04):
    """An initially resting, separated, periodic gas benchmark."""
    initial = []
    for i in range(nx):
        fuel, oxygen = (.035, 0.) if i < nx // 2 else (0., .08)
        pressure = 101325. * (1 + .002 * math.cos(2 * math.pi * (i + .5) / nx))
        initial.append(dict(fractions=[fuel, oxygen, 0., 0., 1 - fuel - oxygen],
                            pressure_pa=pressure, temperature_k=650.))
    return dict(schema=SCHEMA, n=[nx, 4, 4], length_m=[.08, .16, .16],
                diffusion_m2_s=diffusion, dt_s=dt, rate_m3_mol_s=0.,
                chemistry={"species": [{"id": name} for name in SPECIES]}, initial_x=initial)


class SolvedFlow:
    def __init__(self, library, config):
        if set(config) != set(example()) or config["schema"] != SCHEMA:
            raise ValueError("solved flow configuration")
        self.config = copy.deepcopy(config)
        nx, ny, nz = config["n"]
        if any(type(n) is not int for n in (nx, ny, nz)) or not 4 <= nx <= 64 or (ny, nz) != (4, 4):
            raise ValueError("solved flow supports a bounded axial grid with 4 × 4 lateral cells")
        if config["chemistry"] != example()["chemistry"]:
            raise ValueError("solved flow benchmark species")
        if len(config["length_m"]) != 3:
            raise ValueError("solved flow lengths")
        self.length = tuple(bounded(x, .001, 10., "length") for x in config["length_m"])
        self.dt = bounded(config["dt_s"], 1e-9, .01, "timestep")
        self.diffusion = bounded(config["diffusion_m2_s"], 0., 1., "diffusion")
        self.rate = bounded(config["rate_m3_mol_s"], 0., .2, "reaction rate")
        if len(config["initial_x"]) != nx:
            raise ValueError("solved flow initial axial cells")
        self.count = nx * ny * nz
        self.volume = math.prod(self.length) / self.count
        cells = []
        for cell in config["initial_x"]:
            fractions = cell["fractions"]
            if (len(fractions) != 5 or abs(math.fsum(fractions) - 1) > 1e-13 or
                    any(type(x) not in (int, float) or not 0 <= x <= 1 for x in fractions)):
                raise ValueError("solved flow initial fractions")
            t = bounded(cell["temperature_k"], 500., 1500., "temperature")
            p = bounded(cell["pressure_pa"], 1e4, 2e6, "pressure")
            cells.extend(conserved(fractions, p, t, (0., 0., 0.)))
        self.state = cells * (ny * nz)
        self.extent_density = [0.] * self.count
        self.tick = 0
        self.engine = Engine(library)
        self.adapter = digest({name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                               for name in ("chemistry_solved_flow.py", "chemistry_combustion.py",
                                            "chemistry_combustion_thermo.py")})
        self.initial_totals = self.totals(self.state)
        self.validate(self.state, self.extent_density)

    def totals(self, state):
        return [self.volume * math.fsum(state[column::WIDTH]) for column in range(WIDTH)]

    def extent(self, density):
        return self.volume * math.fsum(density)

    def species_residual(self, totals, extent):
        return [math.fsum(((actual - initial) / mass, -nu * extent))
                for actual, initial, mass, nu in
                zip(totals[5:], self.initial_totals[5:], MASS, GAS_STOICHIOMETRY)]

    def validate_fields(self, state):
        for start in range(0, WIDTH * self.count, WIDTH):
            self.engine.fields(state[start:start + WIDTH])

    def validate(self, state, extent_density):
        if len(state) != WIDTH * self.count or any(type(x) not in (int, float) or not math.isfinite(x)
                                                   for x in state):
            raise ValueError("solved flow state shape or non-finite value")
        if (len(extent_density) != self.count or
                any(type(x) not in (int, float) or not math.isfinite(x) or x < 0 or
                    (not self.rate and x) for x in extent_density)):
            raise ValueError("solved flow reaction ledger")
        self.validate_fields(state)
        totals = self.totals(state)
        for i, (value, initial) in enumerate(zip(totals[:5], self.initial_totals[:5])):
            scale = max(abs(initial), self.initial_totals[0] if i != 4 else 1.)
            if abs(value - initial) > 1e-10 * scale:
                raise ValueError("solved flow mass, momentum or energy ledger")
        extent = self.extent(extent_density)
        limit = min(self.initial_totals[5] / MASS[0], .5 * self.initial_totals[6] / MASS[1])
        tolerance = 1e-10 * self.initial_totals[0] / min(MASS)
        if extent > limit + tolerance or any(abs(x) > tolerance for x in self.species_residual(totals, extent)):
            raise ValueError("solved flow stoichiometric species ledger")
        return totals

    def react(self, state, ledger):
        # Fixed-volume half step in mol/m³. Formation energy is already
        # stored in total energy, which is held fixed through the reaction.
        for index in range(self.count):
            start = WIDTH * index
            fuel, oxygen = state[start + 5] / MASS[0], state[start + 6] / MASS[1]
            extent = oxidation_delta(fuel, oxygen, .5 * self.dt * self.rate)
            if extent:
                state[start + 5] = (fuel - extent) * MASS[0]
                state[start + 6] = (oxygen - 2 * extent) * MASS[1]
                state[start + 7] += extent * MASS[2]
                state[start + 8] += 2 * extent * MASS[3]
                ledger[index] += extent
            # Validate the admitted RC8 temperature and pressure bounds for
            # both stationary reaction updates as well as the final state.
            self.engine.fields(state[start:start + WIDTH])

    def advance(self, steps):
        if type(steps) is not int or not 0 <= steps <= 10000 or self.tick + steps > 2**53:
            raise ValueError("solved flow step count")
        native = Mixture()
        nx, _, _ = self.config["n"]
        if not self.engine.init(C.byref(native), (C.c_int * 3)(nx, 4, 4),
                                (C.c_double * 3)(*self.length), self.diffusion, 0.):
            raise ValueError("solved flow native grid refused")
        ledger = self.extent_density.copy()
        try:
            native.thermo = self.engine.thermo
            count = len(self.state)
            C.memmove(native.state, (C.c_double * count)(*self.state), count * C.sizeof(C.c_double))
            source = (C.c_double * count)()
            for _ in range(steps):
                if self.rate:
                    self.react(native.state, ledger)
                if not self.engine.step(C.byref(native), source, self.dt):
                    raise ValueError("solved flow native CFL or state refusal")
                if self.rate:
                    self.react(native.state, ledger)
                else:
                    self.validate_fields(native.state)
            candidate = native.state[:count]
            self.validate(candidate, ledger)
        finally:
            self.engine.destroy(C.byref(native))
        self.state = candidate
        self.extent_density = ledger
        self.tick += steps

    def checkpoint(self):
        payload = dict(schema=SCHEMA, config=digest(self.config), adapter=self.adapter,
                       engine=self.engine.sha256, state=self.state.copy(), tick=self.tick,
                       extent_density_mol_m3=self.extent_density.copy())
        return dict(payload=payload, sha256=digest(payload))

    def restore(self, packet):
        p = packet["payload"]
        expected = self.checkpoint()["payload"]
        if (set(p) != set(expected) or packet["sha256"] != digest(p) or
                any(p[k] != expected[k] for k in ("schema", "config", "adapter", "engine")) or
                type(p["tick"]) is not int or not 0 <= p["tick"] <= 2**53):
            raise ValueError("solved flow checkpoint identity")
        self.validate(p["state"], p["extent_density_mol_m3"])
        self.extent_density = p["extent_density_mol_m3"].copy()
        self.state = p["state"].copy()
        self.tick = p["tick"]

    def report(self):
        totals = self.totals(self.state)
        cells = [self.state[i:i + WIDTH] for i in range(0, len(self.state), WIDTH)]
        temperature, pressure, _ = zip(*(self.engine.fields(row) for row in cells))
        concentration = [[v / mass for v, mass in zip(row[5:], MASS)] for row in cells]
        velocity = [[v / row[0] for v in row[1:4]] for row in cells]
        extent = self.extent(self.extent_density)
        species_residual = self.species_residual(totals, extent)
        moles = [value / mass for value, mass in zip(totals[5:], MASS)]
        initial_moles = [value / mass for value, mass in zip(self.initial_totals[5:], MASS)]
        element_residual = [math.fsum((n - initial) * count for n, initial, count in
                                      zip(moles, initial_moles, atoms))
                            for atoms in zip(*ATOMS[:5])]
        energy_residual = totals[4] - self.initial_totals[4]
        reconstructed = self.volume * math.fsum(
            gas_energy(amount, t) + .5 * row[0] * math.fsum(x * x for x in u)
            for row, amount, t, u in zip(cells, concentration, temperature, velocity)
        )
        return dict(tick=self.tick, time_s=self.tick * self.dt,
                    totals_mol=moles, concentration_mol_m3=concentration, extent_mol=[extent],
                    species_budget_residual_mol=species_residual,
                    thermal=dict(temperature_k=list(temperature), property_id="RC8 GRI NASA7",
                                 internal_ledger_residual_j=reconstructed - totals[4]),
                    combustion=dict(pressure_pa=max(pressure), temperature_k=max(temperature),
                                    element_residual_mol=element_residual,
                                    energy_residual_j=energy_residual),
                    solved_flow=dict(model="native periodic HLLC / equal-D Fick / RC8 NASA7",
                                     pressure_pa=list(pressure), velocity_m_s=velocity,
                                     max_speed_m_s=max(math.hypot(*u) for u in velocity),
                                     extent_density_mol_m3=self.extent_density.copy(),
                                     total_energy_j=totals[4], energy_residual_j=energy_residual,
                                     thermo_reconstruction_residual_j=reconstructed - totals[4],
                                     momentum_residual_kg_m_s=[totals[i] - self.initial_totals[i]
                                                              for i in range(1, 4)],
                                     mass_residual_kg=totals[0] - self.initial_totals[0]))


def main():
    import argparse
    import json
    from chemistry_workspace import packet, publish_new, restore

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--config", type=Path)
    source.add_argument("--resume", type=Path)
    parser.add_argument("--steps", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        value = json.loads((args.config or args.resume).read_text())
        if (value if args.config else value["config"]).get("schema") != SCHEMA:
            raise ValueError("expected a solved-flow benchmark config or session")
        model = SolvedFlow(args.library, value) if args.config else restore(args.library, value)
        model.advance(args.steps)
        publish_new(args.output, packet(model))
    except (ValueError, KeyError, TypeError, OSError, OverflowError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
