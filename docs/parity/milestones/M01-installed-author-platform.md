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

### RC28 candidate checks

The [shared writer](../../../src/mod_data.h) counts every entry while
holding a nonblocking per-directory lock. It stages one exclusive file
inside Data and publishes the complete payload under a new name.
The [configuration test](../../../tests/mod_configuration_tests.cpp)
exercises the final slot, hidden entries, competing writes, a genuine
overflow and a freed slot. The [installed smoke test](../../../tests/installed_authoring_smoke.py)
uses the settings helper through reload, a second host process and a stale
revision conflict.

In ten two-process races per platform on Windows and Linux, exactly one
64 KiB file took the final slot each time. A held writer still allowed
reads and duplicate refusal. Exiting a test writer after flushing 32 bytes,
after closing the staging file or immediately after publication left either
the earlier revision or both complete revisions readable. A simulated
write failure and a competing final name preserved unrelated files. The
test also passed under a read-only mod parent with writable Data.

A Windows reader observed both names of a file during publication.
Three successive renames defeated a second scan as well. The candidate
now rechecks which staging names disappeared. A single traversal with
all three renames returned 2,096 visible files alongside 2,000 hidden
entries. A real 4,097-entry directory still failed. Windows read the
complete payload while the rename handle remained open. Both Linux
publication strategies passed the configuration test, including the
extra reservation needed when publishing with a hard link. See the
[writer contract](../../reference/lua-api.md#calls-and-values) for mixed
versions, stale staging files and storage limits. These checks cover
process interruption on local filesystems. They do not establish
power-loss durability or coordination with older or external writers.

## RC28 package checks

[RC28](../RELEASES.md#published-v080-rc28) established
`P01.mod-data.directory-capacity` for cooperating writers under the
[documented limits](../../reference/lua-api.md#calls-and-values).
The downloaded Windows package passed two fresh isolated processes per
[pinned game build](../../reference/installation.md#pinned-game-builds).

Each process started with 4,094 entries including a staging directory
owned by an earlier writer. The Lua mod committed the next revision,
reloaded, and committed again with one slot left. Duplicate writes
returned false. A stale revision conflicted and a new file at capacity
raised an error. The last real revision stayed readable. No test wrote
to user mod data. The second process used verified copies of the first
two files and committed revisions three and four. Each process used a
new test directory with the same initial entry count.

Independent file reads agreed with all 32 commits. NativeClock advanced
through each settings check. Both mod generations stopped and each
game closed normally. Checks covered hook removal, saves, settings and
display restoration. An earlier Sky 1 run took 31.77 seconds under a
30-second limit and was excluded. Preparing the initial directory had
occupied 12.69 seconds. Later tests prepared the entries before launch
and checked the transfer into the fresh test folder. They kept the same
deadline and acceptance checks.

These tests cover a mod's own files. They do not establish save identity,
a transaction with a game action, or delivery after a power failure.

## Reload by mod name

The RC27 and RC28 Windows hosts both started one synthetic `Journal`
mod. An exact `reload Journal` replaced it and left one update handler.
On a case-insensitive volume `reload journal` started a second Lua state.
Both names received updates, read the same file, and shared one folder.
The existing data resisted overwrite. Use the exact folder spelling.
If both names are running, stop the host and restart it.

## Selective replacement

RC29 checks the actual folder spelling before native or Lua startup.
On a case-sensitive volume, `Journal` and `journal` can run together
when they are separate directories. Unload a mod before a case-only
rename. For RC28 or earlier, use the recovery procedure above.

[Request a reload](../../reference/lua-api.md#reload-one-running-mod)
from the running mod after editing its code. The next valid tick consumes
the request once. A failed load leaves the previous instance running.
Check `fdk.reload_status()` and the log before trying again. Startup can
change files or game state even when the candidate fails.

The shared runtime tests cover refused names, failed candidates,
same-tick requests, stale messages, timers, unload and shutdown.
The Windows fixtures exercise a queued console job whose sender or
target retires, a case-only rename during refresh, overlapping reloads,
and stop or detach with pending work. The installed host check builds
NativeClock against the installed headers.
It compares instance IDs and frame counts across successful and failed
reloads and checks RuntimeDiagnostics continues to update.

Live acceptance requires two independent processes on every pinned game
build. Check instance changes, an intentional startup failure, continued
peer updates and full cleanup in each process. Dependency ordering and
save-specific identity remain separate work.

## RC29 package checks

[RC29](../RELEASES.md#published-v080-rc29) established selective replacement
on the [eight pinned builds](../../reference/installation.md#pinned-game-builds).
The local and downloaded Windows hosts each delivered one update for an
exact reload. A case alias caused no startup or extra update and left the
saved value intact. Linux tests distinguished two real case-sensitive
folders from a link to one folder. Windows fixtures covered asset selection
during renames, an unavailable Mods directory, retired writes to synthetic
browser fields and the priority of stop, detach and full refresh.

Each game ran twice in a fresh process with the downloaded package.
A Lua probe rejected one candidate and kept its original instance, a
queued command and its peer. A second attempt installed a fresh instance.
The prior instance stopped once. Its queued command was cancelled before
execution. A separate Lua witness and NativeClock advanced during both
attempts. After disabling both script probes and refreshing the full set,
the host reported neither probe. Independent files and logs confirmed
their stops. On Sky, the retained browser watch sampled the expected
map and the replacement inherited no watch. No game property write was
required for the browser check.

One earlier Horizon run exceeded its 30-second limit at 34.02 seconds.
It exited cleanly and was excluded. A diagnostic backup contained a
file that the game had changed in its disposable profile. For both fresh
Horizon runs the controller prepared the backup before launch. All six
files had to match the initial live inventory. The time limit and other
checks stayed the same.

Both core generations stopped. All 16 accepted processes exited normally with
verified restoration of hooks, original user data and display state.
Selective replacement cannot undo external startup effects. The
[hybrid contract](../../reference/native-mods.md) still requires updating
both components together. General dependency ordering and save-specific
identity remain open.

## Provider startup order

In the RC28 and RC29 Windows hosts, a test service published `ready`
during startup. A consumer named `AlphaClient` found no publication
from `ZuluService` at startup and read it on the first update. With
`AlphaService` and `ZuluClient` the publication was present at both
points. Disabling the service left both reads empty and the client ran.
The hosts stopped mods in reverse startup order. These observations
cover the [copied snapshot API](../../reference/lua-api.md#share-the-latest-value-with-another-mod).

In both RC29 installations, the same two mods also requested replacement
on one tick. With the client first, its new startup code read the old
provider instance. The next update read the new one. With the provider
first, both reads returned the new instance. Reversing the two requests
made no difference. With these packages, recheck the provider instance
and revision on update.

## Declared dependencies

RC30 adds [`fdkss.requires`](../../reference/lua-api.md#require-another-mod).
An author can put `ZuluService` in the client's declaration and keep both
folder names. The loader checks the entire enabled set before startup.
It also checks proposed replacements against the running set. Stopping
a client releases its claim on a provider.

An independent test enumerated all 512 ways three mods could require
one another, including themselves, with an unrelated fourth mod.
For each graph it found the largest runnable set by trying permutations.
The Linux prototype's startup, update and reverse stop logs matched the
first valid order of that size. A consumer that touched an unavailable
provider would fail the test even if its startup failed immediately.
The previous Windows package entered client code in six negative controls.
The Windows runtime tests also exercise a failed provider replacement,
reversed declarations and both orders of simultaneous requests.

## RC30 package checks

[RC30](../RELEASES.md#published-v080-rc30) established required mod
ordering on the [eight pinned builds](../../reference/installation.md#pinned-game-builds).
Each downloaded-package process ran a native hybrid, a Lua provider,
a client whose folder sorted first, and independent witnesses.
The provider and client requested replacement together. After a
provider failure both old instances kept running. On success the
new client saw the new provider. An unrelated native clock advanced.

A full refresh disabled the first provider, changed a client's
requirement and restored a waiting client. The affected clients
stopped before the outgoing provider. Cycles and an incorrectly
spelled requirement stayed blocked. On both Sky titles an independent
layer supplied the asset during refresh before the recovered owner
took priority. These checks cover ordering and layer ownership.
They give no guarantee about service compatibility or external effects.

Two fresh processes per build passed. Independent files and logs
confirmed startup, replacement, reverse shutdown and final cleanup.
The checks covered both lifecycle generations, normal process exit,
hook restoration and preserved saves, settings and display state.
Kyoto used the copied scene and kept the
[stock release deferral](../DECISIONS.md#defer-the-kyoto-classroom-route).

Two additional Horizon starts were excluded. The display monitor
exhausted its sample count after a slow diagnostic handoff. The
runner terminated the first process without proof of hook restoration
or a normal stop. The next process closed normally when the startup
guard refused attachment. Both restored original data and display
settings. The two accepted processes used a fixed diagnostic backup
and prebuilt mod inputs. Both met the 10-second attachment cutoff
and the original 30-second field budget.

## Save journal baseline

The RC29 and RC30 Windows hosts ran a synthetic example with two
save labels. After A wrote `receipt`, B read A's value and its first
write failed with a revision conflict. This follows the
[mod-global settings contract](../../reference/lua-api.md#revisioned-mod-settings).
With `a_receipt` and `b_receipt` both writes succeeded. The two values
and a common setting survived mod reload and process restart.
A stale write still failed. These tests supplied the labels. They
did not identify a game save or grant a reward.

## Explicit save contexts

The [journal helper](../../reference/lua-api.md#keep-one-journal-per-save)
binds a profile and an author-supplied save label. Each key has an
independent revision history within that pair. Existing mod settings
keep their filenames. If another writer publishes first, the caller
can read the new value and decide how to handle the conflict.

The standalone tests open two synthetic journals per profile.
They use the same key for both journals and for a global setting.
After reload and restart, the host checks the values and revisions.
An independent file comparison checks all 24 journal revisions,
the original setting and an interrupted staging file. Capacity checks
cover refusal in a full directory and recovery after freeing one slot.
The Lua fixture models all eight build bindings, rejects the other
seven profiles for each build and tests an unknown hash. It also
checks that a case change during backup or restoration cannot hide
a newer journal revision and expose an older one as current.

## RC31 package checks

[RC31](../RELEASES.md#published-v080-rc31) established explicit journal
contexts on the [eight pinned builds](../../reference/installation.md#pinned-game-builds).
The local and downloaded Windows hosts passed the standalone cases above.
Two fresh processes per build ran the downloaded package. Each pair
used two labels with the same key and an existing global setting.
Independent file reads confirmed four revisions per journal across
reload and restart. The setting kept its original value and revision.

The 32 generations rejected 224 requests for another profile. Stale
writes, malformed history, oversized values and interrupted staging
left the expected files intact. NativeClock continued to advance.
Both Sky builds passed independent Actor page checks. The other six
passed current Scene checks. Both Horizon launches used the prebuilt
diagnostic backup. Kyoto used the ordinary copied scene.

All 16 accepted processes stopped both generations, restored hooks
and exited normally. The runner checked saves, settings and display
state. One earlier Sky 1 audio sample timed out before attachment.
That process closed normally and restored the original data and
display. Its results were excluded. A separate probe check and both
fresh Sky 1 launches passed with the original deadlines. The cause
of the timeout is unknown.

## Independent command receiver

Give a [separate author](../GOAL.md#144-independent-author-protocol)
the installed release and public instructions. Ask for a Lua mod and
a native or hybrid peer built against the SDK. Exchange a command ID
and a reward ID from a small test catalog. Validate both, keep a
receipt under an explicit profile and label, and show the result
to the sender. Reject invalid rewards and conflicting replays.
Exercise reconnect, two labels, reload and restart.

Check the build and host results independently. On each pinned build,
run both mods, reload one, reject a broken replacement with useful
diagnostics, verify continued peer activity and disable both. Require
two fresh processes with cleanup evidence, starting with Ys X.
Measure authoring effort and disclose any undocumented steps.
This test covers receipts only. A real reward, active save identity
and reconciling gameplay after rollback remain open.

## Stop one mod in the standalone host

RC31's C API can unload a client while its provider keeps updating.
Its standalone command host rejected `unload` in both modes. Interactive
mode kept both mods running. Batch mode stopped the whole host on the
unknown command. Exiting cannot show what happened to the surviving mod
on the next tick.

The RC32 candidate exposes the same C API through
[`unload <mod>`](../../reference/installation.md#run-the-standalone-host).
Tests unload a client with a queued reload, advance the provider,
unload it too and load both again with the original markers. They
check exact names, invalid input, missing mods, repeated unloads and
a provider that still has a client. The installed SDK test unloads a
rebuilt native plugin, verifies that its snapshot disappears and
checks another mod's update count.

Two enabled examples also raised Lua errors during standalone startup
even when the host returned success. CurrentSceneObserver and
SceneLoadJournal now check the binding kind before asking for game
capabilities. The installed test checks every default mod and both
unavailability messages. An absent binding in the host gives no
evidence about game state or scene history.

## Runtime version check

An independent author used only the installed RC31 SDK, public guides
and examples to build a Lua client and an original native and Lua
receipt service. The first receipt took about four minutes. Setup,
tests and reporting took about 14 minutes. The author located CMake
through Visual Studio, corrected a profile length check for Daybreak
and fixed a test that passed multiple Lua return values to the decoder.

A separate clean build reproduced the eight standalone profiles,
192 command exchanges and 24 distinct receipts. The pair handled
reconnection, conflicting replays, a failed replacement, restart and
disabled markers. These checks used a synthetic catalog and explicit
labels. They establish neither gameplay effects nor live game coverage.

The author found that `fdk.version` returned `0.3.0`. A separate test
reproduced that value in RC31 across two host modes, including after
reload. The candidate compiles the [SDK version](../../reference/native-mods.md)
into the Lua state. Check the installed README, SDK header and Lua
responses before and after reload, then check the running version and
the pair on each pinned build.

## RC32 package checks

The [published SDK](../RELEASES.md#published-v080-rc32) passed the
standalone checks in both command modes. The host refused to unload
a required provider, stopped the client first, left the peer running
and loaded fresh instances from the original markers. Both scene
examples reported unavailable bindings in the host. Lua returned
`0.8.0-rc.32` before and after reload. The SDK and runtime agreed.

We rebuilt the independent author's ParcelDesk client and ReceiptBook
hybrid service from their original sources against each installation.
Each standalone run verified 192 exchanges and 24 distinct receipts
across eight profiles. The [author's setup](#runtime-version-check)
took 14 minutes 13 seconds on RC31. The separate RC32 rebuild used
the same source and public SDK. An outdated test checksum initially
rejected an updated scene example. Both copies of each example
matched the reviewed source. After correcting the test checksum,
both installations passed the full checks.

The Windows download then ran the pair together in two new
protected processes per pinned build. The second process began
with the first one's verified mod data. Each pair of processes
exchanged 18 replies across two save labels. Across all eight builds
the service accepted 24 new receipts, identified 56 duplicates and
refused 64 requests. Every process exercised a failed replacement,
a working peer, recovery, disable and removal during reload. Both
generations stopped and hooks were restored. The test checked
process exit, saved data, settings and display restoration.

Sky 1 returned 87 Actor rows per read and Sky 2 returned 195.
The other six games passed 72 current Scene observations in total.
Kyoto used the ordinary copied scene. Both Horizon runs passed
the diagnostic backup checks.

Three earlier attempts were excluded. All three exited normally
with original data restored.

- Proud Nordics finished its mod checks outside the 30-second field
  limit. Reusing the installed console per phase and comparing the
  authorization file byte for byte reduced controller overhead.
  Two new runs finished in 26.31 and 26.42 seconds.
- A Sky 2 audio sample timed out before attachment. The cause is
  unknown. Further launches required a separate helper check on
  the controller as well as all original game samples.
- A second Sky 2 process stopped before attachment because the test
  controller had omitted a required client hash. After reproducing
  the failure offline we required the complete manifest before launch
  and before staging. Two new processes passed the full checks.

This establishes installed authoring, version reporting and the
standalone unload command within their stated scopes. The command
stream and catalog were synthetic. Verifying receipt bytes leaves
automatic save recognition, rollback handling and reward delivery open.

## RC33 package checks

An independent author built two Lua mods from the
[RC33 package](../RELEASES.md#published-v080-rc33), its public
[panel helper](../../reference/lua-api.md#publish-status-and-settings)
and the configuration API. ShareShade starts with a hidden location.
Its switch shows the kind and value of the stored identifier with
a warning that a sample cannot confirm a load. StretchCue shows a
break reminder and an update count. The two test mods are separate
from the bundled [SceneDisplay example](../../reference/tools.md#inspect-a-mod-panel).

Authoring took 19 minutes and 6 seconds on Windows x64 with Python
3.13.6, including discovery, setup, testing and operator notes.
The author's staging check caught a documentation hash in the game
profile table. After correcting the table, the author also found
that the host rejected a 290-second tick. Splitting the interval into
steps of at most 60 seconds worked. A 61-second test reproduced the
limit. The
[host guide](../../reference/installation.md#run-the-standalone-host)
now gives the limit. No SDK or runtime change was needed.

The author's 72 standalone batches covered all eight profiles.
Sixteen ran unchanged scripts. The other 56 used disposable test
adapters for synthetic samples, conflicts and errors. A separate
operator reproduced the untouched host case against both installations
and checked two fresh host processes per profile in each installation
with a synthetic game source. A missing sample cleared the identifier.
A stale request was refused. The companion continued after the display
unloaded. No game ran during these checks.

The downloaded runtime and unmodified author scripts then passed two
fresh protected field processes per [pinned build](../../reference/installation.md#pinned-game-builds).
The first process used a focused mouse click to reveal the location.
The second opened with the saved preference and used Space to hide it.
The [inspector](../../reference/tools.md#inspect-a-mod-panel) ran on an
isolated desktop. The operator checked the visible setting and text
against an independent read of the field, the published snapshot and
the saved bytes.
A competing client held an expired view. Inactive controls and the
competing request left the setting unchanged.

Each process rejected a broken replacement and kept the original
provider working. A successful replacement restored the preference
and rejected the old control. The operator switched the companion
interval from 20 to 5 minutes around replacement, then restored 20.
The same companion instance advanced by at least 219 updates
in every process. The saved preferences matched both interval changes.
Disabling both mods and refreshing the enabled set removed both
publications. All 32 runtime generations stopped. The games closed
normally and checks verified hooks, saves, settings and display
restoration. The longest measured inspector session took 1.88
seconds and peak process commit reached 38.2 MiB. These figures
describe this test workload.

We excluded an earlier Kyoto run. The checker expected a countdown
when StretchCue was showing its one-minute break reminder. The
game closed normally. We verified the original profile, hooks,
display settings and process exits. We then tested the checker
through the countdown, reminder and rollover for both intervals
on both installed hosts. A fresh process passed with unchanged
mod and runtime files. We measured progress by the update counter
on the same instance because the timer repeats.

The Sky builds passed 16 independent page samples. The other six
passed 72 current Scene observations. Both Horizon runs passed backup
checks. Kyoto used the ordinary copied scene under the
[existing deferral](../DECISIONS.md#defer-the-kyoto-classroom-route).

This demonstrates an [external UI change](../GOAL.md#142-quality-of-life--ui-mod).
The unavailable and lost-reply cases used controlled inputs. It does
not establish gameplay effects, in-game widgets, gamepad handling or
privacy across separate windows that still display older samples.
