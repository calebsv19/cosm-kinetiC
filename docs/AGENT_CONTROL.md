# PhysicsSim Agent Control

This document is the public repo-local control contract for agents operating
PhysicsSim from a source checkout.

Public product name: `kinetiC`.
Repository/program key: `physics_sim`.

## Supported Contract

The first supported external-agent workflow is local source-checkout headless
operation:

1. build `physics_sim_headless`
2. run the deterministic standalone Water smoke
3. run the scene-project cache-output fixture when a project-shaped proof is
   needed

This contract does not cover public desktop package installation, website
download validation, remote worker submission, or release publication.

## Read Order

1. `AGENTS.md`
2. `docs/AGENT_DEMO_PACK.md`
3. `docs/headless_cli.md`
4. `docs/current_truth.md`
5. `docs/desktop_packaging.md` only for desktop package context

## Quick Commands

Run from a standalone GitHub clone root:

```bash
make physics_sim_headless
make test-physics-sim-headless-water-mode
make test-physics-sim-headless-scene-project-cache-output
```

Run from the larger CodeWork workspace parent:

```bash
make -C physics_sim physics_sim_headless
make -C physics_sim test-physics-sim-headless-water-mode
make -C physics_sim test-physics-sim-headless-scene-project-cache-output
```

These commands build and exercise the direct headless path. They write only to
generated local output roots such as `tmp/` in a standalone clone or
`physics_sim/tmp/` from the workspace parent.

## Output Authority

For direct headless proofs, trust these generated files first:

- `run_summary.json`
- `run_progress.json`
- `volume_frames/<preset>/manifest.json`
- `volume_frames/<preset>/scene_bundle.json`
- Water sidecars such as `water_manifest_v1.json` and
  `water_surface_000000.json`
- scene-project cache manifests under `<project>/physics_sim/`

If a command fails, inspect CLI stderr and the generated summary/progress files
before changing code.

## Path Trust Boundary

`physics_sim_headless` and `physics_sim_job_runner` are trusted local operator
tools. They do not sandbox arbitrary paths.

- `--runtime-scene` is a read-only local input path.
- `--scene-project` is a trusted local project directory. PhysicsSim reads
  `scene_runtime.json`, validates `scene_authoring.json`, and writes
  PhysicsSim-owned cache/run directories and manifests under that project.
- `--output-root` is the direct run artifact root. Non-empty roots are rejected
  unless `--overwrite` is provided.
- `--summary` and `--progress` are sidecar write paths; keep them under the
  output root unless a supervising tool owns a separate job root.
- `--jobs-root` belongs to detached local supervision.

Do not expose either tool as a public upload, web, or untrusted worker request
endpoint without a separate wrapper policy.

## Detached Job Runner

The detached runner is a second-tier local supervision workflow:

```bash
make physics-sim-job-runner
make test-physics-sim-job-runner-bundle-smoke
```

From the CodeWork workspace parent:

```bash
make -C physics_sim physics-sim-job-runner
make -C physics_sim test-physics-sim-job-runner-bundle-smoke
```

It writes local job state under `build/agent_runs/jobs/<job_id>/`, including:

- `job_request.json`
- `job_status.json`
- `run_progress.json`
- `stdout.log`
- `stderr.log`
- `pid.txt`
- `result_summary.json`

The bundle smoke also writes a shared report under
`output/report.json`. Treat these as local evidence, not public service state.

## Version Wording

Report the surface you inspected. Read these files in the selected checkout:

| Question | Evidence |
| --- | --- |
| Which program source am I using? | [VERSION](../VERSION). Record the checkout revision when it matters for reproducibility. |
| Which worker source would this checkout package? | [WORKER_VERSION](../WORKER_VERSION). A worker-only version change keeps the program version in its package provenance. |
| Which desktop release is public? | Use the approved publication record and its public readback for the selected platform. |
| Which worker is registered or running? | Use Registry readback for the registered package. Use the selected host’s runtime evidence for a claim about what is loaded. |

In the CodeWork workspace, follow the [Registry guide to operational data and loaded state](../../../production_registry/README.md#source-data-and-loaded-state) to locate the active Registry and identify the evidence for a running worker.

A local headless run establishes source-checkout behavior. Public desktop
packages and internal worker packages have separate release evidence. Worker
packages remain internal unless separately published, and this public
source-checkout workflow provides no remote submission API.

## Exclusions

These are not part of the first external-agent contract:

- remote worker submission
- report-inbox loops
- direct VPS, home-server, Linux PC, or Raspberry Pi control
- website deploys
- production-registry mutation
- release artifact builds, signing, notarization, upload, or promotion
- desktop app freshness beyond the recorded public desktop current
- public untrusted upload or sandboxing of arbitrary scene/project paths
- public worker-package downloads
- public remote job submission

For those lanes, use the workspace-level CodeWork routing and release-control
docs before taking action.

## Local agent session workspace (S1)

The source/Main Edit lane now includes a background Wind session worker, bounded
inspection, eight MCP tools, and a native workspace sharing the same run controls.
See [agent_session.md](agent_session.md) for build, connection and acceptance
contracts. This does not change the public desktop version or remote-worker API.
