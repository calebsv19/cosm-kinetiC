# Signed airborne sensible heat in the open-atmosphere backend

The open-atmosphere worker accepts an opt-in signed packet at the beginning of a restored 20-step gas window. The supported profile is a 16³ unit domain with a grounded box, ambient open lateral boundaries and a 5 ms native timestep. The ordinary dense heat and smoke source arrays keep their positive-only admission.

Call coupling.signed_airborne.run(request, worker) with an ordinary open-atmosphere JSON request and this additional top-level field.

```json
{
  "signed_airborne": {
    "schema": "codework_signed_airborne_intake/v1",
    "cells": [[123, -0.00001], [124, 0.00001]]
  }
}
```

A positive value adds sensible heat to gas. A negative value removes it. Cell addresses are strictly increasing, unique, valid gas cells. The packet can use up to five addresses and each absolute transfer is at most 0.02 J. A debit must fit stored energy at the start of the window, and cumulative and window net input must remain nonnegative. Invalid support and overdraw refuse the whole request before any gas state is accepted.

The receipt records each address, requested heat, stored energy before and after transfer, and realized signed input. The adapter independently checks the receipt and submits net sources to ordinary native-state acceptance and the flux ledger. The coupled host owns the airborne packet ID, causal queue and joint commit, including deduplication across retries.

A zero-step handoff may use expected_previous_worker_sha256 with a selected accepted checkpoint and no packet. It accepts the new worker identity only if the original native data matches exactly. The signed path uses JSON. Sparse and field-packet modes use their existing entry points.

Build with make open-atmosphere-worker in the owning PhysicsSim checkout and use a fresh BUILD_DIR for qualification.
