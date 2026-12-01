"""Controlled hot-flow calcite receiver with conservative outlet-port exchange."""
import math
from pathlib import Path

from atmosphere_attempt import CONTROLS
from cfd_evidence import sha
from chemistry_calcite import CAO, CALCITE, CO2
from chemistry_calcite_receiver import ReceiverReference, SCHEMA as REFERENCE, interpolate, integrate
from chemistry_reactor import digest
from coupling.open_boundaries import layout
from open_atmosphere import SCHEMA as OPEN, run as run_open, validate as validate_open

SCHEMA = "calcite-live-capture/v1"
CHECKPOINT = "calcite-live-capture-checkpoint/v1"
DURATION_S = 720
EXCHANGE_S = 20
# Least-squares fit of X=A*t/(B+t) to TG points at 3, 6, 18 and 21 minutes.
CAPACITY_FRACTION = 0.05952609691705686
FIT_TIME_S = 32.6 * 60
CRUCIBLE_DIAMETER_M = 0.017
CARRIER_MOLAR_MASS = 0.02897
PRESSURE_PA = 101325
GAS_CONSTANT = 8.314462618


class LiveCapture:
    def __init__(self, worker, config):
        if (set(config) != {"schema", "mode", "dt_s", "nz", "evidence_sha256"}
                or config["schema"] != SCHEMA or config["mode"] not in ("passive", "capture")
                or type(config["dt_s"]) is not float or config["dt_s"] not in (0.1, 0.08)
                or type(config["nz"]) is not int or config["nz"] not in (4, 8)):
            raise ValueError("live capture requires the controlled receiver capture or passive preset")
        if not worker:
            raise ValueError("select the PhysicsSim open-atmosphere worker")
        self.worker = Path(worker).resolve(strict=True)
        if not self.worker.is_file() or not self.worker.stat().st_mode & 0o111:
            raise ValueError("open-atmosphere worker must be a regular executable")
        self.config = dict(config)
        self.engine = sha(self.worker)
        scripts = Path(__file__).resolve().parent
        controls = (*CONTROLS, "chemistry_calcite.py", "chemistry_calcite_capture.py",
                    "chemistry_calcite_receiver.py", "coupling/open_boundaries.py",
                    "coupling/solid_box.py")
        self.adapter = digest([sha(scripts / name) for name in controls])
        self.reference = ReceiverReference({"schema": REFERENCE, "dt_s": 10,
                                            "evidence_sha256": config["evidence_sha256"]})
        uptake = self.reference.data["uptake"]
        self.temperature = uptake["temperature_k"]
        ppm = uptake["co2_ppm"] * 1e-6
        molar_density = PRESSURE_PA / (GAS_CONSTANT * self.temperature)
        gas_molar_mass = (1 - ppm) * CARRIER_MOLAR_MASS + ppm * CO2
        self.feed_rate = self.reference.gc_scale / 60
        area = math.pi * (3 * CRUCIBLE_DIAMETER_M / 2) ** 2
        width = math.sqrt(area)
        self.velocity = self.feed_rate / (ppm * molar_density * area)
        concentration = ppm * molar_density * CO2
        # This upstream delivery duct is deliberately wider than the crucible
        # to resolve flow at the admitted timestep. It preserves measured-case
        # molar feed while the downstream receiver represents the crucible.
        length = 0.06
        n = 16 * config["nz"]
        zero = [0.0] * n
        self.initial_kg = concentration * area * length
        self.dt = config["dt_s"]
        self.window = round(EXCHANGE_S / self.dt)
        self.max_tick = round(DURATION_S / self.dt)
        self.capacity_mol = self.reference.initial_mol * CAPACITY_FRACTION
        self.request = {
            "schema": OPEN, "grid": [4, 4, config["nz"]], "length_m": [width, width, length],
            "momentum_dt_s": self.dt, "transport_scheme": "upwind",
            "properties": {
                "density_kg_m3": molar_density * gas_molar_mass,
                "dynamic_viscosity_pa_s": 1.8e-5, "heat_capacity_j_kg_k": 1000,
                "reference_temperature_k": self.temperature, "conductivity_w_m_k": 0,
                "tracer_diffusivity_m2_s": 0,
            },
            "initial_face_velocity_m_s": [0.0] * (2 * n) + [self.velocity] * (n + 16),
            "initial_energy_j": zero, "initial_smoke_kg": [self.initial_kg / n] * n,
            "boundary_policy": {
                "schema": "physics_sim_open_reservoir_boundary/v1",
                "horizontal": "periodic_xy", "vertical": "open_bottom_and_top",
                "predictor_velocity": "zero_normal_gradient", "pressure_datum_pa": [0, 0],
                "inflow_temperature_k": [self.temperature] * 2,
                "inflow_smoke_concentration_kg_m3": [concentration, 0],
                "scalar_diffusion": "zero_normal_flux",
            },
            "buoyancy": {"enabled": False, "gravity_m_s2": 9.81,
                         "expansion_per_k": 0, "max_temperature_contrast_fraction": 0.1},
            "state": None, "steps": [],
        }
        self.zero_step = {"energy_j": zero, "smoke_kg": zero}
        self.tick = 0
        self.native = None
        self.processed = 0.0
        self.captured = 0.0
        self.last_capture = 0.0

    def gas_amounts(self, native):
        if native is None:
            return 0.0, 0.0, self.initial_kg / CO2
        data = native["data"]
        _, faces = layout(self.request)
        flux = data["boundary_fluxes"]
        if (data["input_smoke_kg"] != 0 or data["input_energy_j"] != 0
                or any(flux[2 * faces + 16:3 * faces]) or any(flux[3 * faces:3 * faces + 16])):
            raise ValueError("controlled receiver inlet or outlet direction changed")
        return (math.fsum(flux[2 * faces:2 * faces + 16]) / CO2,
                math.fsum(flux[3 * faces + 16:4 * faces]) / CO2,
                math.fsum(data["smoke_kg"]) / CO2)

    def validate_exchange(self, native, tick, processed, captured, last_capture):
        incoming, gross, stored = self.gas_amounts(native)
        elapsed = tick * self.dt
        processed_time = (tick // self.window) * EXCHANGE_S
        if (native is not None and (native["worker_sha256"] != self.engine
                                    or native["data"]["steps"] != tick)):
            raise ValueError("receiver native checkpoint identity")
        # Independent checks against the controlled steady inlet, port totals,
        # completed exchange windows and solid receiver bounds.
        if (any(type(x) not in (int, float) or not math.isfinite(x)
                for x in (processed, captured, last_capture))
                or not 0 <= captured <= min(processed, self.capacity_mol)
                or not 0 <= last_capture <= min(captured, EXCHANGE_S * self.feed_rate + 1e-14)
                or (self.config["mode"] == "passive" and captured != 0)
                or abs(incoming - elapsed * self.feed_rate) > 1e-14
                or abs(gross - elapsed * self.feed_rate) > 1e-14
                or abs(processed - processed_time * self.feed_rate) > 1e-14
                or processed > gross
                or abs(math.fsum((self.initial_kg / CO2, incoming, -stored, -gross))) > 1e-14):
            raise ValueError("controlled receiver carbon or exchange-window balance")
        if self.config["mode"] == "capture":
            scale = self.feed_rate * FIT_TIME_S
            expected = self.capacity_mol * processed / (processed + scale)
            previous = max(0, processed - EXCHANGE_S * self.feed_rate)
            prior_capture = self.capacity_mol * previous / (previous + scale)
            if abs(captured - expected) > 1e-14 or abs(last_capture - (expected - prior_capture)) > 1e-14:
                raise ValueError("controlled receiver reaction extent mismatch")

    def capture_window(self, incoming, captured):
        # Solve dN/dt = (capacity - N)^2 / (capacity * fit_time) over
        # the normalized exposure supplied by the actual native outlet.
        remaining = self.capacity_mol - captured
        exposure = incoming / self.feed_rate
        fraction = remaining * exposure / (self.capacity_mol * FIT_TIME_S)
        return min(incoming, remaining * fraction / (1 + fraction))

    def advance(self, count):
        if type(count) is not int or count < 0 or self.tick + count > self.max_tick:
            raise ValueError("controlled receiver run ends at 720 s; reduce the step count")
        tick, end = self.tick, self.tick + count
        native, processed, captured = self.native, self.processed, self.captured
        last_capture = self.last_capture
        while tick < end:
            stop = min(end, (tick // self.window + 1) * self.window)
            request = dict(self.request, state=native, steps=[self.zero_step] * (stop - tick))
            result = run_open(request, self.worker, io_format="field_packet/v1")
            native = result["state"]
            if stop % self.window == 0:
                _, gross, _ = self.gas_amounts(native)
                if gross < processed:
                    raise ValueError("receiver gross outflow decreased")
                if self.config["mode"] == "capture":
                    last_capture = self.capture_window(gross - processed, captured)
                    captured += last_capture
                processed = gross
            self.validate_exchange(native, stop, processed, captured, last_capture)
            tick = stop
        # Each request publishes only after all its windows are accepted.
        self.tick, self.native = tick, native
        self.processed, self.captured = processed, captured
        self.last_capture = last_capture

    def report(self):
        time_s = self.tick * self.dt
        inlet, gross, gas = self.gas_amounts(self.native)
        pending = gross - self.processed
        vented = self.processed - self.captured
        cao = self.reference.initial_mol - self.captured
        carbon_residual = math.fsum((self.initial_kg / CO2, inlet, -gas, -pending,
                                     -vented, -self.captured))
        solid_residual = math.fsum((cao * CAO, self.captured * CALCITE,
                                    -self.reference.initial_mol * CAO, -self.captured * CO2))
        tg = interpolate(self.reference.tg, time_s / 60) * self.reference.initial_mol
        gc = integrate(self.reference.gc, time_s / 60) * self.reference.gc_scale
        last_window_min = (self.tick // self.window) * EXCHANGE_S / 60
        gc_fraction = (integrate(self.reference.gc, last_window_min)
                       - integrate(self.reference.gc, last_window_min - EXCHANGE_S / 60)) * 60 / EXCHANGE_S
        ppm = self.reference.data["uptake"]["co2_ppm"]
        return {"tick": self.tick, "time_s": time_s, "calcite_capture": {
            "remaining_ticks": self.max_tick - self.tick,
            "mode": self.config["mode"], "inlet_co2_mol": inlet,
            "duct_co2_mol": gas, "pending_co2_mol": pending,
            "vented_co2_mol": vented, "captured_co2_mol": self.captured,
            "cao_remaining_mol": cao, "calcite_formed_mol": self.captured,
            "tg_uptake_mol": tg, "gc_uptake_mol": gc,
            "downstream_outlet_co2_ppm": ppm * (1 - self.last_capture / (EXCHANGE_S * self.feed_rate)),
            "gc_outlet_co2_ppm": ppm * (1 - gc_fraction),
            "carbon_residual_mol": carbon_residual, "solid_mass_residual_kg": solid_residual,
            "receiver_temperature_k": self.temperature,
            "heat_recovery_status": "Requires a matched heat-transfer measurement",
        }}

    def checkpoint(self):
        payload = {"schema": CHECKPOINT, "config": digest(self.config), "engine": self.engine,
                   "adapter": self.adapter, "tick": self.tick, "native": self.native,
                   "processed": self.processed, "captured": self.captured,
                   "last_capture": self.last_capture}
        return {"payload": payload, "sha256": digest(payload)}

    def restore(self, checkpoint):
        payload = checkpoint["payload"]
        identity = self.checkpoint()["payload"]
        tick, native = payload["tick"], payload["native"]
        if (set(checkpoint) != {"payload", "sha256"} or set(payload) != set(identity)
                or checkpoint["sha256"] != digest(payload)
                or any(payload[k] != identity[k] for k in ("schema", "config", "engine", "adapter"))
                or type(tick) is not int or not 0 <= tick <= self.max_tick
                or ((native is None) != (tick == 0))):
            raise ValueError("controlled receiver checkpoint identity")
        validate_open(dict(self.request, state=native, steps=[]))
        self.validate_exchange(native, tick, payload["processed"], payload["captured"], payload["last_capture"])
        self.tick, self.native = tick, native
        self.processed, self.captured = payload["processed"], payload["captured"]
        self.last_capture = payload["last_capture"]
