# Feature-based release definition

FDKss remains experimental. Each supported operation needs evidence for its
exact build and game state. Binary candidates require the package and
redistribution gates in the [parity charter](../parity/GOAL.md#104-source-previews-versus-binaries).

## Core platform gate

Eight pinned games must provide exact-build/body refusal, independently checked
owner-thread updates, Lua lifecycle, owned timers, explicit reload and verified
cleanup in repeatable fresh processes. Native/hybrid plugin contracts require
their separate synthetic lifecycle/failed-candidate/shadow-copy checks; do not
infer every plugin's game compatibility from Lua acceptance. Unknown builds and
unavailable engine APIs remain refused. All run outputs and test saves stay private.

The current eight-game core scenarios and portable RuntimeDiagnostics example
provide this foundation. Diagnostics exposes copied build/capability/update
observations and cumulative engine delta through `diagnostics_snapshot()` in its
own Lua state. Engine delta is not wall-clock FPS or a universal simulation clock.
Its owned timer and stop/reload are independently exercised by the runner.
The NativeClock native/hybrid example and copied runtime-status CLI now have
current-stage eight-game live acceptance as well. NativeClock reports the OS
callback thread separately from its optional engine property. Diagnostics also
works in the standalone host and explicitly reports absent game bindings.

## General-purpose toolkit gate

For each advertised game/capability pack, ship and independently validate:

- Useful object/type discovery and copied state inspection with explicit unknowns.
- Safe property reads/edits and hooks with demonstrated receiver/borrow lifetimes.
- Scripting and native operations with pinned ABIs, arguments, errors and cleanup.
- Applicable content preparation/loading workflows with operation-specific evidence.
- Representative usable mods, developer diagnostics, documentation and install tests.

All eight pinned builds support [copied slot poses](scene-actor-spatial.md#copy-a-scene-slot-pose-across-games).
The two Sky builds also expose guarded Actor references. A passing copy
test establishes only the sampled fields and conditions. Claims about
retained references, writes, VM calls, content loading or rendering each
need their own evidence for that build. See the [support matrix](supports.md)
for the current limits.

Offline tools can ship independently. Verify native loading separately
before advertising it. Tie ownership research to a specific operation
while continuing work on independent tools and example mods.

## Release checks

Run the clean documented Release build and public regression suite; separately
run applicable pinned private original-code checks. Validate installed artifacts,
fresh-process game scenarios, relevant transitions/stress/refusal cases and save/
mod preservation. Report feature-specific gaps, tested builds and compatibility
limits. Publishing source, shipping binaries and declaring a game capability are
separate decisions. No parity percentage or all-state guarantee follows from
eight successful startup/lifecycle scenarios. Continue development after this gate
toward practical modding workflows; Details/logging/loadout tools remain consumers.

## Stage a Windows candidate

Before building a candidate, put its version in the opening paragraph of
the [README](../../README.md) and in `FDKSS_SDK_VERSION` in
[api.h](../../include/fdkss/api.h). Set `planned_candidate` on the relevant
[capability records](../parity/CAPABILITIES.json). For example, the README
version `0.8.0-rc.12` corresponds to the tag `v0.8.0-rc.12`.

Dispatch **Source preview** on `main` with both the full integrated SHA in
`candidate_commit` and the intended tag in `candidate_tag`. Leave both
inputs empty for a build without an archive.

The workflow checks the commit, runs a clean Release build and public
CTest, and archives the files in the fresh CMake install manifest. It
checks that the installed and archived README identify the requested
version and that at least one operation in the ledger targets that tag.
It extracts the ZIP and tests Lua and native mod authoring. Those
checks compare the README and SDK header with the running Lua version
before and after reloading an example. The workflow uploads the ZIP
and its identity receipt only after the checks pass.

For a local rehearsal, build and install with the [documented toolchain](../../CONTRIBUTING.md#build-and-verification)
from a clean checkout. Use a fresh `dist` and fresh output directories.

```powershell
$commit = git rev-parse HEAD
$tag = 'v0.8.0-rc.12'
python tools/release_candidate.py pack --stage dist --install-manifest build/install_manifest.txt --commit $commit --expected-tag $tag --output candidate
if ($LASTEXITCODE) { throw 'Packing failed' }
python tools/release_candidate.py verify --commit $commit --expected-tag $tag --output candidate
if ($LASTEXITCODE) { throw 'Candidate verification failed' }
$receipt = Get-Content candidate/package.json -Raw | ConvertFrom-Json
Expand-Archive -LiteralPath (Join-Path candidate $receipt.asset) -DestinationPath candidate-install
python tests/installed_authoring_smoke.py --stage candidate-install --output installed-authoring-smoke
```

Before using a downloaded candidate, confirm that its successful workflow run
was dispatched on `main` for the recorded SHA and run the same `verify`
command against the downloaded directory with the intended tag. Without
`--expected-tag`, the local command checks the commit, ZIP and receipt
without checking the version label. This keeps older archives readable.
Record the package hash and the
applicable original-code, game, compatibility and license checks in the
release record. Use the [charter's publication procedure](../parity/GOAL.md#106-publication-procedure)
to reconcile any pre-existing tag or draft, publish when the scope passes,
and verify the exact tag and downloaded assets.
