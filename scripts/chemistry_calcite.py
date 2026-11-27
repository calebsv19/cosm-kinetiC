"""Measured calcite release and a lumped recarbonation/heat-feedback benchmark."""
from bisect import bisect_right
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path

from chemistry_reactor import digest

SCHEMA = "calcite-chamber/v1"
MEASUREMENT = Path(__file__).resolve().parents[1] / "data/chemistry/calcite_tg_ftir_v1.json"
# kg/mol from one consistent set of atomic weights.
CO2 = (12.011 + 2 * 15.999) / 1000
CAO = (40.078 + 15.999) / 1000
CALCITE = CAO + CO2
# Fixed benchmark fixture coefficients. The receiver is a distinct, cooler CaO
# bed operated in its carbonation regime. Temperatures are perturbations
# around the reference operating temperatures, not a solved furnace field.
RECEIVER_CAO_MOL = 0.000025
RECEIVER_REFERENCE_K = 823.15
SOURCE_CAPACITY_J_K = 0.12
RECEIVER_CAPACITY_J_K = 0.22
RETURN_CONDUCTANCE_W_K = 0.004
VENT_RATE_S = 0.015
CAPTURE_RATE_S = 0.045


@dataclass
class Ledger:
    released_mol: float = 0.0
    carbonated_mol: float = 0.0
    gas_mol: float = 0.0
    vented_mol: float = 0.0
    source_heat_j: float = 0.0
    receiver_heat_j: float = 0.0
    pending_heat_j: float = 0.0


class CalciteChamber:
    def __init__(self, config):
        if (set(config) != {"schema", "mode", "dt_s", "measurement_sha256"}
                or config["schema"] != SCHEMA
                or config["mode"] not in ("release", "reaction", "feedback")
                or type(config["dt_s"]) not in (int, float)
                or not 0.025 <= config["dt_s"] <= 5):
            raise ValueError("calcite chamber configuration")
        measurement_bytes = MEASUREMENT.read_bytes()
        measurement_sha = hashlib.sha256(measurement_bytes).hexdigest()
        if measurement_sha != config["measurement_sha256"]:
            raise ValueError("calcite measurement identity")
        self.config = dict(config)
        self.data = json.loads(measurement_bytes)
        self.engine = digest(["python-calcite-chamber", measurement_sha])
        self.adapter = digest([hashlib.sha256(Path(__file__).read_bytes()).hexdigest()])
        self.temperature, self.mass_percent = zip(*self.data["mass_percent_by_celsius"])
        self.initial_mass = self.data["initial_mass_mg"] * 1e-6
        self.initial_mol = self.initial_mass / CALCITE
        self.ramp_speed = self.data["ramp_k_per_min"] / 60.0
        self.reaction_enthalpy = self.data["enthalpy_kcal_per_mol"] * 4184
        self.tick = 0
        self.ledger = Ledger()

    def reference_temperature(self, tick):
        return min(self.temperature[-1], self.temperature[0] + tick * self.config["dt_s"] * self.ramp_speed)

    def measured_release(self, celsius):
        """Return cumulative source release along the digitized TG curve."""
        idx = bisect_right(self.temperature, celsius)
        if idx == 0:
            return 0.0
        if idx == len(self.temperature):
            remaining = self.mass_percent[-1]
        else:
            lower, upper = self.temperature[idx - 1:idx + 1]
            weight = (celsius - lower) / (upper - lower)
            remaining = self.mass_percent[idx - 1] + weight * (
                self.mass_percent[idx] - self.mass_percent[idx - 1])
        return self.initial_mass * (100 - remaining) / (100 * CO2)

    def advance(self, count):
        dt = self.config["dt_s"]
        mode = self.config["mode"]
        capture_rate = 0.0 if mode == "release" else CAPTURE_RATE_S
        removal_rate = VENT_RATE_S + capture_rate
        removal_fraction = -math.expm1(-removal_rate * dt)
        vent_share = VENT_RATE_S / removal_rate
        capture_share = capture_rate / removal_rate
        inverse_capacity = 1 / SOURCE_CAPACITY_J_K + 1 / RECEIVER_CAPACITY_J_K
        return_fraction = -math.expm1(-RETURN_CONDUCTANCE_W_K * inverse_capacity * dt)
        state = self.ledger
        for _ in range(count):
            state.receiver_heat_j += state.pending_heat_j
            if mode == "feedback":
                # Solve the two-node exchange exactly for this window. Only
                # the excess relative to the prescribed reference ramp returns.
                difference = (state.receiver_heat_j / RECEIVER_CAPACITY_J_K
                              - state.source_heat_j / SOURCE_CAPACITY_J_K)
                exchange = difference / inverse_capacity * return_fraction
                state.receiver_heat_j -= exchange
                state.source_heat_j += exchange

            celsius = self.reference_temperature(self.tick + 1)
            celsius += state.source_heat_j / SOURCE_CAPACITY_J_K
            released = self.measured_release(celsius)
            # The benchmark follows an irreversible thermal envelope. Cooling
            # the source never rewrites release already accepted.
            added = max(0.0, released - state.released_mol)
            state.released_mol += added
            state.gas_mol += added

            # Split the two first-order removal routes and enforce the finite
            # receiver supply. Gas refused by an exhausted bed remains airborne.
            removed = state.gas_mol * removal_fraction
            vented = removed * vent_share
            captured = min(removed * capture_share, RECEIVER_CAO_MOL - state.carbonated_mol)
            state.vented_mol += vented
            state.carbonated_mol += captured
            state.gas_mol -= vented + captured
            state.pending_heat_j = captured * self.reaction_enthalpy
            self.tick += 1

    def report(self):
        s = self.ledger
        source_calcite = self.initial_mol - s.released_mol
        receiver_lime = RECEIVER_CAO_MOL - s.carbonated_mol
        solid_mass = source_calcite * CALCITE + s.released_mol * CAO

        solid_carbon = source_calcite + s.carbonated_mol
        solid_lime = s.released_mol + receiver_lime
        gas_carbon = s.gas_mol + s.vented_mol
        element_residual = {
            "Ca": math.fsum((solid_carbon, solid_lime, -self.initial_mol, -RECEIVER_CAO_MOL)),
            "C": math.fsum((solid_carbon, gas_carbon, -self.initial_mol)),
            "O": math.fsum((3 * solid_carbon, solid_lime, 2 * gas_carbon,
                            -3 * self.initial_mol, -RECEIVER_CAO_MOL)),
        }
        initial_mass = self.initial_mass + RECEIVER_CAO_MOL * CAO
        accounted = math.fsum((solid_mass, receiver_lime * CAO, s.carbonated_mol * CALCITE,
                               s.gas_mol * CO2, s.vented_mol * CO2))
        reference_celsius = self.reference_temperature(self.tick)
        source_ramp_heat = SOURCE_CAPACITY_J_K * (reference_celsius - self.temperature[0])
        calcination_heat = s.released_mol * self.reaction_enthalpy
        carbonation_heat = s.carbonated_mol * self.reaction_enthalpy
        feedback_heat = math.fsum((s.source_heat_j, s.receiver_heat_j, s.pending_heat_j))
        retained_chemical = s.gas_mol * self.reaction_enthalpy
        vented_chemical = s.vented_mol * self.reaction_enthalpy
        heater_input = source_ramp_heat + calcination_heat
        energy_residual = math.fsum((heater_input, -source_ramp_heat, -feedback_heat,
                                    -retained_chemical, -vented_chemical))
        return {
            "tick": self.tick, "time_s": self.tick * self.config["dt_s"],
            "calcite_chamber": {
                "mode": self.config["mode"],
                "source_calcite_mol": source_calcite,
                "source_calcite_consumed_mol": s.released_mol,
                "source_lime_mol": s.released_mol,
                "source_solid_kg": solid_mass,
                "co2_created_mol": s.released_mol,
                "co2_consumed_mol": s.carbonated_mol,
                "co2_retained_mol": s.gas_mol,
                "co2_vented_mol": s.vented_mol,
                "receiver_lime_mol": receiver_lime,
                "receiver_calcite_mol": s.carbonated_mol,
                "source_temperature_k": 273.15 + reference_celsius + s.source_heat_j / SOURCE_CAPACITY_J_K,
                "receiver_temperature_k": RECEIVER_REFERENCE_K + s.receiver_heat_j / RECEIVER_CAPACITY_J_K,
                "heater_input_j": heater_input,
                "baseline_sensible_j": source_ramp_heat,
                "retained_chemical_j": retained_chemical,
                "vented_chemical_j": vented_chemical,
                "receiver_excess_j": s.receiver_heat_j,
                "calcination_absorbed_j": calcination_heat,
                "carbonation_released_j": carbonation_heat,
                "returned_heat_j": s.source_heat_j,
                "pending_heat_j": s.pending_heat_j,
                "mass_residual_kg": accounted - initial_mass,
                "element_residual_mol": element_residual,
                "energy_residual_j": energy_residual,
            },
        }

    def checkpoint(self):
        payload = {"schema": "calcite-chamber-checkpoint/v1", "config": digest(self.config),
                   "adapter": self.adapter, "engine": self.engine, "tick": self.tick,
                   "ledger": asdict(self.ledger)}
        return {"payload": payload, "sha256": digest(payload)}

    def restore(self, checkpoint):
        payload = checkpoint["payload"]
        identity = self.checkpoint()["payload"]
        tick = payload["tick"]
        ledger = Ledger(**payload["ledger"])
        s = ledger
        if (set(checkpoint) != {"payload", "sha256"} or set(payload) != set(identity)
                or checkpoint["sha256"] != digest(payload)
                or any(payload[key] != identity[key] for key in ("schema", "config", "adapter", "engine"))
                or type(tick) is not int or not 0 <= tick <= 2**53
                or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0
                       for v in asdict(s).values())
                or s.released_mol > self.initial_mol or s.carbonated_mol > RECEIVER_CAO_MOL
                or abs(s.released_mol - s.carbonated_mol - s.gas_mol - s.vented_mol) > 1e-16
                or abs(s.carbonated_mol * self.reaction_enthalpy - s.source_heat_j
                       - s.receiver_heat_j - s.pending_heat_j) > 1e-10
                or s.pending_heat_j > s.carbonated_mol * self.reaction_enthalpy + 1e-12
                or (self.config["mode"] != "feedback" and s.source_heat_j != 0)
                or (self.config["mode"] == "release" and s.carbonated_mol != 0)
                or (tick == 0 and ledger != Ledger())):
            raise ValueError("calcite checkpoint identity or inventory")
        self.tick = tick
        self.ledger = ledger
