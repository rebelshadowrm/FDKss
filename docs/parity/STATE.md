# FDKss parity state

December 31, 2026. The [charter](GOAL.md) governs the eight-game program.

## Next action

Trace a saved Actor to its owning Scene and parent in the installed inspector using the original export.

On resume, check [the P09 decision](DECISIONS.md#trace-a-saved-actor-to-its-owning-scene)
for `P09.inspector.copied-scene-navigation`. Start with the
[Horizon example](milestones/M03-typed-inspection-and-watches.md#rc34-package-checks).
Records 3551 and 2 have the same name and slot in different Scenes.
Compare the parent links and paths in the
[original export](../reference/actor-export-query.md#export-and-filter-direct-actor-slots)
with the installed window. A new export can have different numbers.

## Pause checkpoint

The `platform` worktree used
[`e48fe0f6`](https://github.com/rebelshadowrm/FDKss/commit/e48fe0f6aa4f492abe4ba5381d57980886359af0) to verify
[RC34](RELEASES.md#published-v080-rc34). The tag, prerelease and
both downloaded assets matched the tested candidate. The
`parity/record-rc34` branch records the evidence separately.
Check its integration on `main` before resuming
[M08 inspector work](GOAL.md#m08--complete-the-public-live-inspector-and-mod-controls).
The protected processes closed and restoration and storage checks
passed. No game action or upload is pending. No further candidate
is scheduled.

## Current scope

- [RC34](RELEASES.md#published-v080-rc34) shipped
  [saved Actor selection](CROSSWALK.md#saved-actor-selection).
  Two fresh processes on each build verified the selected
  occupant against the command and independent field samples.
  Reacquire after a Scene change. A successful comparison cannot
  establish continuous identity.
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
