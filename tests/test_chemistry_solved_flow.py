"""Independent diffusion, pressure-driven mixing and closed-flow budgets."""
import copy
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from chemistry_combustion import Combustion, example as chamber_example
from chemistry_combustion_thermo import gas_energy, R
from chemistry_solved_flow import Engine, MASS, SolvedFlow, conserved, example
from chemistry_reactor import digest
from chemistry_workspace import execute

LIBRARY = os.environ.get("CHEMISTRY_MIXTURE_LIBRARY")


def overlap(report):
    rows = report["concentration_mol_m3"]
    return math.fsum(row[0] * row[1] for row in rows) / len(rows)


def balanced_mode(nx, dt):
    config = example(nx=nx, dt=dt)
    oxygen_per_fuel = (MASS[4] - MASS[0]) / (MASS[1] - MASS[4])
    for i, cell in enumerate(config["initial_x"]):
        perturbation = .006 * math.cos(2 * math.pi * (i + .5) / nx)
        fuel = .025 + perturbation
        oxygen = .08 + oxygen_per_fuel * perturbation
        cell.update(fractions=[fuel, oxygen, 0., 0., 1 - fuel - oxygen],
                    pressure_pa=101325.)
    return config


@unittest.skipUnless(LIBRARY, "contained native mixture library required")
class SolvedFlowTests(unittest.TestCase):
    def test_rc8_thermodynamics_and_formation_enthalpy_flux(self):
        engine = Engine(LIBRARY)
        for t in (550., 650., 999.99, 1000.01, 1350.):
            state = conserved([.035, .06, .02, .01, .875], 101325., t, (1., 0., 0.))
            recovered, pressure, _ = engine.fields(state)
            self.assertAlmostEqual(recovered, t, delta=2e-8)
            self.assertAlmostEqual(pressure, 101325., delta=2e-6)
        left = conserved([.035, .00, .02, .01, .935], 101325., 650., (.2, 0., 0.))
        right = conserved([.00, .08, .01, .02, .89], 101325., 650., (.2, 0., 0.))
        f, d = engine.face(left, right, .04, .005)
        self.assertAlmostEqual(math.fsum(d[5:]), 0., delta=1e-14)
        h = [(gas_energy([float(i == j) for j in range(5)], 650.) + R * 650.) / MASS[i]
             for i in range(5)]
        self.assertAlmostEqual(d[4], math.fsum(a * b for a, b in zip(d[5:], h)), delta=1e-6)
        self.assertAlmostEqual(f[4] - d[4], .2 * (left[4] + 101325.), delta=2e-6)
        self.assertAlmostEqual(math.fsum(f[5:]), f[0], delta=1e-14)

    def test_passive_fourier_mode_and_refinement(self):
        errors = []
        for nx, dt in ((8, 2e-6), (16, 1e-6), (32, .5e-6)):
            config = balanced_mode(nx, dt)
            model = SolvedFlow(LIBRARY, config)
            steps = round(.00016 / dt)
            before = model.report()["concentration_mol_m3"][:nx]
            model.advance(steps)
            result = model.report()
            basis = [math.cos(2 * math.pi * (i + .5) / nx) for i in range(nx)]
            amplitude = lambda rows: math.fsum(row[0] * x for row, x in zip(rows, basis))
            damping = amplitude(result["concentration_mol_m3"][:nx]) / amplitude(before)
            length = config["length_m"][0]
            d = config["diffusion_m2_s"]
            discrete = (1 - 4 * d * dt / (length / nx)**2 * math.sin(math.pi / nx)**2)**steps
            continuum = math.exp(-d * (2 * math.pi / length)**2 * result["time_s"])
            self.assertAlmostEqual(damping, discrete, delta=2e-9)
            self.assertLess(result["solved_flow"]["max_speed_m_s"], 1e-8)
            errors.append(abs(damping - continuum))
        self.assertGreater(errors[0] / errors[1], 3.4)
        self.assertGreater(errors[1] / errors[2], 3.4)
        print("passive Fourier continuum amplitude errors", errors)

    def test_separated_passive_mixing_restart_and_refusal(self):
        config = example()
        full = SolvedFlow(LIBRARY, config)
        self.assertEqual(overlap(full.report()), 0.)
        full.advance(120)
        result = full.report()
        self.assertGreater(overlap(result), .01)
        self.assertGreater(result["solved_flow"]["max_speed_m_s"], .05)
        self.assertEqual(result["totals_mol"][2:4], [0., 0.])
        self.assertLess(max(map(abs, result["species_budget_residual_mol"])), 1e-12)
        self.assertLess(abs(result["solved_flow"]["energy_residual_j"]), 1e-9)
        earlier = SolvedFlow(LIBRARY, config)
        earlier.advance(43)
        saved = json.loads(json.dumps(earlier.checkpoint()))
        resumed = SolvedFlow(LIBRARY, config)
        resumed.restore(saved)
        resumed.advance(77)
        self.assertEqual(full.checkpoint(), resumed.checkpoint())
        self.assertEqual(result, resumed.report())
        invalid = SolvedFlow(LIBRARY, dict(config, dt_s=.001))
        before = invalid.checkpoint()
        with self.assertRaisesRegex(ValueError, "CFL"):
            invalid.advance(2)
        self.assertEqual(before, invalid.checkpoint())
        with self.assertRaisesRegex(ValueError, "identity"):
            SolvedFlow(LIBRARY, dict(config, diffusion_m2_s=0.)).restore(saved)

        # Zero physical diffusion at a stationary composition contact.
        no_diffusion = copy.deepcopy(config)
        no_diffusion["diffusion_m2_s"] = 0.
        for cell in no_diffusion["initial_x"]:
            cell["pressure_pa"] = 101325.
        contact = SolvedFlow(LIBRARY, no_diffusion)
        contact.advance(120)
        self.assertLess(overlap(contact.report()), 1e-12)
        print("separated passive overlap and max speed", overlap(result),
              result["solved_flow"]["max_speed_m_s"])


    def check_budget(self, report):
        self.assertLess(max(map(abs, report["species_budget_residual_mol"])), 1e-12)
        self.assertLess(max(map(abs, report["combustion"]["element_residual_mol"])), 1e-12)
        flow = report["solved_flow"]
        self.assertLess(abs(flow["mass_residual_kg"]), 1e-13)
        self.assertLess(max(map(abs, flow["momentum_residual_kg_m_s"])), 1e-13)
        self.assertLess(abs(flow["energy_residual_j"]), 1e-9)
        self.assertLess(abs(flow["thermo_reconstruction_residual_j"]), 1e-9)

    def test_reaction_matches_the_sealed_benchmark_on_uniform_flow(self):
        config = dict(example(), rate_m3_mol_s=.2)
        fractions = [.035, .08, 0., 0., .885]
        uniform = dict(fractions=fractions, pressure_pa=101325., temperature_k=650.)
        config["initial_x"] = [uniform] * config["n"][0]
        model = SolvedFlow(LIBRARY, config)
        total_volume = math.prod(config["length_m"])
        initial_mol = model.report()["totals_mol"]
        chamber = Combustion(dict(chamber_example(), initial_mol=initial_mol,
                                 volume_m3=total_volume, dt_s=config["dt_s"]))
        model.advance(120)
        chamber.advance(120)
        report = model.report()
        reference = chamber.report()
        self.assertAlmostEqual(report["extent_mol"][0], reference["extent_mol"][0],
                               delta=1e-14)
        self.assertAlmostEqual(report["combustion"]["temperature_k"],
                               reference["combustion"]["temperature_k"], delta=2e-8)
        self.check_budget(report)

    def test_separated_reaction_products_and_file_restart(self):
        config = dict(example(), rate_m3_mol_s=.2)
        full = SolvedFlow(LIBRARY, config)
        self.assertEqual(full.report()["totals_mol"][2:4], [0., 0.])
        full.advance(120)
        report = full.report()
        extent = report["extent_mol"][0]
        self.assertGreater(extent, 1e-10)
        self.assertAlmostEqual(report["totals_mol"][2], extent, delta=1e-14)
        self.assertAlmostEqual(report["totals_mol"][3], 2 * extent, delta=1e-14)
        axial = [c[2] for c in report["concentration_mol_m3"][:16]]
        self.assertGreater(min(axial[i] for i in (0, 7, 8, 15)), 1e-6)
        self.assertLess(axial[3], .05 * max(axial))
        self.assertLess(axial[11], .05 * max(axial))
        self.check_budget(report)

        def worker(action, **args):
            return execute(LIBRARY, dict(token=7, action=action, args=args))["session"]

        with tempfile.TemporaryDirectory() as directory:
            initial = Path(directory) / "config.json"
            saved = Path(directory) / "saved.json"
            initial.write_text(json.dumps(config))
            state = worker("open", path=str(initial))
            state = worker("advance", session=state, steps=43)
            worker("save", session=state, path=str(saved))
            reopened = worker("open", path=str(saved))
            self.assertEqual(state, reopened)
            resumed = worker("advance", session=reopened, steps=77)
            self.assertEqual(full.checkpoint(), resumed["checkpoint"])
            self.assertEqual(report, resumed["report"])

        corrupt = full.checkpoint()
        corrupt["payload"]["extent_density_mol_m3"][0] += .1
        corrupt["sha256"] = digest(corrupt["payload"])
        before = full.checkpoint()
        with self.assertRaisesRegex(ValueError, "stoichiometric"):
            full.restore(corrupt)
        self.assertEqual(before, full.checkpoint())

        # A late numerical refusal after an active reaction half step
        # must publish neither revised composition nor revised extent.
        uniform = dict(fractions=[.035, .08, 0., 0., .885],
                       pressure_pa=101325., temperature_k=650.)
        invalid = SolvedFlow(LIBRARY, dict(config, dt_s=.001, initial_x=[uniform] * 16))
        before = invalid.checkpoint()
        with self.assertRaisesRegex(ValueError, "CFL"):
            invalid.advance(1)
        self.assertEqual(before, invalid.checkpoint())


if __name__ == "__main__":
    unittest.main()
