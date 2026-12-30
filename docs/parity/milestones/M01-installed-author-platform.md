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
- CI runs the Release build, public CTest suite, installation and source-free
  Lua/native authoring. The downloaded archive passed the local author check.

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

## Separate-desktop acceptance

Use the [protected separate Windows desktop](../../reference/isolated-game-tests.md)
for fresh owned launches in this environment. The Horizon field observer passed
from both the local candidate and downloaded GitHub archives with verified
clean exits. It covers
packaged attachment, owner updates, copied Actor discovery, cancellation and
restoration. NativeClock reload remains an independent gate.

The Kyoto title route passed twice from the downloaded native runtime.
The source runner and installed runner each matched NativeClock and independent
Framework owner evidence before and after reload. Both verified one stop per
generation, exact frame and loader restoration, a normal close and matching
full profile data. It used an unminimized private desktop and no menu input.
Kyoto's copied-save route remains separately open.

The shared NativeClock lifecycle passed at protected fields in both Skies,
both Nordics builds, both Daybreak builds, and Horizon. Each field matched
four independent lifecycle checks, and both native generations agreed with
the owner-thread evidence. All seven exited normally with the original saves
and applicable preferences restored. The first Horizon control exposed writes
to the disposable save copy on exit. The corrected test verifies the
protected original separately and records those writes.

The Windows host refused an intentional NativeClock replacement failure
with a mod-specific diagnostic. The previous generation and the Lua peer
continued updating, and the host cleaned up both native instances.

## Publication

The installed Windows x64 SDK and core lifecycle slice shipped in
[v0.8.0-rc.1](../RELEASES.md#published-v080-rc1). The integrated Windows
archive passed installed authoring, replacement refusal, and the protected
eight-profile lifecycle. Package contents, dependency notices and archive
hashes verified before tagging and again after publication.

Keep the broader P01 dependency, persistence, coexistence and installer
establishment gates open. Portable copied discovery proceeds independently.

## Data directory capacity

December 30, 2026. In a disposable mod on the installed
[RC27 host](../RELEASES.md#published-v080-rc27), the initial
[settings revision](../../reference/lua-api.md#revisioned-mod-settings)
and 4,094 other files occupied 4,095 entries. A commit created revision
two. The next read returned it. Adding one interrupted staging directory
to the initial fixture changed the outcome. The same commit still
reported success but left 4,097 entries. Listing failed at the 4,096
entry limit, so even an unrelated key could no longer find its revision.
Both files remained intact.

Count every entry that the reader must examine. Preserve the visible
name filter, the 64 KiB file limit, create-only semantics and existing
revision format. A competing or interrupted writer must leave the last
successful revision recoverable. Check refusal at capacity, recovery
after freeing space, stale writers, reload and restart. Verify installed
Lua and native coexistence and cleanup on all eight pinned builds.
Save identity and exactly-once reward application need separate evidence.
