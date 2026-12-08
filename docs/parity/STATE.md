# FDKss parity state

December 8, 2026. The [charter](GOAL.md) governs the eight-game program.

- Active work is [M01 installed author platform](milestones/M01-installed-author-platform.md),
  with M00 publication rehearsal as its enabling work. The branch
  `parity/installed-author-platform` starts at `fae18e611b1517ea421a7a15564c4c727d33cff5`.
- The development checkout starts at `93bedfd10c596aa52029ca5a6fb586321728ec1a`
  and has extensive unpublished work. The release lane uses a separate worktree.
- The [latest verified public release](RELEASES.md) is `v0.7.0-rc.1`. All eight
  installed executables matched the [published pins](../reference/installation.md#pinned-game-builds)
  in a read-only inventory. No game was running at the time of inspection.
- The [capability records](CAPABILITIES.json) index current claims and distinguish
  scoped historical live acceptance from installed-package and fresh evidence.
  The [crosswalk](CROSSWALK.md) and [decisions](DECISIONS.md) retain later dependencies.

Next, exercise the source-free native and Lua authoring workflow from the
published install to reproduce any gaps, then automate the bounded check in
the existing Windows build and install workflow. No candidate version, tag,
release or game mutation is pending. Detailed machine state and legacy
consumer checkpoints remain in the developer checkout's ignored records.
