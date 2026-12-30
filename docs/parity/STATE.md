# FDKss parity state

December 30, 2026. The [charter](GOAL.md) governs the eight-game program.

## Next action

Start declared providers before their consumers and diagnose missing or cyclic requirements.

[The P01 decision](DECISIONS.md#resolve-declared-mod-requirements)
selects `P01.mod-order.requirements`. The [host comparison](milestones/M01-installed-author-platform.md#provider-startup-order)
shows when a consumer misses a publication because its folder sorts
first. Keep undeclared mods compatible. Check startup, failure,
replacement, removal and reverse shutdown in the host and game adapters.

## Current scope

- [PR #92](https://github.com/rebelshadowrm/FDKss/pull/92) integrated the
  RC29 evidence. RC30 introduces [declared dependencies](milestones/M01-installed-author-platform.md#declared-dependencies).
  Keep the candidate partial until installed checks and two fresh
  processes per pinned build verify lifecycle behavior and cleanup.
- [RC29](RELEASES.md#published-v080-rc29) shipped
  [selective replacement](milestones/M01-installed-author-platform.md#rc29-package-checks).
  A retained mod keeps its identity after rejection. A retired mod
  loses queued work. Both cases passed on every pinned build.
- [RC28](RELEASES.md#published-v080-rc28) shipped the
  [settings repair](milestones/M01-installed-author-platform.md#rc28-package-checks).
  Two fresh processes passed on each [pinned build](../reference/installation.md#pinned-game-builds).
  The bounded write contract requires cooperating local writers.
- [RC27](RELEASES.md#published-v080-rc27) guarded cached Sky Actor pages.
  Unobserved retirement and natural address reuse remain open.
- [P03.kyoto.stock-character-release.order](DECISIONS.md#defer-the-kyoto-classroom-route)
  remains deferred. The [route review](milestones/M04-ownership.md#kyoto-route-reassessment)
  found no proof of stock dispatch or ordered removal in 23 trials.
  Ordinary Kyoto coverage continues.
- Preserve the separate development checkout, unpublished work and
  release evidence. Reconcile the current [decision](DECISIONS.md),
  pending work and retention before dispatch under
  [§§5–6 and 9.5](GOAL.md#52-resume-protocol).

## Acceptance and history

The [operation ledger](CAPABILITIES.json) tracks claims and gaps under
the [UE4SS 4.0 crosswalk](CROSSWALK.md). The [release ledger](RELEASES.md)
and [earlier state](https://github.com/rebelshadowrm/FDKss/blob/5c4efd3e252fb7c794e6116ffe06beb677e8feff/docs/parity/STATE.md)
preserve closed work. Historical instructions cannot select the next test.

- [Installed authoring](milestones/M01-installed-author-platform.md)
- [Copied discovery](milestones/M02-copied-discovery.md)
- [Inspection and watches](milestones/M03-typed-inspection-and-watches.md)
- [Native lifetime and general objects](milestones/M04-ownership.md)
- [Offline assets](milestones/M12-offline-assets.md)

The [final audit](GOAL.md#13-final-completion-audit) and
[independent author demonstrations](GOAL.md#14-required-practical-demonstrations)
remain open on the eight-game program.
