# Public roadmap

This preview provides a working mod platform and bounded verified engine
operations. FDKSS itself is the general-purpose UE4SS-inspired toolkit to complete
across eight targeted games. Full modding parity remains incomplete.
The [support matrix](docs/reference/supports.md) owns exact capability scope.
Plans are not release commitments or completion dates.

## Verification foundation

The [shared autonomous orchestrator](docs/reference/game-tests.md) reuses the
Sky2 runner and provides Sky2 known-save field observations plus core lifecycle
scenarios for all eight targeted games. These require nonvisual
assertions, independent memory evidence, exact identities and safe cleanup.
Startup timestamps distinguish engine readiness from Sky2's bounded menu-delay
fallback. No safe save-menu predicate, logo bypass or native load is accepted.

## Current work

- Extend useful copied game-state/native operations beyond Sky. Six non-Sky builds
  now expose separately verified application-state IDs; original Nordics has
  save-load/main-menu observations. Extend useful capability-aware inspection and
  natural gameplay observations without transferring state labels between games.
- Generalize useful inspection, scripting and content operations with independent
  per-game receiver/layout/ABI evidence. Core runtime is not full engine support.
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
- Preserve Sora2-Details, combat logging and quartz/loadout tools as future
  consumers. They are not prerequisites or the current development queue.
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
