# M01 Installed Lua and native author platform

A mod author can build a native or hybrid mod against installed public headers,
enable it alongside Lua mods, query bindings, observe owner-thread updates, and
reload and stop instances. Local configuration and per-mod storage retain their
documented limits. All eight pinned profiles are in scope for the shared core.

## Existing evidence

- [Core and NativeClock acceptance](../../reference/game-tests.md#repeatable-local-matrices)
  and the [native mod contract](../../reference/native-mods.md) document the
  received historical lifecycle evidence. Use operation-specific receipts for
  claims that depend on build, active stage or game state.
- The `v0.7.0-rc.1` install includes the host, NativeClock source and compiled
  example, RuntimeDiagnostics, public headers and Lua declarations. The
  [release](../RELEASES.md) carried source archives.
- CI runs the Release build, public CTest suite and installation. The workflow
  finishes at installation, before demonstrating an installed-package author
  workflow on a clean runner.

## First slice

Rebuild the public NativeClock example against installed headers outside the
source tree. Use the installed host and documented Lua APIs to check an
independently authored Lua consumer next to the rebuilt hybrid mod. Assert
observable startup, callbacks, capability discovery, reload and owned state.
Reuse the standalone scenario runner, native tests and protected lifecycle
runner. Report standalone checks and fresh game checks separately.

The clean package must include docs and usable examples. Run positive and
failure checks, including rejected native reload and preservation of the
working Lua/native instance where the contract requires it. Use the existing
isolated game matrix for the applicable eight-build core gate before promoting
fresh runtime scope. Start with an under-covered non-Sky profile as a control.
Keep broader dependency resolution, persistence, coexistence and installer
requirements open until directly covered.

## Publication

Rehearse validation and packaging without creating a tag. Reuse the existing
Windows workflow and public fixture policy. The final integrated commit must
bind the gate evidence and exact package bytes through the release record and
the charter. Select a version after scope and evidence are known. If a runtime
gate is unavailable, retain its return condition and continue package checks
or scoped copied discovery work without upgrading runtime status.
