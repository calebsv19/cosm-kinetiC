"""Portable run records over the existing exact chemistry session packet."""
import hashlib
import math
from pathlib import Path

from chemistry_reactor import digest
from chemistry_calcite import SCHEMA as CALCITE

SCHEMA = "chemistry-run/v1"
CADENCE = 100
CALCITE_CADENCE = 10
MAX_SCHEDULED = 512
TRANSPORT = "rc2/v1"
FILM = "rc7-resolved-film-capture/v1"
LIVE_CALCITE = "calcite-live-transport/v1"
CALCITE_RECEIVER = "calcite-receiver-reference/v1"
LIVE_CAPTURE = "calcite-live-capture/v1"

FILM_SERIES = [
    ("film_mass", "Film water", "kg", "wall_film", "liquid_kg"),
    ("airborne_mass", "Airborne droplet water", "kg", "film_capture", "airborne_water_kg"),
    ("water_balance", "Water residual", "kg", "film_capture", "water_residual_kg"),
    ("energy_balance", "Energy residual", "J", "film_capture", "energy_residual_j"),
]


CALCITE_SERIES = [
    ("co2_created_mol", "CO2 created", "mol"),
    ("co2_consumed_mol", "CO2 captured by reaction", "mol"),
    ("co2_retained_mol", "CO2 in chamber", "mol"),
    ("co2_vented_mol", "CO2 vented", "mol"),
    ("source_calcite_mol", "Source calcite remaining", "mol"),
    ("source_calcite_consumed_mol", "Source calcite consumed", "mol"),
    ("source_lime_mol", "Source CaO created", "mol"),
    ("receiver_lime_mol", "Receiver CaO remaining", "mol"),
    ("receiver_calcite_mol", "Receiver calcite created", "mol"),
    ("source_solid_kg", "Source solid mass", "kg"),
    ("source_temperature_k", "Source temperature", "K"),
    ("returned_heat_j", "Heat returned to source", "J"),
    ("pending_heat_j", "Heat pending exchange", "J"),
]


LIVE_CALCITE_SERIES = [
    ("co2_created_mol", "CO2 released", "mol"),
    ("co2_vented_mol", "CO2 vented", "mol"),
    ("co2_retained_mol", "CO2 in live domain", "mol"),
    ("source_solid_kg", "Source solid mass", "kg"),
    ("source_temperature_k", "Source temperature", "K"),
    ("mass_residual_kg", "CO2 mass residual", "kg"),
]


CALCITE_RECEIVER_SERIES = [
    ("co2_captured_mol", "CO2 captured by solid mass gain", "mol"),
    ("gc_inferred_captured_mol", "CO2 captured by scaled outlet GC", "mol"),
    ("outlet_capture_fraction", "Outlet CO2 removal fraction", "1"),
    ("cao_remaining_mol", "CaO remaining", "mol"),
    ("calcite_formed_mol", "Calcite formed", "mol"),
    ("solid_mass_kg", "Receiver solid mass", "kg"),
]


LIVE_CAPTURE_SERIES = [
    ("captured_co2_mol", "CO2 captured", "mol"),
    ("downstream_outlet_co2_ppm", "Outlet CO2, latest 20 s", "ppm"),
    ("inlet_co2_mol", "CO2 supplied", "mol"),
    ("duct_co2_mol", "CO2 in duct", "mol"),
    ("pending_co2_mol", "CO2 pending receiver exchange", "mol"),
    ("vented_co2_mol", "CO2 vented after receiver", "mol"),
    ("cao_remaining_mol", "CaO remaining", "mol"),
    ("calcite_formed_mol", "Calcite formed", "mol"),
    ("tg_uptake_mol", "Measured TG uptake", "mol"),
    ("gc_uptake_mol", "Scaled measured outlet GC uptake", "mol"),
    ("gc_outlet_co2_ppm", "Measured outlet GC, latest 20 s", "ppm"),
    ("carbon_residual_mol", "Carbon residual", "mol"),
]


def supported(config):
    return config["schema"] in (TRANSPORT, FILM, CALCITE, LIVE_CALCITE, CALCITE_RECEIVER, LIVE_CAPTURE)


def series(config):
    if config["schema"] == LIVE_CAPTURE:
        return [{"id": key, "label": label, "unit": unit}
                for key, label, unit in LIVE_CAPTURE_SERIES]
    if config["schema"] == CALCITE_RECEIVER:
        return [{"id": key, "label": label, "unit": unit}
                for key, label, unit in CALCITE_RECEIVER_SERIES]
    if config["schema"] == LIVE_CALCITE:
        return [{"id": key, "label": label, "unit": unit}
                for key, label, unit in LIVE_CALCITE_SERIES]
    if config["schema"] == CALCITE:
        return [{"id": key, "label": label, "unit": unit}
                for key, label, unit in CALCITE_SERIES]
    if config["schema"] == FILM:
        return [{"id": key, "label": label, "unit": unit}
                for key, label, unit, _, _ in FILM_SERIES]
    if config["schema"] == TRANSPORT:
        return [{"id": f"total:{item['id']}", "label": f"{item['id']} inventory", "unit": "mol"}
                for item in config["chemistry"]["species"]]
    raise ValueError("run history is unavailable for this model")


def sample(config, report):
    if config["schema"] == TRANSPORT:
        species = config["chemistry"]["species"]
        totals = report["totals_mol"]
        if len(species) != len(totals):
            raise ValueError("species observation count")
        values = {"total:" + item["id"]: value for item, value in zip(species, totals)}
    elif config["schema"] == LIVE_CAPTURE:
        values = {key: report["calcite_capture"][key] for key, _, _ in LIVE_CAPTURE_SERIES}
    elif config["schema"] == CALCITE_RECEIVER:
        values = {key: report["calcite_receiver"][key] for key, _, _ in CALCITE_RECEIVER_SERIES}
    elif config["schema"] == LIVE_CALCITE:
        values = {key: report["calcite_live"][key] for key, _, _ in LIVE_CALCITE_SERIES}
    elif config["schema"] == CALCITE:
        values = {key: report["calcite_chamber"][key] for key, _, _ in CALCITE_SERIES}
    elif config["schema"] == FILM:
        values = {key: report[section][field] for key, _, _, section, field in FILM_SERIES}
    else:
        raise ValueError("run history is unavailable for this model")
    return {"tick": report["tick"], "time_s": report["time_s"], "values": values}


def cadence(config):
    if config["schema"] == LIVE_CAPTURE:
        return round(20 / config["dt_s"])
    if config["schema"] == CALCITE_RECEIVER:
        return 6
    if config["schema"] == LIVE_CALCITE:
        return round(10 / config["dt_s"])
    return CALCITE_CADENCE if config["schema"] == CALCITE else CADENCE


def start_history(config, report):
    point = sample(config, report)
    return {"from_tick": point["tick"], "samples": [point]}


def advance(model, steps, history):
    """Sample fixed tick boundaries independent of request batching."""
    if history is None:
        model.advance(steps)
        return
    points = history["samples"]
    target = model.tick + steps
    interval = cadence(model.config)
    while model.tick < target:
        next_sample = (model.tick // interval + 1) * interval
        stop = min(target, next_sample)
        model.advance(stop - model.tick)
        if stop == next_sample:
            points.append(sample(model.config, model.report()))
    del points[:-MAX_SCHEDULED]


def provenance(session, adapter_sha256=None):
    config = session["config"]
    identity = session["checkpoint"]["payload"]
    if config["schema"] == TRANSPORT:
        if adapter_sha256 is None:
            directory = Path(__file__).resolve().parent
            adapter_sha256 = digest([
                hashlib.sha256((directory / name).read_bytes()).hexdigest()
                for name in ("chemistry_transport.py", "chemistry_reactor.py")
            ])
        properties = ["Synthetic mechanism and transport inputs from configuration"]
        boundaries = {"axes_xyz": config["boundary"], "codes": {"0": "periodic", "1": "sealed"},
                      "external_exchange": False}
    elif config["schema"] == LIVE_CAPTURE:
        adapter_sha256 = identity["adapter"]
        properties = ["Dry CaO TG and outlet GC: https://doi.org/10.1016/j.cej.2006.11.003 Figures 3 and 4",
                      "Inlet molar flow inferred from the 21-minute GC scale",
                      "Receiver evidence SHA-256: " + config["evidence_sha256"]]
        boundaries = {"chamber": "723.15 K, 500 ppm inlet, outlet receiver",
                      "controls": config["mode"], "spatial_flow_solved": True}
    elif config["schema"] == CALCITE_RECEIVER:
        adapter_sha256 = identity["adapter"]
        properties = ["Dry CaO TG and outlet GC: https://doi.org/10.1016/j.cej.2006.11.003 Figures 3 and 4",
                      "Independent carbonation enthalpy: https://doi.org/10.1039/C5EE03253A Table 6",
                      "Receiver evidence SHA-256: " + config["evidence_sha256"]]
        boundaries = {"chamber": "Isothermal dry CaO, 450 C, 500 ppm CO2",
                      "controls": "measured receiver reference", "spatial_flow_solved": False}
    elif config["schema"] == LIVE_CALCITE:
        adapter_sha256 = identity["adapter"]
        properties = ["Measured calcite TG: https://doi.org/10.1007/s10973-013-3072-9 Figure 17",
                      "Measured source SHA-256: " + config["measurement_sha256"],
                      "CO2 is a dilute passive scalar. Release window: 730–780 °C."]
        boundaries = {"chamber": "Periodic sides, clean lower inlet, upper vent",
                      "controls": "passive live transport", "spatial_flow_solved": True}
    elif config["schema"] == CALCITE:
        adapter_sha256 = identity["adapter"]
        properties = ["Calcite TG and calibrated CO2 FTIR: https://doi.org/10.1007/s10973-013-3072-9 Figure 17",
                      "Calcination reference enthalpy: https://stacks.cdc.gov/view/cdc/201784",
                      "Measured source SHA-256: " + config["measurement_sha256"]]
        boundaries = {"chamber": "Well-mixed CO2, finite receiver bed, first-order vent",
                      "controls": config["mode"], "spatial_flow_solved": False}
    else:
        adapter_sha256 = identity["adapter"]
        properties = ["Water saturation: IAPWS SR1-86(1992), native water properties",
                      "Gas and droplet closures: resolved film adapter",
                      "Film and carrier inputs: saved configuration"]
        boundaries = {"along_wall": "periodic", "floor_and_lid": "reflecting gas walls",
                      "phase_exchange": "between gas, droplet and film",
                      "external_water_exchange": False}
    return {"model": config["schema"], "engine_sha256": identity["engine"],
            "adapter_sha256": adapter_sha256, "checkpoint_schema": identity["schema"],
            "config_sha256": identity["config"], "property_sources": properties,
            "boundaries": boundaries}


def record(session, history):
    config, report = session["config"], session["report"]
    points = history["samples"].copy()
    endpoint = sample(config, report)
    if points[-1]["tick"] != endpoint["tick"]:
        points.append(endpoint)
    payload = {
        "schema": SCHEMA, "session": session, "provenance": provenance(session),
        "observations": {"cadence_ticks": cadence(config), "from_tick": history["from_tick"],
                         "series": series(config), "samples": points},
    }
    return dict(payload, sha256=digest(payload))


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate_history(history, config, report):
    start, points = history["from_tick"], history["samples"]
    last = report["tick"]
    if type(start) is not int or not 0 <= start <= last or not isinstance(points, list):
        raise ValueError("run history shape")
    interval = cadence(config)
    scheduled = last // interval - start // interval
    retained = min(scheduled, MAX_SCHEDULED)
    expected_ticks = ([start] if retained < MAX_SCHEDULED else []) + [
        tick * interval for tick in range(last // interval - retained + 1, last // interval + 1)
    ]
    if len(points) != len(expected_ticks):
        raise ValueError("run history sample count")
    names = {item["id"] for item in series(config)}
    dt = config["dt_s"] if config["schema"] != FILM else config["film"]["carrier"]["dt_s"]
    for point, tick in zip(points, expected_ticks):
        if (type(point["tick"]) is not int or point["tick"] != tick or
                not number(point["time_s"]) or point["time_s"] != tick * dt or
                set(point["values"]) != names or not all(map(number, point["values"].values()))):
            raise ValueError("run history sample identity")
    if points[-1]["tick"] == last and points[-1] != sample(config, report):
        raise ValueError("run history endpoint mismatch")


def unpack(saved):
    """Verify an inert record before comparison or model-specific restore."""
    if not isinstance(saved, dict) or set(saved) != {
        "schema", "session", "provenance", "observations", "sha256"
    } or saved["schema"] != SCHEMA:
        raise ValueError("expected a Chemistry run record")
    if digest({key: value for key, value in saved.items() if key != "sha256"}) != saved["sha256"]:
        raise ValueError("run record digest mismatch")

    session = saved["session"]
    config, report = session["config"], session["report"]
    if session["schema"] != "rc3-session/v1" or not supported(config):
        raise ValueError("unsupported run record model")
    checkpoint = session["checkpoint"]
    identity = checkpoint["payload"]
    if (digest(identity) != checkpoint["sha256"] or identity["config"] != digest(config) or
            identity["tick"] != report["tick"]):
        raise ValueError("run record checkpoint identity")
    metadata = saved["provenance"]
    adapter = metadata["adapter_sha256"]
    if (not isinstance(adapter, str) or len(adapter) != 64 or
            any(ch not in "0123456789abcdef" for ch in adapter) or
            metadata != provenance(session, adapter)):
        raise ValueError("run record provenance mismatch")
    observations = saved["observations"]
    if observations["cadence_ticks"] != cadence(config) or observations["series"] != series(config):
        raise ValueError("run record observation axes")
    points = observations["samples"].copy()
    if not points or points[-1] != sample(config, report):
        raise ValueError("run record endpoint mismatch")
    if report["tick"] % cadence(config) and report["tick"] != observations["from_tick"]:
        points.pop()
    history = {"from_tick": observations["from_tick"], "samples": points}
    validate_history(history, config, report)
    return session, history
