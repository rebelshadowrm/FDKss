# Feature-based release definition

FDKSS remains an experimental source preview. A usable cross-game toolkit does
not require every UE4SS counterpart simultaneously, but support must be explicit
per operation, build and natural game state. Milestone acceptance alone does not
complete development or authorize a binary release.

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

Current bounded Sky packs satisfy selected operations, not this complete gate.
The six other core adapters do not yet provide Actor/property/VM/content/render
packs. Offline SDK/asset tools remain useful independently; they do not promote
native loading. Ownership research should unblock a specific operation and must
not stall core tools, representative mods or unrelated format work.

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

Dispatch **Source preview** on `main` with `candidate_commit` set to the full
integrated SHA recorded in the [release record](../parity/RELEASES.md). The
workflow checks that SHA, performs a clean Release build and public CTest, and
archives the files in the fresh CMake install manifest. It extracts that archive
and tests Lua and native authoring against the extracted files. A successful
run uploads the ZIP and its identity receipt.

For a local rehearsal, build and install with the [documented toolchain](../../CONTRIBUTING.md#build-and-verification)
from a clean checkout. Use a fresh `dist` and fresh output directories.

```powershell
$commit = git rev-parse HEAD
python tools/release_candidate.py pack --stage dist --install-manifest build/install_manifest.txt --commit $commit --output candidate
python tools/release_candidate.py verify --commit $commit --output candidate
$receipt = Get-Content candidate/package.json -Raw | ConvertFrom-Json
Expand-Archive -LiteralPath (Join-Path candidate $receipt.asset) -DestinationPath candidate-install
python tests/installed_authoring_smoke.py --stage candidate-install --output installed-authoring-smoke
```

Before using a downloaded candidate, confirm that its successful workflow run
was dispatched on `main` for the recorded SHA and run the same `verify`
command against the downloaded directory. Record the package hash and the
applicable original-code, game, compatibility and license checks in the
release record. Use the [charter's publication procedure](../parity/GOAL.md#106-publication-procedure)
to reconcile any pre-existing tag or draft, publish when the scope passes,
and verify the exact tag and downloaded assets.
