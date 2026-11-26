# Scene-bound inert-face heat exchange

The optional SR3 host binds the verified SR1 static `sr_block/x_minus` region to
PhysicsSim's existing native inert-object heat substate. It reuses the existing
Fire/Fluid `Framework`, exact `core_sim` schedule and SQLite transaction. It adds
no separate solver participant, acceptance ledger or general process launcher.

The fixed fixture is a 25 cm grid-aligned block at `[.375,.375,.0625]` to
`[.625,.625,.3125]` m, identity right-handed Z-up SI coordinates. The x-minus
face has area .0625 m² and 32 fluid support cells across a .125 m depth.
The authored law has h=2 W/(m² K), C=10 J/K and initial object temperature 300 K.
These are prescribed model parameters, not measured material properties.

The obstacle remains insulated for the gas diffusion operator. The explicit
inert-object law exchanges heat with the adjacent finite gas support; it is a
nonlocal h/C model, not a resolved solid-conduction boundary. The native signed
`gas_to_object_j` receipt is the actual consumed transfer and equals the object's
change in stored energy, including its temperature correction.

Fire advances .02 s steps, gas/object .005 s steps, with .1 s joint windows over
1.2 s. The object shares the gas clock and accepted substate. Existing native
Fire heat/smoke deposition and prior accepted wind return retain their contracts.
Particle remains a retained SR2 observer and Ball a retained diagnostic; neither
writes into this live SR3 run. A separate ThermalSim participant is not admitted.

## Headless operations

For a fresh supported reference run, use the [one-command saved-project preset](scene_runtime_sr4.md#create-a-fresh-firefluid-heat-experiment). For lower-level host qualification, create a descriptor through `scene_runtime.heat_binding.create`, supplying the
verified SR1 experiment/verifier and selected native workers. The descriptor
contains scene/geometry identity, exact region, role map, law and closed native
recipe. `SceneHeat` binds these into the existing journal's frozen identity.
Old generic journals cannot silently acquire this envelope.

```sh
python3 -B scripts/scene_runtime/heat_host.py \
  --descriptor "$DESCRIPTOR" --store "$FRESH_JOINT" init
python3 -B scripts/scene_runtime/heat_host.py \
  --descriptor "$DESCRIPTOR" --store "$FRESH_JOINT" \
  step --revision 0 --operation-id window-0
python3 -B scripts/scene_runtime/heat_host.py \
  --descriptor "$DESCRIPTOR" --store "$FRESH_JOINT" inspect
```

A step requires its accepted predecessor and request identity. Repeating the
same identity returns its original receipt. Conflicting, stale and out-of-order
requests refuse. All source, gas, object, clock and operation state publish in
one existing SQLite transaction. On an unknown response, inspect the same head
and retry the same request; do not generate another request ID.

Descriptors, adapters, recipe helpers, verifier and SR1 payloads are hashed into
the frozen input closure. Changed source or native worker bytes refuse resume.
The native tools must stay at their bound paths. The SR3 evidence retains a
small local worker set and a complete checkpoint at window 6 for further recovery
work. This is local source/toolchain qualification, not power-loss, concurrent
multiwriter or cross-host compatibility proof.

Inspection reports exact rational ticks alongside native seconds, signed object
energy change, consumed Q, gas storage, source input and reservoir fluxes.
`object_stored_j` denotes ΔE from the configured initial object temperature;
it is negative for the hot-object cooling control. It is not an absolute energy
zero. Incoming Fire output and actual delivered/consumed source heat are separate
values. A source-delivery cutoff diverts nominal output outside the gas/object
system; it does not claim Fire extinction.

## Qualification boundary

`tests/test_scene_runtime_sr3.py` uses fresh outputs and fixed limits from
`tests/fixtures/scene_runtime_sr3/limits.json`. It covers the real live recipe,
h=0, signed cooling, source cutoff, packet partitions, independent thermal
reference, separate gas-step refinement, and aligned exchange-period refinement.
The .05 s exchange comparison holds Fire at .01 s for both members; .05 s cannot
be composed from whole .02 s Fire steps. Original .02 s Fire behavior remains a
separate baseline.

The test kills an owned fresh process at an accepted checkpoint, reopens and
continues, simulates a committed operation losing its response, and compares all
13 joint checkpoint digests against uninterrupted execution. Supplemental
admission tests refuse descriptor drift and resealed impossible heat inventories.
The source recipe is not recalibrated to amplify the tens-of-microkelvin signal.

SR4 subsequently added the saved-project inspection and rendering workflow. Moving obstacles, impact response, ignition,
radiation and fracture require their own physical contracts.
