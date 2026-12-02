# Saved scene experiment workflow

SR4 is an optional source-checkout workflow in PhysicsSim. Open one saved
experiment in the native app, inspect the static `sr_block` and six face
regions at exact accepted times, explicitly resume the Fire/Fluid host, and
render retained states. It uses the existing native UI host, exact clock,
conservative gas/object heat substate and joint SQLite journal.

## Create a fresh Fire–Fluid heat experiment

From the CodeWork workspace root, create the reference experiment with one command. Choose a fresh project directory.

```sh
python3 -B _worktrees/physics_sim_main_edit/scripts/scene_runtime/run.py --operation create --preset fire-fluid-heat --project _private_workspace_artifacts/agent_runs/heat-project
```

Success returns `status=passed`, `inspection.head=0`, zero elapsed ticks, and zero cumulative gas-to-object heat. The host initializes both native states and writes a new joint journal, descriptor and project manifest. It reuses the qualified stationary block, recorded observers and strict local workers. Creation requires these inputs to remain available at their qualified paths. The preset accepts the fixed x-minus face, law and geometry. Existing project directories refuse creation. If the reply is lost, inspect that destination before trying again.

### Advance, inspect and render the first window

For a complete run, use the blocks below in one Bash session from the **CodeWork workspace root**. They include the same creation command with a unique run directory. The native solver retains its attempt evidence under `native-attempts` for this run.

```bash
set -eu
ws=$(pwd -P)
reader="$ws/_worktrees/physics_sim_main_edit/scripts/scene_runtime/run.py"
test -f "$reader"
runs="${CODEWORK_TASK_ROOT:-$ws/_private_workspace_artifacts/agent_runs}"
mkdir -p "$runs"
run=$(mktemp -d "$(cd "$runs" && pwd -P)/heat.XXXXXX")
echo "Run directory: $run"
export PHYSICS_SIM_EXPERIMENT_ROOT="$run/native-attempts"
project="$run/project"
python3 -B "$reader" --operation create --preset fire-fluid-heat --project "$project" --response "$run/initial.json"
```

Advance one exchange window using predecessor 0. Keep the same project, predecessor and request ID if a reply is lost. Response files are create-only, so use a new response filename on replay.

```bash
python3 -B "$reader" --project "$project" --operation resume --expected-head 0 \
  --request-id heat-window-1 --response "$run/advanced.json"
python3 -B "$reader" --project "$project" --operation inspect --time-ticks 20 \
  --region sr_block/x_minus --response "$run/selected.json"
```

At revision 1, the face has consumed approximately 0.152498 µJ in 20/200 s. In `selected.json`, read `inspection.observation.gas_to_object_consumed_j` (joules). The accepted state is ready to inspect here.

To render that state, continue in the same shell:

```bash
ray="$ws/_worktrees/ray_tracing_main_edit/build/toolchains/clang/$(uname -m)/tools/cli/ray_tracing_render_headless"
test -x "$ray"
python3 -B "$reader" --project "$project" --operation render --revision 1 \
  --renderer "$ray" --output "$run/view-r1" --response "$run/rendered.json"
```

Open `view-r1/render/frames/frame_0000.bmp` under the printed directory. The accepted receipt, selected physical state and render must carry the same checkpoint digest. `render.physics_unchanged` is true and the project head remains 1. Rendering requires at least one completed exchange. To continue, reopen the project, read its head, and use a new request ID for the next physical window.

## Reopen, render and resume the reference midpoint

This example uses the reference project saved at head 6. Run the blocks in one Bash session from the PhysicsSim source checkout. Set `PROJECT` to the physical absolute path of the retained directory containing `experiment.json`. For rendering, set `RAY_BIN` to the compatible optiC headless executable. The CodeWork simulation starter supplies both paths. Inspection needs only the project and the Python reader.

### Open a relocated copy

```bash
set -e
reader="$PWD/scripts/scene_runtime/run.py"
test -f "$reader" && test -f "${PROJECT:?set PROJECT}/experiment.json"
runs="${CODEWORK_TASK_ROOT:-$PWD/tmp}"
mkdir -p "$runs"
runs=$(cd "$runs" && pwd -P)
run=$(mktemp -d "$runs/sr4-review.XXXXXX")
echo "Review directory: $run"
relocated="$run/relocated"
working="$run/working"
scene() { python3 -B "$reader" --project "$1" "${@:2}"; }
scene "$PROJECT" --operation save --output "$relocated" --response "$run/saved.json"
scene "$relocated" --operation inspect --time-ticks 100 --region sr_block/x_minus \
  --response "$run/selected.json"
```

Open the JSON response. Expect `status=passed`, `inspection.head=6`, `selected_revision=5` and `observation.time_ticks=100` at 200 ticks/s (0.5 s). `physical_state_digest` identifies the selected state. `times` lists all available revisions. Save makes an independent snapshot of the full journal, including head 6. Use a new destination for each copy.

### Render the selected state

```bash
test -x "${RAY_BIN:?set RAY_BIN to the optiC headless executable}"
shasum -a 256 "$relocated/joint/joint.sqlite3" > "$run/before-render.sha256"
scene "$relocated" --operation render --revision 5 --renderer "$RAY_BIN" \
  --output "$run/view-r5" --response "$run/rendered.json"
shasum -a 256 -c "$run/before-render.sha256"
scene "$relocated" --operation inspect --response "$run/after-render.json"
```

Open `view-r5/render/frames/frame_0000.bmp` under the printed review directory. The corresponding `view-r5/observation.json` records the renderer and journal hashes. In `rendered.json`, verify that `render.revision` is 5 and `render.checkpoint_digest` equals the selected digest. The checksum check prints `OK`, and the fresh head inspection still reports 6. Render accepts a completed exchange and a fresh output directory. A failed attempt can leave output there; keep it for diagnosis and choose a fresh destination for another observation.

### Advance only the working copy

```bash
scene "$relocated" --operation save --output "$working" --response "$run/working-head.json"
python3 -B -c 'import json,sys; assert json.load(open(sys.argv[1]))["inspection"]["head"] == 6' "$run/working-head.json"
request=$(python3 -B -c 'import uuid; print(uuid.uuid4().hex)')
printf '%s\n' "$request" > "$run/resume-from-6.id"
scene "$working" --operation resume --expected-head 6 --request-id "$request" \
  --response "$run/resumed.json"
scene "$working" --operation inspect --response "$run/working-after.json"
```

The working copy advances one joint window. Expect `receipt.revision=7`, `receipt.time_ticks=140` and `ticks_per_second=200`. Its `checkpoint_digest` must equal the freshly inspected `physical_state_digest`. For this exact reference producer the revision-7 digest is `7b93b0d8042d042361dc5d81c5a56907d262308b3d9828b05f72265c0a0c516a`. When comparing a saved receipt with a reference, match its output revision; a filename may identify the predecessor. Reopen the relocated copy to find head 6. Keep the working directory to continue from 7.

The host checks Fire, Fluid and clock executables at the paths in `exchange.json → configuration` against the saved binding in `experiment.json`. It also verifies the original scene, verifier, source and inputs. If a dependency is missing or changed, retain the refusal and use the saved reader until the exact producer is available. Never adjust a descriptor or substitute a same-version executable to pass admission.

If the resume reply is lost, inspect **the same working directory**. Recover the ID from `resume-from-6.id` and repeat the same resume with predecessor **6**. Use stdout or a fresh `--response` path. Exact replay returns the original receipt. Response files are create-only, so a response-file error alone cannot tell you whether the physical step committed.

## Open the native saved-project window

Launch the compatible source-built PhysicsSim executable with the relocated directory. Set the renderer environment variable before launch to enable the **Render saved state** button.

```sh
PHYSICS_SIM_SCENE_RENDERER="$RAY_BIN" "$PHYSICS_BIN" --scene-experiment "$relocated"
```

If a source build is needed, select a fresh caller-owned `BUILD_DIR`, run `make BUILD_DIR="$BUILD_DIR" clang-build` from the checkout and set `PHYSICS_BIN="$BUILD_DIR/bin/physics_sim"`.

The saved experiment entry point is `experiment.json`. Open its containing
directory. The native window also accepts a dropped directory or an entered
path. Click the path field and use Command-A to clear it before typing.
Opening is read-only. Previous, Next and Latest saved select accepted physical
states. Pick the block, choose a named face, and switch between visual/collision,
native fluid occupancy, thermal support and gas energy sections. The section
is X-Z at y=.53125 m. The mesh and collision outlines coincide for this fixed
aligned profile; coloured support cells are a different representation.

Advance window is explicit and available only at the latest accepted state.
Each advance carries an accepted predecessor and unique request identity.
The source, gas, object and exact clocks publish through the existing joint
transaction. A refused operation keeps the previous accepted state visible.
Save copy to path creates a complete, independent directory and never
replaces an existing destination. To continue the copy in the window, open its directory, select **Latest saved**, then **Advance window**. Saving alone leaves the current project selected.

## Create a project from an existing checkpoint

This profile has 12 windows, a 200 Hz exact timebase and accepted snapshots
every 20 ticks. `--revision` is an alternative to `--time-ticks`. Fractional,
missing or out-of-range observations refuse; neither seeking nor rendering
integrates the solvers. Resume advances one joint window. Inspect the same
head/request after an uncertain response and reuse the original request ID;
changing IDs does not resolve an uncertain commit.

To assemble a new saved project from a qualified SR3 reference checkpoint:

```sh
python3 -B scripts/scene_runtime/run.py --project "$FRESH_PROJECT" --operation create \
  --descriptor "$SR3_DESCRIPTOR" --store "$SR3_JOINT" --participants "$PARTICIPANT_MAP"
```

Creation validates through the native host before copying a complete checkpoint.
The project retains the compiled scene, authored inputs, exact descriptor,
source/engine/input identity, all accepted checkpoints and operation receipts,
and the separate SR2/SR1 recorded observer artifacts. Partial publication has no
valid experiment entry point. This bounded profile admits the SR3 reference
recipe; it is not a general scene or solver editor.

## Observation and resume compatibility

Inspection reads only project-local payloads and validates their hashes,
checkpoint chain, operation receipts, exact times, gas/object energy and smoke
mass inventory. It does not require native solver executables. Recorded
particles are available only at their retained source times .9--1.2 s and
remain the separate SR2 branch; they do not consume this SR3 gas history.
The collision result is also a separate diagnostic with its own clock.
A separate Thermal participant is not admitted, and moving boundaries are
disabled. Unsupported participants do not silently become active.

The object is isothermal with prescribed h=2 W/(m2 K), C=10 J/K; heat exchange
belongs only to `sr_block/x_minus`. Stored object energy is a signed change
from the initial state. Incoming source heat and actual delivered heat are
separate diagnostics. Smoke mass is reported in kg (native UI uses micrograms
for stored smoke). Fluid kinetic energy is an existing diagnostic, not a new
reciprocal scene-wide momentum ledger.

Relocating or restoring the project preserves readback. Resume additionally
requires the original verified SR3 source, tools and input closure at its bound
paths. The descriptor is not rewritten to accept changed engine bytes or paths.
If those dependencies are unavailable, saved inspection still works and
advancement refuses. Portable engine packaging, engine migration, cross-host
execution and power-loss qualification are separate work.

## Exact-state rendering

```sh
python3 -B scripts/scene_runtime/run.py --project "$PROJECT" --operation render \
  --revision 6 --renderer "$RAY_BIN" --output "$FRESH_OBSERVATION"
```

The existing optiC preflight and image-export CLI renders a 320x240 still.
The native UI Render saved state button uses the renderer selected for its
session through `PHYSICS_SIM_SCENE_RENDERER`. Its outputs live in create-only
`observations/` directories in the saved project. The Rendered image view shows
the completed image; seeking invalidates that preview so another physical time
cannot inherit a stale picture. Saved copies retain these observations.

The exporter consumes the exact accepted native smoke field, using the existing
cell-centred optical mapping and float32 VF3D carrier. It does not amplify
concentration. The same SR1 mesh remains stationary at every gas snapshot; its
independent collision diagnostic is held at its own tick zero. Object heat is
shown numerically, with material colour unchanged: the reference warms only
41.780449 microkelvin over 1.2 s. Images are observations, not a thermal camera
or calibrated smoke-visibility proof. No fractional gas/contact reconstruction,
shutter composition or extra particle feedback is implied.

The existing Growth exporter source and compatible renderer are needed for a
new render; native Fire/gas/clock executables are not invoked. The observation
records the accepted checkpoint, project identity, render request and tool hash.
Rendering checks that the physical journal and renderer bytes remain unchanged.

For a saved project produced on the Linux PC, follow the heat campaign operator guide at `bin/fire_fluid_campaign/scene_heat_pc.md` from the CodeWork workspace root. Its local render command selects the trusted Mac Growth checkout for the exporter. The equivalent reader option is `--observer-growth-root`. The journal and its original Linux producer binding stay intact.

## Verification

`tests/test_scene_runtime_sr4.py --project <midpoint-project> --reference
<complete-SR3-store> --output <fresh-proof>` verifies admission, independent
readback, exact time/region selection, unsupported requests, missing-engine
faults, immutable observations, save/reopen and complete resume parity.
Native UI proofs drive the actual shared SDL controls and the same CLI actions.
See the retained SR4 report for the exact source-candidate qualification and
remaining installed/release boundaries.
