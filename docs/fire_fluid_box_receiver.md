# Local box fire and combustible floor receiver

`scripts/fire_fluid_box_receiver.py` runs a bounded headless scene with six native Growth Fire face states, PhysicsSim atmosphere, and a distinct Growth floor receiver. The box has 0.25 m clearance beneath its underside. The receiver sits downstream on the impermeable floor. The test uses authored demonstration materials and a fixed 16³ gas grid.

The Growth adapter connects coincident nodes on neighboring faces and moves the native heat proxy with an area-weighted, conservative seam update. Each face retains its own fuel state and uses the existing native timed rule. The PhysicsSim adapter deposits metered energy and smoke in gas cells outside each face using the clipped dual-area overlaps. It returns native tangent velocities from the last accepted gas checkpoint.

The `physics_sim_floor_receiver/v1` option under `inert_object` uses the existing exact gas–object pair exchange on a separate floor rectangle. Set axis 2 and side +1. The half-open `floor_bounds_ij` array contains `[i0, j0, i1, j1]` in native cell indices. The support begins at the ground and extends by the declared grid-aligned `support_depth_m`. Admission rejects any support that intersects solid gas cells. The signed gas debit and compensated object temperature use the established inert state schema. The baseline box-face configuration retains its original behavior.

A cold Growth receiver begins with zero burn and heat. The host admits ignition from the previous accepted gas heat receipt when the lumped receiver exceeds the declared temperature rise. Growth converts that rise into an explicit Fire heat proxy and its native rule evolves burn and fuel use. The gas debit is accounted for separately from heat and smoke emitted through subsequent receiver fuel use. The demonstration uses 0.03 J/K receiver heat capacity and a 0.02 K ignition rise. These parameters exercise the feedback path. The resulting ignition times apply to that authored demonstration material.

The two solver states and receiver publish together through the existing bounded checkpoint store. The coupling-clock worker validates the native step counts and phase duration. For a horizon over 32 windows the runner validates contiguous clock segments with the same periods and continues the physical state and clocks across the segment boundary. Run bindings hash the workers and scene adapters. Results are emitted against accepted checkpoint times.

Set `PYTHONPATH` to the CodeWork workspace's `bin` directory so the bounded checkpoint store can use its active-consumer check. Use a macOS Python with `os.waitid` and `WNOWAIT` for the native capture wrapper. Provide absolute paths to the owning Growth source and the fresh worker binaries using `FIRE_FLUID_GROWTH_ROOT`, `FIRE_FLUID_FIRE_WORKER`, `FIRE_FLUID_OPEN_WORKER`, and `FIRE_FLUID_CLOCK_WORKER`.

```sh
python3 -B scripts/fire_fluid_box_receiver.py --output /absolute/fresh/connected --windows 45
python3 -B scripts/fire_fluid_box_receiver.py --output /absolute/fresh/restart --windows 45 --through 6
python3 -B scripts/fire_fluid_box_receiver.py --output /absolute/fresh/restart --windows 45 --fail-window 7
```

The remaining controls select `--variant disconnected`, `wind-off`, `transfer-off`, or `time-half`. Disconnected disables the direct seam route and receiver transfer. Compare it with transfer-off to isolate seam connectivity. Wind-off keeps the gas driving flow while suppressing wind input to Growth. Time-half halves only the gas native step and retains the physical exchange window and Fire timestep. Variants and horizon are bound for the life of each store.

Check the floor-patch analytic reference with `python3 -B tests/test_fire_fluid_floor_receiver.py -v` and a fresh floor-capable worker. Existing inert-face rollback and restart are in `tests/test_inert_checkpoint.py`. The workspace evidence run contains the synchronized replay, per-edge and per-face timeline, and signed ledgers for the controls.

## Matched air-gap and contact fixtures

`scripts/fire_fluid_floor_contact.py` compares gas heating through a 0.125 m air gap with heat conducted from a touching box. The gas worker accepts floor contact through the explicit `physics_sim_grounded_box/v1` solid-box schema. Its lower Z index is exactly zero and the horizontal box bounds stay strictly inside the grid. The underside remains a thermal Growth face with zero fuel. The adapter sends heat and smoke into gas from the other five box faces. A gas receiver support that overlaps the solid is refused.

In the touching fixture, direct exchange debits heat from the underside into a covered floor region. Lateral floor conduction heats an exposed strip adjacent to the box. The existing gas exchange heats a separate exposed strip. A sustained temperature-derived boundary drives unlit native Fire nodes in each heated strip. Native in-plane spread can reach the center between the strips. Floor combustion has its own fuel, heat and smoke ledger. The contact exchange uses demonstration capacities and conductances.

With the explicit worker environment above, use fresh output paths for the geometry and route controls.

```sh
python3 -B scripts/fire_fluid_floor_contact.py gap-footprint --output /absolute/fresh/gap
python3 -B scripts/fire_fluid_floor_contact.py touch-contact --output /absolute/fresh/contact
python3 -B scripts/fire_fluid_floor_contact.py touch-both --half-gas-step --output /absolute/fresh/touch-half
```

The remaining cases are `gap-footprint-off`, `gap-exposed`, `gap-exposed-off`, `touch-gas`, and `touch-off`. The default horizon is 45 exchange windows. Split a run with `--through` and continue against the same output and worker bytes. Run `python3 -B tests/test_fire_fluid_floor_contact.py -v` to verify grounding, contact and the sustained thermal boundary.
