# Exact shared input selection

Local development builds retain the managed shared snapshot from
`1bf262dc8acac5354d95eb0c57bdc9ce0af39197`. All 838 tracked vendor files match
that recorded import. No newer shared HEAD is implicitly adopted.

`config/shared-inputs.json` pins 425 source, header, build, shader, font and
version inputs across 60 available groups. Availability does not imply linkage.
The selected Clang GUI/headless compiler graphs initially observed 166 shared input files,
all in the manifest, including the direct ShapeLib, shape/geo and cJSON inputs.

Default `SHARED_ROOT=third_party/codework_shared` and explicit development overrides
must match these exact bytes. Missing vendored modules no longer fall back to the
workspace shared checkout. Missing, changed and additional module input files
refuse graph selection even when the target already exists. Version labels alone
are insufficient. Deliberate source adoption must update the reviewed manifest
and repeat consumer verification. This does not change any shared API or minimum
version requirement.

The pin verifier and manifest participate in the existing build configuration
identity. Existing owned compiler publication, dependency admission, preserved-time
header invalidation and Darwin linker-input provenance remain in place.

Focused verification uses `tests/test_l4_shared_inputs.py` and the existing
build identity/environment, dependency admission, compiler boundary, object
coverage, linker identity, CLI identity and shape-link tests. Use task-owned TMPDIR.
Build outputs must be under checkout `build/`; integration fixture outputs must
be under checkout `tmp/`. Set `BUILD_DIR` and `TEST_TMP_DIR` explicitly and use
fresh roots. Do not clean retained profiles to test a new input selection.

Compiler publication now consumes actual fisiCs `--emit-deps-json` graphs and
Clang `-MD` graphs, including SDK/system headers. Discovery and final compilation
must agree on input contents and file identities before the existing publisher
commits dependency metadata and then the output. Missing/malformed graphs and
failed compilers preserve the previous owned result.

Direct Clang source-to-binary and dynamic-library recipes capture each translation
unit and explicit object/archive inputs in an owned `.inputs.d` sidecar. On Darwin,
the same publisher also records the linker-selected libraries/frameworks and
unsuccessful search candidates. Compiler-generated intermediate objects remain
inside a fresh private driver directory and are classified separately from these
persistent inputs. Discovery and final link must agree before publication. Missing
bound sidecars refuse reuse, and a changed library or newly available earlier
search candidate invalidates the owned output. Admission validates receipts
before Make includes these rules. The existing per-file, per-graph and complete-pass
limits remain unchanged. Within one admission pass, repeated identical file
identities reuse verified hashes; identity changes require a fresh budgeted hash.

The alternate compiler is selected explicitly, without changing the default. Use
C11 before GNU compatibility
(`FISICS_FLAGS="-std=c11 --compat=gnu --overlay=physics-units"`); GNU compatibility
alone retains the compiler's C99 default. Candidate17 resolves the omitted-condition
loop rejection, and candidate18 adds the C11 `_Thread_local` admission needed by
the unchanged job guard. Selecting a compiler does not by itself establish full
application qualification. Exact compiler limits and consumer build/runtime results
are recorded in the private PhysicsSim L4 provenance report.

The structural gravity cutoff retains its `1e-6f` value and is explicitly declared
as acceleration, so the units overlay compares matching physical dimensions.

Optional semantic-proof capsules, shim diagnostics and experimental memory-check
routes retain their existing separate contracts; the ordinary consumer build result
does not qualify those optional compiler extensions. No compiler default, version,
installed app or release changes are part of this development slice.
