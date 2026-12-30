# FDKss parity state

December 30, 2026. The [charter](GOAL.md) governs the eight-game program.

## Next action

Reload one mod by its exact name without duplicating it or restarting its peers.

[The P01 decision](DECISIONS.md#keep-a-single-active-instance-per-mod)
selects `P01.mod-identity.case-alias` for the shared mod runtime.
The [installed host comparison](milestones/M01-installed-author-platform.md#reload-by-mod-name)
showed two active instances using one Data directory after a change in
capitalization. Reject ambiguous replacements before executing mod code.
Exercise successful and failed replacement of one mod with a second
mod still running. Keep the wider dependency and save identity work open.

## Current scope

- The release worktree starts from [`d77899a4`](https://github.com/rebelshadowrm/FDKss/commit/d77899a41c565370bdb61b03ff21cad5ef99a4aa).
  Integrate the evidence on `parity/record-rc28` before implementing the
  [single-mod change](DECISIONS.md#keep-a-single-active-instance-per-mod).
  The release has no pending publication or restoration actions.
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
