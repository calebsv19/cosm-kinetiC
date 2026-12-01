"""One-way calcite CO₂ release on the maintained open-atmosphere worker."""
import math
from pathlib import Path

from atmosphere_attempt import CONTROLS
from cfd_evidence import sha
from chemistry_calcite import CO2, SCHEMA as CHAMBER, CalciteChamber
from chemistry_reactor import digest
from coupling.open_boundaries import layout
from open_atmosphere import SCHEMA as OPEN, run as run_open, validate as validate_open

SCHEMA = "calcite-live-transport/v1"
CHECKPOINT = "calcite-live-transport-checkpoint/v1"
LENGTH_M = (0.1, 0.1, 0.2)
UPWARD_M_S = 0.001
SOURCE_FRACTIONS = (0.125, 0.25)
START_C = 730
END_C = 780
DURATION_S = 420
PROPERTIES = {
    "density_kg_m3": 1, "dynamic_viscosity_pa_s": 1.8e-5,
    "heat_capacity_j_kg_k": 1000, "reference_temperature_k": 300,
}


class LiveCalcite:
    def __init__(self, worker, config):
        if (set(config) != {"schema", "dt_s", "nz", "measurement_sha256"}
                or config["schema"] != SCHEMA
                or type(config["dt_s"]) not in (int, float)
                or config["dt_s"] not in (0.1, 0.05)
                or type(config["nz"]) is not int or config["nz"] not in (8, 16, 32)):
            raise ValueError("live calcite chamber configuration")
        if not worker:
            raise ValueError("select the PhysicsSim open-atmosphere worker")
        self.worker = Path(worker).resolve(strict=True)
        if not self.worker.is_file() or not self.worker.stat().st_mode & 0o111:
            raise ValueError("open-atmosphere worker must be a regular executable")
        self.config = dict(config)
        self.source = CalciteChamber({
            "schema": CHAMBER, "mode": "release", "dt_s": config["dt_s"],
            "measurement_sha256": config["measurement_sha256"],
        })
        self.engine = sha(self.worker)
        scripts = Path(__file__).resolve().parent
        controls = (*CONTROLS, "chemistry_calcite.py", "chemistry_calcite_live.py",
                    "coupling/open_boundaries.py", "coupling/solid_box.py")
        self.adapter = digest([sha(scripts / name) for name in controls])
        self.tick = 0
        self.native = None
        self.max_tick = round(DURATION_S / config["dt_s"])
        self.nz = config["nz"]
        self.n = 16 * self.nz
        self.zero = [0.0] * self.n
        start, end = (round(z * self.nz) for z in SOURCE_FRACTIONS)
        self.source_cells = range(16 * start, 16 * end)
        self.before_window = self.source.measured_release(START_C)
        self.request = {
            "schema": OPEN, "grid": [4, 4, self.nz], "length_m": list(LENGTH_M),
            "momentum_dt_s": config["dt_s"], "transport_scheme": "muscl_minmod",
            "properties": {**PROPERTIES, "conductivity_w_m_k": 0,
                           "tracer_diffusivity_m2_s": 0},
            "initial_face_velocity_m_s": [0.0] * (2 * self.n)
                                         + [UPWARD_M_S] * (self.n + 16),
            "initial_energy_j": self.zero, "initial_smoke_kg": self.zero,
            "boundary_policy": {
                "schema": "physics_sim_open_reservoir_boundary/v1",
                "horizontal": "periodic_xy", "vertical": "open_bottom_and_top",
                "predictor_velocity": "zero_normal_gradient", "pressure_datum_pa": [0, 0],
                "inflow_temperature_k": [300, 300],
                "inflow_smoke_concentration_kg_m3": [0, 0],
                "scalar_diffusion": "zero_normal_flux",
            },
            "buoyancy": {"enabled": False, "gravity_m_s2": 9.81,
                         "expansion_per_k": 0, "max_temperature_contrast_fraction": 0.1},
            "state": None, "steps": [],
        }

    def released_mol(self, seconds):
        celsius = START_C + max(0.0, seconds) * self.source.ramp_speed
        return self.source.measured_release(min(celsius, END_C)) - self.before_window

    def step_sources(self, start, end):
        dt = self.config["dt_s"]
        previous = self.released_mol(start * dt)
        for tick in range(start + 1, end + 1):
            current = self.released_mol(tick * dt)
            mass = (current - previous) * CO2
            previous = current
            cells = self.zero.copy()
            per_cell = mass / len(self.source_cells)
            for cell in self.source_cells:
                cells[cell] = per_cell
            yield {"energy_j": self.zero, "smoke_kg": cells}

    def budget(self, native, tick):
        if native is None:
            return dict(injected_kg=0.0, stored_kg=0.0, out_kg=0.0, residual_kg=0.0)
        data = native["data"]
        _, faces = layout(self.request)
        flux = data["boundary_fluxes"]
        inflow = math.fsum(flux[2 * faces:3 * faces])
        bottom = math.fsum(flux[3 * faces:3 * faces + 16])
        out = math.fsum(flux[3 * faces + 16:4 * faces])
        stored = math.fsum(data["smoke_kg"])
        injected = data["input_smoke_kg"]
        emitted = self.released_mol(tick * self.config["dt_s"]) * CO2
        residual = math.fsum((emitted, -stored, -out))
        if (data["steps"] != tick or inflow != 0 or bottom != 0 or
                abs(injected - emitted) > 1e-15 or abs(residual) > 1e-15):
            raise ValueError("live calcite measured source or vent budget mismatch")
        return dict(injected_kg=injected, stored_kg=stored, out_kg=out, residual_kg=residual)

    def advance(self, count):
        if type(count) is not int or count < 0 or self.tick + count > self.max_tick:
            raise ValueError("live calcite run ends at 420 s; reduce the step count")
        end = self.tick + count
        accepted = self.native
        for start in range(self.tick, end, 256):
            stop = min(start + 256, end)
            request = dict(self.request, state=accepted, steps=list(self.step_sources(start, stop)))
            result = run_open(request, self.worker, io_format="field_packet/v1")
            accepted = result["state"]
            if accepted["worker_sha256"] != self.engine:
                raise ValueError("live calcite worker changed")
            self.budget(accepted, stop)
        self.native = accepted
        self.tick = end

    def report(self):
        seconds = self.tick * self.config["dt_s"]
        released = self.released_mol(seconds)
        budget = self.budget(self.native, self.tick)
        mass = self.zero if self.native is None else self.native["data"]["smoke_kg"]
        velocity = (self.request["initial_face_velocity_m_s"] if self.native is None else
                    self.native["data"]["face_velocity_m_s"])
        return {"tick": self.tick, "time_s": seconds, "calcite_live": {
            "remaining_ticks": self.max_tick - self.tick,
            "co2_created_mol": released,
            "co2_consumed_mol": 0.0,
            "co2_retained_mol": budget["stored_kg"] / CO2,
            "co2_vented_mol": budget["out_kg"] / CO2,
            "mass_residual_kg": budget["residual_kg"],
            "layer_co2_mol": [math.fsum(mass[i:i + 16]) / CO2 for i in range(0, self.n, 16)],
            "bottom_inlet_m_s": math.fsum(velocity[2 * self.n:2 * self.n + 16]) / 16,
            "top_outlet_m_s": math.fsum(velocity[-16:]) / 16,
            "source_solid_kg": self.source.initial_mass - (self.before_window + released) * CO2,
            "source_temperature_k": 273.15 + min(END_C, START_C + seconds * self.source.ramp_speed),
        }}

    def checkpoint(self):
        payload = {"schema": CHECKPOINT, "config": digest(self.config), "engine": self.engine,
                   "adapter": self.adapter, "tick": self.tick, "native": self.native}
        return {"payload": payload, "sha256": digest(payload)}

    def restore(self, checkpoint):
        payload = checkpoint["payload"]
        selected = self.checkpoint()["payload"]
        tick, native = payload["tick"], payload["native"]
        if (set(checkpoint) != {"payload", "sha256"} or set(payload) != set(selected)
                or checkpoint["sha256"] != digest(payload)
                or any(payload[key] != selected[key] for key in ("schema", "config", "engine", "adapter"))
                or type(tick) is not int or not 0 <= tick <= self.max_tick
                or ((native is None) != (tick == 0))):
            raise ValueError("live calcite checkpoint identity")
        if native is not None and native["worker_sha256"] != self.engine:
            raise ValueError("live calcite native worker identity")
        validate_open(dict(self.request, state=native, steps=[]))
        self.budget(native, tick)
        self.native = native
        self.tick = tick
