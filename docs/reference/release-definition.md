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
