# FDKss parity state

December 30, 2026. The [charter](GOAL.md) governs the eight-game program.

## Next action

Expose a mod's status and settings in the installed inspector and verify independent controls on all eight profiles.

[The P09 decision](DECISIONS.md#control-a-mod-from-the-installed-inspector)
selects `P09.inspector.mod-panel`. Test the
[candidate inspector](../reference/tools.md#inspect-a-mod-panel)
and [Lua helper](../reference/lua-api.md#publish-status-and-settings)
from the installed package. Check a second mod,
focus, unavailable context, stale controls, reload and cleanup
against the [panel contract](CROSSWALK.md#inspector-mod-panels).
Use the [independent author protocol](GOAL.md#144-independent-author-protocol)
for the [UI example](GOAL.md#142-quality-of-life--ui-mod).

## Current scope

- [RC32](RELEASES.md#published-v080-rc32) shipped single-mod unload
  in the command host and fixed the Lua release label. The
  [independent pair](milestones/M01-installed-author-platform.md#rc32-package-checks)
  passed on all eight builds with an explicit save label. The
  [local bridge](GOAL.md#141-local-progressionitem-bridge) still needs
  active save identity, gameplay effects and rollback handling.
- [RC31](RELEASES.md#published-v080-rc31) shipped
  [explicit save journals](milestones/M01-installed-author-platform.md#rc31-package-checks).
  Two fresh processes per build verified isolation, profile checks,
  stale writes, reload, restart and cleanup.
- [RC30](RELEASES.md#published-v080-rc30) shipped
  [required mod ordering](milestones/M01-installed-author-platform.md#rc30-package-checks).
  Two fresh processes on each build verified provider replacement,
  client recovery, independent peers and reverse shutdown.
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
