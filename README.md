Local UI package and visual review: [qualification](docs/ui_package_visual_review.md).

# kinetiC (`physics_sim`)

In the prepared CodeWork workspace, [create or reopen a saved Fire–Fluid heat experiment](docs/scene_runtime_sr4.md).
Start the creation recipe at the CodeWork root. For the saved reference experiment, open `skills/headless-operations/references/simulation_quick_start.md` from that root and follow “1. Inspect the saved block at 0.6 seconds.” It sets the project and renderer paths and switches to the PhysicsSim Main Edit checkout. Run the guide’s reopen, render and resume commands from that checkout root. Only resume needs the exact producer.

`kinetiC` is the packaged desktop product for the `physics_sim` program. It is
an SDL-based desktop sandbox for interactive fluid, particle, rigid-body, and
structural experiments. The current app boots into a scene menu where you can
choose a simulation mode, edit presets, run interactive sessions, or launch
headless export batches for the fluid-oriented modes.

Identity note:

- public product name: `kinetiC`
- repository/program key: `physics_sim`
- launcher, binary, log, and source-level contracts still use `Physics Sim` or
  `physics_sim` identifiers where those are part of the current technical
  surface

## Current modes

- `Box`: bounded fluid sandbox with smoke density, velocity brushes, preset emitters, particle overlays, and object-mask interaction.
- `Wind`: flow-through variant of the fluid runtime tuned for obstacle and boundary experiments.
- `Water`: first standalone Water Basin scaffold with a normalized water-level
  setting, interior bottom-layer 3D volume seeding, standard VF3D/VF3H export,
  and first-pass water heightfield sidecars.
- `Structural`: beam/node structural visualization with its own runtime controller, editor flow, overlay system, and solver controls.

Fluid-oriented modes share the scene menu, preset system, export pipeline, and scene-controller loop. Structural mode uses the same top-level menu entry point but switches into a dedicated structural controller/runtime path instead of the fluid headless/export path.

## Build and run

```bash
make
./physics_sim
```

Packaging and Desktop refresh flows produce `kinetiC.app`; see
`docs/desktop_packaging.md`.

Compiler-units dual-toolchain contract:

PhysicsSim first-party runtime sources use the portable spellings from
`<fisics/extensions.h>` (`FISICS_DIM` and `FISICS_UNIT`). They expand to
fisiCs attributes under the fisiCs driver and to empty annotations under the
ordinary Clang build, so both lanes compile the same source without warning
suppressions.

```bash
make clang-build
make fisics-build
make dump-sema
make dump-sema-runtime-3d-solver-step
make dump-sema-fluid2d
make dump-sema-rigid2d
make dump-sema-rigid2d-collision
make dump-sema-structural-runtime
make dump-sema-particles2d
make dump-sema-structural-solver
make dump-sema-atmospheric-field
make dump-sema-object-manager
make dump-sema-soft-body
make dump-sema-runtime-fields-2d
make dump-sema-runtime-backend-2d
make dump-sema-runtime-backend-3d-emitters
make dump-sema-runtime-backend-3d-runtime
make dump-sema-runtime-backend-3d-obstacles
make dump-sema-runtime-emitter
make dump-sema-runtime-obstacle
make test-rigid2d-collision-contract
make test-sim-runtime-backend-2d-runtime-fields-contract
make test-sim-runtime-backend-2d-contract
make test-sim-runtime-backend-3d-emitter-contract
make test-sim-runtime-backend-3d-attached-emitter-contract
make test-sim-runtime-backend-3d-obstacle-contract
make test-sim-runtime-emitter-contract
make test-sim-runtime-obstacle-contract
make toolchain-contract
make package-desktop
make PACKAGE_TOOLCHAIN=fisics package-desktop
```

- `make` and `make clang-build` keep the normal Clang build as the default path.
- `make fisics-build` builds the same program through `fisiCs` with the
  `physics-units` overlay enabled.
- `make dump-sema` writes a semantic dump for the retained-scene projection
  seam under `build/fisics/`.
- `make dump-sema-runtime-3d-solver-step` writes a second semantic dump for the
  first `3D` solver-step math seam under `build/fisics/`.
- `make dump-sema-fluid2d` writes a third semantic dump for the legacy `2D`
  fluid solver seam under `build/fisics/`.
- `make dump-sema-rigid2d` writes a fourth semantic dump for the rigid-body
  solver seam under `build/fisics/`.
- `make dump-sema-rigid2d-collision` writes a fifth semantic dump for the
  deeper rigid-body collision/impulse seam under `build/fisics/`.
- `make dump-sema-structural-runtime` writes a sixth semantic dump for the
  structural dynamic-runtime integrator seam under `build/fisics/`.
- `make dump-sema-particles2d` writes a seventh semantic dump for the `2D`
  particle integrator seam under `build/fisics/`.
- `make dump-sema-structural-solver` writes an eighth semantic dump for the
  structural static solver seam under `build/fisics/`.
- `make dump-sema-atmospheric-field` writes a ninth semantic dump for the
  atmospheric density/wind field generator seam under `build/fisics/`.
- `make dump-sema-object-manager` writes a tenth semantic dump for the rigid
  object-manager seam under `build/fisics/`.
- `make dump-sema-soft-body` writes an eleventh semantic dump for the soft-body
  spring-network/constraint seam under `build/fisics/`.
- `make dump-sema-runtime-fields-2d` writes a twelfth semantic dump for the
  `2D` backend runtime-fields/emitter seam under `build/fisics/`.
- `make dump-sema-runtime-backend-2d` writes a thirteenth semantic dump for the
  adjacent `2D` backend host/runtime seam under `build/fisics/`.
- `make dump-sema-runtime-backend-3d-emitters` writes a fourteenth semantic
  dump for the `3D` scaffold emitter application seam under `build/fisics/`.
- `make dump-sema-runtime-backend-3d-runtime` writes a fifteenth semantic dump
  for the `3D` scaffold runtime region-step seam under `build/fisics/`.
- `make dump-sema-runtime-backend-3d-obstacles` writes a sixteenth semantic
  dump for the `3D` scaffold obstacle enforcement/materialization seam under
  `build/fisics/`.
- `make dump-sema-runtime-emitter` writes a seventeenth semantic dump for the
  emitter support seam under `build/fisics/`, covering resolved `position_z`,
  resolved `radius`, and the `3D` world-space-to-grid placement bridge under
  `src/app/`.
- `make dump-sema-runtime-obstacle` writes an eighteenth semantic dump for the
  obstacle support seam under `build/fisics/`, covering obstacle contract
  policy, source-footprint routing, and domain-face slab bounds under
  `src/app/`.
- `make test-rigid2d-collision-contract` validates the deeper rigid-body
  collision lane directly: typed restitution thresholding, typed penetration
  bias velocity, and typed tangent-speed/friction response at the manifold
  seam.
- `make test-sim-runtime-backend-2d-runtime-fields-contract` validates the
  current bounded `2D` runtime-fields lane directly: zero-`dt` emitter no-op
  handling, free-emitter density/velocity injection, and attached-object
  emitter footprint injection into the fluid field, plus moving-obstacle mask
  and obstacle-velocity bridge writes.
- `make test-sim-runtime-backend-2d-contract` validates the first bounded
  backend-host lane directly: zero-`dt` boundary-flow no-op handling,
  positive-`dt` boundary emission into the field, and object-motion velocity
  injection through the backend host seam.
- `make test-sim-runtime-emitter-contract` validates the bounded emitter
  support seam directly: normalized direction handling, sanitized placement
  defaults, and `3D` placement/radius-to-cell conversion through
  `src/app/sim_runtime_emitter.c`.
- `make test-sim-runtime-obstacle-contract` validates the bounded obstacle
  support seam directly: default storage/compatibility policy, source
  footprint routing, and domain-face slab bounds through
  `src/app/sim_runtime_obstacle.c`.
- `make test-sim-runtime-backend-3d-emitter-contract` validates the bounded
  free-emitter `3D` scaffold lane directly: volumetric write coverage, tiny
  transport behavior, scene-up rise, and emitted-mass stability.
- `make test-sim-runtime-backend-3d-attached-emitter-contract` validates the
  bounded attached-emitter `3D` scaffold lane directly: object/import
  occupancy, surface patch/shell routing, heated-obstacle release, thermal
  lift, and world-footprint stability.
- `make test-sim-runtime-backend-3d-obstacle-contract` validates the bounded
  `3D` scaffold obstacle lane directly: occupancy/slice sync, boundary
  enforcement, live solver coupling, and brick-local obstacle authority.
- `make test-soft-body-contract` validates the current soft-body reference lane:
  node/spring storage, pinned-node behavior, gravity, spring pull response, and
  rest-length plus triangle-area preservation through iterative constraint
  relaxation.
- `make package-desktop` packages the Clang binary by default so normal desktop
  expectations do not change.
- `make PACKAGE_TOOLCHAIN=fisics package-desktop` packages the `fisiCs` build
  explicitly when compiler-overlay validation is the goal.

Useful build targets:

```bash
make vf2d_pack_tool
make vf2d_dataset_tool
make physics_trace_tool
make test-volume-frames-3d-export-contract
make test-volume-frames-3d-tiny-parity-contract
make test-water-mode-contract
make test-water-surface-artifacts-contract
make test-physics-sim-headless-water-mode
make test-fast
make package-linux-worker-dry-run
make run-headless-smoke
make visual-harness
make visual-artifact
make test-stable
make test-legacy
make test-manifest-to-trace-export
make test-vf2d-pack-dataset-parity
```

Linux worker packages must be built on a native Linux host whose architecture
matches `LINUX_WORKER_PLATFORM`; no cross-compilation toolchain is configured.
The package validator checks ELF machine identity, exact platform/capability
metadata, and the binaries' maximum required GLIBC symbol version before an
archive can be treated as a worker candidate. The default fleet ceiling is
GLIBC 2.39 (`LINUX_WORKER_MAX_GLIBC=2.39.0`).

`test-fast` is the smallest deterministic non-GUI lane for common source
changes. It uses checked-in fixtures only and excludes headless integration,
package, local-system/private-path, long visual/video, and remote-worker probes.
Use `test-stable` when a change crosses runtime-scene, editor, Water/Wind,
runtime-mesh, export, or broader integration surfaces.

`visual-harness` is build-only readiness. `visual-artifact` is the R6
source-run image proof: it writes a validated Wind projection BMP under the
ignored `visual_artifacts/` root and prints the final artifact path. See
`docs/visual_artifact.md`.

## Directory guide
- `src/` – runtime implementation files grouped by subsystem (app state/controllers, command bus, physics solvers, renderer, input, timing, config loader). Headless/quality helpers live under `src/app/quality_profiles.c` and hook into the menu.
- `include/` – public headers that mirror the structure of `src/` so other modules can include interfaces without touching implementation details.
- `config/` – tracked default configuration and reference assets. Edit `app.json` to define default window/grid/timing/fluid constants and command budget baselines.
- `config/objects/` – canonical ShapeAsset JSON files (flattened polylines only). The sim loads every `*.asset.json` here into the shared asset library at startup. Legacy `import/*.json` from the line-drawing tool can be auto-converted via the picker or `shape_asset_tool`. Set `SHAPE_ASSET_DIR=/path/to/shared/assets/shapes` to load from the unified asset folder instead of this local directory.
- `config/custom_preset.txt` – tracked default preset seed used as fallback when runtime state has not been created yet.
- `data/runtime/` – runtime-persisted mutable state (ignored): `app_state.json` and `custom_preset.txt`.
- `config/structural_*.txt` – structural test scenes and preset references used by the structural runtime/editor path.
- `build/` – intermediate objects generated by `make` (ignored when cleaning; no README required).
- `makefile` – single target that builds the `physics_sim` binary in the root.
- `export/volume_frames/` – planar runs still emit raw `.vf2d` plus legacy `VFHD` `.pack`, while authoritative volumetric `3D` runs now auto-route to raw `.vf3d` plus `VF3H` `.pack` with density, velocity `x/y/z`, pressure, `solid_mask`, truthful `manifest.json`, and `scene_bundle.json` metadata for downstream handoff. The `vf2d` reader in `export/volume_frames.h` still understands legacy planar files for backward compatibility.

## Public vs private docs

This repository keeps public usage and implementation references in the repo lane. Private planning docs and internal execution notes are stored in the top-level CodeWork private docs bucket instead of this repository:

- Public docs start point in this repo:
  - `docs/README.md`
- `../docs/private_program_docs/physics_sim/`

## Shared Diagnostics Tooling
- `make vf2d_pack_tool` converts a `.vf2d` frame into `.pack` via shared `core_pack`.
- `make vf2d_dataset_tool` emits a CoreDataset JSON sidecar for a frame using shared `core_data`.
- `make physics_trace_tool` emits trace `.pack` artifacts from `manifest.json` via shared `core_trace`.

## Current 3D Volume Export State
- Producer-side truthful `3D` export is complete through `PSBU-11D`.
- When runtime authority is truly volumetric `XYZ`, export now writes sibling `vf3d` artifacts instead of silently downcasting to planar `vf2d`.
- The frozen first-pass `3D` contract carries:
  - raw `.vf3d`
  - additive `VF3H` `.pack`
  - arrays for density, velocity `x/y/z`, pressure, and `solid_mask`
  - truthful `manifest.json` / `scene_bundle.json` metadata with `frame_contract=vf3d` and `space_mode=3d`
- Focused proof coverage now includes:
  - `make test-volume-frames-3d-export-contract`
  - `make test-volume-frames-3d-tiny-parity-contract`
- Downstream `ray_tracing` ingest and first-pass volume rendering are the next boundary; that consumer work is not landed in this repo yet.

## Current Retained-Scene Catalog State
- The `3D` menu/editor scene catalog now follows the configured `Input Root` live instead of requiring a relaunch.
- Catalog discovery scans multiple roots in order:
  - the selected input root directly
  - `<input-root>/scenes`
  - `<input-root>/samples`
  - the default shipped sample lane
  - the default runtime user-scene lane
- Runtime-scene discovery accepts:
  - flat runtime-scene `.json` files
  - scene directories that contain `scene_runtime.json`
- Discovery intentionally ignores bundle/helper files such as `manifest.json`, `scene_bundle.json`, and `scene_authoring.json` when they appear as flat siblings.

Current trace lanes emitted by `physics_trace_tool`:
- sample lanes: `frame_dt`, `solver_iterations`, `density_avg`
- marker lane: `events` (`trace_start`, `trace_end`)

As of 2026-03-10 (Slice 1), trace-manifest IO in `physics_trace_tool` is standardized on shared `core_io` (`core_io_read_all`, `core_io_path_exists`) while preserving lane/output behavior.
As of 2026-03-10 (Slice 2), trace contract smoke validation is available via:
- `make test-manifest-to-trace-export`
As of 2026-03-10 (Slice 3), VF2D dataset sidecars include additive schema metadata:
- `schema_family=physics_sim_volume_dataset`
- `schema_variant=vf2d`
As of 2026-03-10 (Slice 4), pack+dataset parity validation is available via:
- `make test-vf2d-pack-dataset-parity`

## Execution flow
`src/main.c` loads runtime state from `data/runtime/app_state.json` when present (otherwise falls back to `config/app.json`), then opens the SDL scene menu so you can choose simulation mode, preset slot, quality profile, and optional headless settings.

For `Box` and `Wind` modes, the app then enters `scene_controller_run()`:
1. Builds SDL/timing/render state from `AppConfig` and the selected quality profile.
2. Polls input while accumulating high-frequency brush samples so fluid interaction stays smooth.
3. Applies emitter/object state, drains the command bus, and steps the fluid/particle/object systems through the selected sim-mode hooks.
4. Handles snapshot/export work and renders the current overlays, or skips presentation during headless export runs.

For `Structural` mode, the menu dispatches into `structural_controller_run()` instead:
1. Loads the selected structural scene/preset path.
2. Opens the dedicated structural runtime/editor flow.
3. Runs the structural solver, deformation view, and stress/shear/bending overlays through the structural controller path.

Headless export is intended for the fluid-oriented modes. Structural mode ignores the headless fluid batch settings and runs through its own interactive controller path.

### Default controls
- Mouse drag deposits buffered brush samples: `1` selects the high-density brush, `2` switches to the pure velocity brush.
- `P` toggles pause, `C` clears the field, `E` exports a snapshot, `Esc` exits the sim and returns to the scene menu.
- Overlays: `V` toggles the vorticity overlay, `B` toggles the pressure overlay, `S` toggles velocity vectors, **Shift + S** switches the velocity vector mode (magnitude vs. fixed-length slope field), and `L` toggles the particle flow trails. The HUD reflects the current state of each overlay.
- `kit_viz` path toggles: `K` (density), `J` (velocity), **Shift + V** (vorticity), **Shift + B** (pressure), **Shift + L** (particles).

For the full current keybind set, including structural runtime/editor controls, see `docs/KEYBINDS.md`.

### Scene editor & menu
- Launch the app to enter the SDL scene menu. Custom preset slots are displayed on the left; double-click a slot name to rename it, single-click to select it, and hit **Edit Preset** to open the editor canvas. The menu also exposes active mode switching, grid/quality controls, and headless batch controls for fluid runs.
- In `3D` retained-scene mode, changing `Input Root` refreshes the catalog immediately. Saved scene folders with `scene_runtime.json` can re-enter the normal menu/editor flow without copying them into one hardcoded samples directory first.
- In the editor view, drag emitters to reposition them, drag the arrow handle on jets/sinks to rotate the flow direction, and press `+`/`-` (or the numpad equivalents) to grow/shrink the emitter radius/strength. Density sources render as orange, jets cyan, sinks magenta, and preset objects are editable/rotatable. Double-click the preset title above the canvas to rename it. Canvas code is split into render helpers (`scene_editor_canvas.c`), geometry helpers (`scene_editor_canvas_geom.c`), and hit testing (`scene_editor_canvas_hit.c`) under `src/app/editor/`.
- Large retained scenes now get scene-relative orbit-distance and minimum-zoom limits in the `3D` editor viewport, so wide scene bounds can be framed without hitting the old fixed far-zoom ceiling too early.
- Press `Enter` to apply edits or `Esc` to cancel and return to the menu. The simulation uses the latest edited slot when you click **Start**, and your edits persist via `data/runtime/custom_preset.txt` (fallback seed remains `config/custom_preset.txt`). Enabling headless mode queues a run, keeps the menu window up, and shows live status until it finishes (or you cancel with `Esc`).

### Structural mode

- Structural mode uses its own controller/editor flow under `src/app/structural/`.
- It supports dedicated visualization overlays for axial stress, bending, shear, and combined stress views, along with scaling/gamma/freeze controls.
- Structural presets and test scenes live under `config/structural_*.txt`, and the structural runtime/editor keybinds are documented in `docs/KEYBINDS.md`.

### Solid mask & overlays
- Static and preset obstacles are rasterized into a dedicated solid mask (`scene->obstacle_mask`), and a cached distance transform keeps track of how far each fluid cell is from the nearest solid boundary. The fluid solver enforces no-slip conditions against that mask every major phase, so particles/velocity vectors/pressure overlays all see consistent boundary conditions without recomputing distances each frame.
- Overlays reuse that cached distance map for alpha falloff, which keeps the far-field uncluttered while rendering the high-contrast pressure/vorticity detail near objects.

Adding new systems (particles, rigid bodies, tools, exporters, etc.) should follow this same layout: pair a header in `include/` with implementation under `src/` and describe the module in the directory-level README.

## License

This repository is licensed under Apache License 2.0. See `LICENSE`.

PhysicsSim Main Edit converter publication: `shape_asset_tool` now defaults to
`data/runtime/<stem>.asset.json`; explicit `--out` or `SHAPE_ASSET_DIR` selects
an admitted existing destination parent. The runtime library still loads
`config/objects` or `SHAPE_ASSET_DIR`. Generated conversions require explicit
review/promotion before becoming source assets. See
[shape asset publication](docs/shape_asset_publication.md).

Editor conversion also writes generated assets to `data/runtime` (or an admitted
existing `SHAPE_ASSET_DIR`) and regenerates from input rather than accepting an
existing filename. Configured input roots remain discovery roots. See
[editor import publication](docs/editor_import_publication.md) for path limits,
validation and remaining picker/cache boundaries.

Precision and structural shared UI qualification is complete in Main Edit;
[the owner completion record](docs/precision_structural_shared_ui.md)
describes preserved apply/save/solve policy, native evidence and the remaining
simulation/HUD and F8 SDL-host integration boundaries.

Active simulation/HUD and F8 shared UI qualification is complete in Main Edit.
[Source/native acceptance and remaining boundaries](docs/simulation_inspection_shared_ui.md)
cover preserved compute/export, live command identity, SDL versus Vulkan painting,
legacy structural retirement and later packaged/human acceptance.
