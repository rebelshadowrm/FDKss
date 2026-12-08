# Public roadmap

This preview provides a working mod platform and bounded verified engine
operations. FDKSS itself is the general-purpose UE4SS-inspired toolkit to complete
across eight targeted games. Full modding parity remains incomplete.
The [support matrix](docs/reference/supports.md) owns exact capability scope.
Plans are not release commitments or completion dates.

The [functional parity charter](docs/parity/GOAL.md) pins UE4SS 4.0 as the
comparator and defines the eight-game acceptance and release gates. The
[current parity state](docs/parity/STATE.md) links the active implementation
milestone and its operation-specific evidence.

## Verification foundation

The [shared autonomous orchestrator](docs/reference/game-tests.md) reuses the
Sky2 runner and provides pinned Sky1/Sky2 field observations plus core lifecycle
scenarios for all eight targeted games. These require nonvisual
assertions, independent memory evidence, exact identities and safe cleanup.
Startup timestamps distinguish engine readiness from Sky2's bounded menu-delay
fallback. Exact copied-save routes use independently compared Daybreak I title
phases and separate Daybreak II/Horizon/Kyoto native-memory gates before Continue and
confirmation. Kyoto additionally checks the selected command/choice, menu input
enablement and pending script wait. Generic menu readiness, logo
bypass and arbitrary native loading remain unaccepted.
The shared runner also supports bounded independent state traces on all eight
pinned builds and a saved-receipt coverage/cleanup auditor. These tools support
state-based testing; broader gameplay and native API acceptance remain separate.
The [structured gameplay QA harness](docs/reference/structured-gameplay-qa.md)
runs fixtures for all eight titles and checks saved exports. Use it to gate
attribution, encounter boundaries and equipment-state acceptance as new
supported producers become available.

## Current work

- Extend useful copied game-state/native operations beyond Sky. Six non-Sky builds
  now expose separately verified application-state IDs; original Nordics has
  save-load/main-menu observations. Extend useful capability-aware inspection and
  natural gameplay observations without transferring state labels between games.
- Generalize useful inspection, scripting and content operations with independent
  per-game receiver/layout/ABI evidence. Core runtime is not full engine support.
- Extend the [shared combat observation API](docs/reference/combat-observations.md)
  with independently verified actions and combatant attribution when the
  applicable interfaces are established. Prioritize session, actor, ability and
  target attribution and explicit outcomes for the Advanced Combat Logger.
- Expose independently verified equipped-slot, eligibility and inventory observations.
  These APIs support saved presets and future guarded operations.
- Expand startup, core runtime, game-state, native functionality and lifetime
  stress coverage separately. Verify menu readiness, logo skipping and direct
  native loading as separate operations without bypassing required initialization.

## Following increments

Continuous development proceeds automatically across accepted milestones within
the authorized work order. Phase success is a checkpoint, not completion of the
usable eight-game toolkit. Preserve the exact unfinished operation and evidence
requirements when an execution/resource limit prevents further work.

- Advance general-purpose inspection, fields/calls, SDKs, hooks, scripting,
  content tools and compatibility while preserving exact-build refusal.
- Unblock only advanced APIs requiring a demonstrated receiver/collection
  ownership contract. Core lifecycle, timers, console, reload and offline tools
  can proceed independently. Idle worker samples are not a safe Actor boundary.
- Maintain shared observation and validation contracts for the downstream logger
  and loadout tools. Equipment exchange requires its own restoration evidence.
- Validate representative real mods and use the
  [feature-based release gates](docs/reference/release-definition.md).

## Retained modding goals

Broader object/field/call discovery and SDK coverage; safe observation/invocation;
Actor-context action/wait jobs; engine-owned create/use/remove content; authored
script loading/execution/unload and original source-language recovery; native
animation clocks/blending, deformation/material/render fidelity; broader build
adaptation and compatibility/state/device acceptance.

Existing external archive/table/model workflows satisfy bounded prerequisites,
not native loading or ownership. Private session queues are not public promises.
See [direction](docs/reference/direction.md) and [features](docs/reference/features.md).
