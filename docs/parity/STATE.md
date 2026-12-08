# FDKss parity state

December 8, 2026. The [charter](GOAL.md) governs the eight-game program.

- Active work is [M02 portable copied discovery](milestones/M02-copied-discovery.md).
  [M01](milestones/M01-installed-author-platform.md) shipped the installed SDK
  and core lifecycle slice. Broader author-platform work remains open.
  M00 completed its exact-commit publication rehearsal.
  [PR #1](https://github.com/rebelshadowrm/FDKss/pull/1) merged the charter and
  Windows candidate workflow at `d91df79ab6875568c1de9a123378815934139f78`.
- The development checkout starts at `93bedfd10c596aa52029ca5a6fb586321728ec1a`
  and has extensive unpublished work. The release lane uses a separate worktree.
- The [latest verified public release](RELEASES.md) is `v0.8.0-rc.1`. All eight
  installed executables matched the [published pins](../reference/installation.md#pinned-game-builds)
  in a read-only inventory. No game was running at the time of inspection.
- The [capability records](CAPABILITIES.json) index current claims and distinguish
  scoped historical live acceptance from installed-package and fresh evidence.
  The [crosswalk](CROSSWALK.md) and [decisions](DECISIONS.md) retain later dependencies.

The clean Windows run passed 207 public CTest groups. NativeClock rebuilt
against the installed SDK in the published baseline and the extracted local
ZIP. The standalone host verified copied publications, native and Lua
reload, create-only data persistence, and shutdown. Wrong-commit and
changed-archive controls were refused.

The [exact-commit candidate workflow](https://github.com/rebelshadowrm/FDKss/actions/runs/48001121079)
passed. The downloaded ZIP matched its receipt and passed local installed
authoring. Verified package identity is recorded in [releases](RELEASES.md).

Owned game launches use the [separate Windows desktop](../reference/isolated-game-tests.md).
The downloaded GitHub package passed Horizon Actor comparisons, observer
cancellation and process, save and preference restoration on that desktop.
The earlier Kyoto core trial used the main desktop and needed recovery after
foreground activation failed during cleanup. Recovery verified restored hooks,
owned exit and the original save identity and bytes.

Kyoto now passed the [separate-desktop title lifecycle](../reference/isolated-game-tests.md#verify-kyoto-at-the-title)
twice on the downloaded runtime, once through the installed runner. Both
NativeClock generations matched the independent Framework owner. Original
frame and scene-loader bodies, process exit, and full profile restoration
verified on both runs. Five affected CTest groups passed.

The same downloaded runtime passed NativeClock on all seven protected field
profiles. Each run matched the field at four lifecycle checkpoints and
verified both native generations, detach, normal exit, and original data.
The installed host also preserved the working NativeClock generation and its
Lua peer after an intentional replacement failure.

The published `v0.8.0-rc.1` archive passed the exact-commit build, local
installed authoring and all eight protected lifecycles. The
[release record](RELEASES.md) ties those results to the tag and downloaded bytes.

The installed protected runner now links Actor queries before and after reload
to the owned lifecycle receipt. Both Nordics records routes, Daybreak II
metadata, and Horizon spatial and metadata passed. Daybreak I spatial had a
pass and a refusal. Daybreak I metadata and Daybreak II spatial refused, with
verified cleanup after all three refusals. An independent Daybreak I probe
observed inventory changes during both complete metadata and spatial copies.

Kyoto reached enabled Continue with the pinned copied fixture. Logical Accept
includes Enter, and the title menu has yet to consume the verified test press.

Trace Kyoto's Accept delivery and prove when both Daybreak fixtures reach a stable inventory for Actor queries.
Machine state and prior consumer checkpoints remain in ignored records.
