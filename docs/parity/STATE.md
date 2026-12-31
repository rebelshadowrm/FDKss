# FDKss parity state

December 31, 2026. The [charter](GOAL.md) governs the eight-game program.

## Next action

Choose a saved direct slot in the installed inspector and verify the current occupant on each pinned build.

[The P09 decision](DECISIONS.md#inspect-a-saved-slot-by-export-ordinal)
selects `P09.inspector.copied-slot-selection`. Test the
[Windows selector](../reference/tools.md#inspect-a-saved-actor-slot) with a
[direct-slot export](../reference/actor-export-query.md#export-and-filter-direct-actor-slots).
Use two equal names with different export ordinals. Check the
original ordinal against `inspect_exported_actor_slot.py`, then
compare the inspector result. A slot number can differ from the
ordinal. A current match cannot prove continuity of the Actor.

## Candidate checkpoint

The `platform` worktree used
[`c07998aa`](https://github.com/rebelshadowrm/FDKss/commit/c07998aaca4b01fe56b05e017d7984e0320bd003) to build and verify
[RC33](RELEASES.md#published-v080-rc33). The documentation branch
`parity/record-rc33` merged in [PR 100](https://github.com/rebelshadowrm/FDKss/pull/100).
The `parity/inspect-saved-slots` branch adds
[record selection](CROSSWALK.md#saved-actor-selection). Synthetic
checks cover the selection and invalidation rules. Verify the
installed package on every build before publishing RC34.

## Current scope

- [RC33](RELEASES.md#published-v080-rc33) shipped interactive
  [mod panels](CROSSWALK.md#inspector-mod-panels). A separate
  [author's display and companion](milestones/M01-installed-author-platform.md#rc33-package-checks)
  passed two protected processes per pinned build. A focused
  control changed the displayed location and saved the preference.
  Editing game objects and handling gamepad input remain open.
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
