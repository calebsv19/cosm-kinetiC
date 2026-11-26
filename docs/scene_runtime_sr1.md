# SR1 static-block scene experiment

This optional trusted-local headless development tool binds one authored static
block to Ball collision, PhysicsSim gas obstruction and optiC observation. It
does not change the ordinary app, desktop package or solver equations. Particle
admission, live heat exchange and a native experiment UI are later checkpoints.

The default recipe is `tests/fixtures/scene_runtime_sr1/recipe.json`: Z-up SI,
one 25 cm cube on `[.375,.375,.0625]` to `[.625,.625,.3125]` metres, unit scale,
no hierarchy or animated target pose. `sr_block` / `sr_inert` and six named
face regions survive compile, result export and reopen. The fixture admits only
this closed axis-aligned cube profile; it never substitutes a mesh's AABB for
an arbitrary solid. A second small cube is a collision test instrument and is
hidden from the rendered view.

The shared compiler publishes content-addressed source, visible mesh, collision,
catalog and result dependencies. Ball independently prepares/verifies the actual
STL and records a 48-tick contact trial at 240 Hz. optiC requires that immutable
result binding before it observes a scene declaring rigid participants; it runs
no physics. The final compiled runtime is passed to all selected consumers.
PhysicsSim's adapter derives the aligned solid mask only after strict bundle,
identity, frame, transform and geometry admission. Its zero-source 16³ gas
control takes 20 steps of 5 ms. Collision and gas are independent controls;
there is no momentum or heat exchange between them.

## Build and run

Use the registered Main Edit checkouts and fresh task-owned build roots. Inspect
each Make recipe and output route first. `WORKSPACE`, `PHYSICS`, `BALL`, `RAY`,
`PBUILD`, `BBUILD`, `RBUILD` and `EXPERIMENT` below denote explicit absolute paths.
Keep Physics build outputs inside its admitted `build/` tree; retain scientific
experiments outside protected source/build roots. Existing occupied outputs refuse.

```sh
python3 -B "$PHYSICS/scripts/scene_runtime/stage_ball_inputs.py" \
  --ball-root "$BALL" --shared-root "$WORKSPACE/shared" --output "$BBUILD/shared-inputs"
make -C "$BALL" BUILD_DIR="$BBUILD/native" SHARED_ROOT="$BBUILD/shared-inputs" \
  rigid-scene-native-build rigid-scene-cache-io-build
make -C "$PHYSICS" BUILD_DIR="$PBUILD/native" open-atmosphere-worker
python3 -B "$PHYSICS/scripts/scene_runtime/build.py" \
  --output "$PBUILD/bundle" --shared-root "$WORKSPACE/shared"
make -C "$RAY" BUILD_DIR="$RBUILD/native" ray-tracing-render-headless
python3 -B "$PHYSICS/scripts/scene_runtime/sr1.py" \
  --output "$EXPERIMENT" --bundle-tool "$PBUILD/bundle/scene_bundle_tool" \
  --ball-native "$BBUILD/native/contracts/rigid_scene_native" \
  --pack-io "$BBUILD/native/contracts/rigid_scene_cache_io" \
  --ball-driver "$BALL/tools/ball_rigid_scene.py" \
  --fluid-worker "$PBUILD/native/open-atmosphere/physics_sim_open_atmosphere_worker" \
  --renderer "$RBUILD/native/tools/cli/ray_tracing_render_headless"
```

The input staging helper uses Ball's existing reviewed manifest and verifies its
exact file set. Changed live shared files remain untouched; unavailable pinned
bytes refuse. The bundle bridge directly compiles the existing shared compiler
with its real dependencies through the existing atomic compiler/input recorder.
It performs no recursive shared build or shared source import. These are optional
source-tool dependencies, not new default application/release minimums.

`result.json` is the final acceptance marker. Failed directories remain incomplete
reproducers and are never accepted by the inspector. Publication is create-only;
choose a new experiment path after a diagnosed failure. The original successful
result is preserved on refusals. Files contain hashes for integrity under the
selected local result identity; these are not external authentication.

## Reopen, inspect and review

```sh
python3 -B "$PHYSICS/scripts/scene_runtime/sr1.py" \
  --inspect "$EXPERIMENT" --bundle-tool "$PBUILD/bundle/scene_bundle_tool"
python3 -B "$PHYSICS/tests/test_scene_runtime_sr1.py" \
  --result "$EXPERIMENT" --bundle-tool "$PBUILD/bundle/scene_bundle_tool" --output "$PBUILD/proof"
python3 -B "$PHYSICS/scripts/scene_runtime/preview.py" \
  --result "$EXPERIMENT" --output "$EXPERIMENT_REVIEW"
```

Reopen requires only the verifier and retained experiment, with no solver or
renderer invocation. Relative dependency/result paths survive relocation; the
original-path strings in historical producer receipts remain provenance, not
reopen dependencies. Pose/region/geometry and all selected artifact hashes are
verified. The acceptance marker itself must come from the selected trusted run.

The review tool writes an unchanged lossless native PNG and a separate diagnostic
overlay: cyan is the collision box boundary and orange the native occupied gas
boundary. It also compares the actual pixel silhouette to an independent ray-box
calculation using the declared camera. Both boundaries coincide for this aligned
fixture. Hidden edges are intentionally drawn for inspection. This is geometry
registration proof, not fluid spatial convergence or physical calibration.

The proof includes valid-provenance unit/scale/transform/writer refusals, missing
capability and changed dependency failures, actual native contact/gas checks and
fresh-process relocated readback. It temporarily parks its own selected result
while testing relocation, then restores it even on failure; run it without other
active consumers of that result.

After review, retain the experiment, compact proof, input identities and selected
reader needed by the next consumer. Retire only task-owned disposable builds,
comparison copies and proof mutations after their consumer checks. Never clean
other program builds, accepted scenes or retained numerical evidence.
