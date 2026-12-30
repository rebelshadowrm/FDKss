# FDKss parity state

December 30, 2026. The [charter](GOAL.md) governs the eight-game program.

## Next action

Reject cached Sky Actor pages after an observed lifetime change and verify fresh selection on the next owner update.

[P03.sky.cached-page.issuance](DECISIONS.md#guard-cached-sky-actor-pages)
is the active [M04 operation](milestones/M04-ownership.md#sky-actor-page-issuance).
Both adapters reproduced the defect offline. RC27 checks the collection
through selection and refuses an interrupted page before returning its
cursor. A stale result or partial selection blocks publication. Verify current
selections on both protected fields across reload and run all eight core
profiles on the exact candidate.

## Current scope

- The release worktree branch `parity/sky-actor-page-issuance` starts
  at `03eb7b877172e0fdbc2625be288b0fab68f4b414` ([PR #86](https://github.com/rebelshadowrm/FDKss/pull/86)).
  Preserve the separate development checkout and unpublished work.
- [RC26](RELEASES.md#published-v080-rc26) shipped
  [console wait diagnostics](../reference/tools.md#console-transfer-timeouts)
  from `050c8d7e2b4c0c53505ca5eaab743c159ed3482c` ([PR #84](https://github.com/rebelshadowrm/FDKss/pull/84)).
  The [downloaded package](milestones/M04-ownership.md#rc26-package-checks)
  passed protected lifecycle tests on all eight [pinned builds](../reference/installation.md#pinned-game-builds).
  The cause of two earlier read interruptions remains unknown.
- [P03.kyoto.stock-character-release.order](DECISIONS.md#defer-the-kyoto-classroom-route)
  remains deferred. The [route review](milestones/M04-ownership.md#kyoto-route-reassessment)
  found no proof of stock dispatch or ordered removal in 23 trials.
  Two Close patterns passed offline. Neither reopens the route.
  Ordinary Kyoto coverage continues.
- The [RC27 scope](CAPABILITIES.json) awaits integrated package checks.
  Before dispatch
  check the current parent decision and reconcile private recovery and
  storage records under [§§5–6 and 9.5](GOAL.md#52-resume-protocol).
  Keep the active worktree, required test trees and release inputs.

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
