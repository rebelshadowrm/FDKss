# M03 Typed inspection and watches

Establish public schema discovery, independently checked typed values,
natural observation changes, unavailable and recovery states, and reload
cancellation for declared player and Scene read packs. Keep each game’s
actual fields and numeric types. [Charter](../GOAL.md#m03--establish-typed-reads-schema-driven-inspection-and-watches)

## Kyoto HP and Scene watches

The published RC3 runtime matched the independent selected-HP reader and
stored Scene through the protected Continue route. The title reported HP
unavailable. Scene `scene/d0052.json` returned 530/530 before and after
reload. The test checked all 12 pinned original health bodies in the owned
process. RC3's PlayerResourceJournal and CurrentSceneObserver report skipped
the HP-only binding.

The updated examples display and record the HP pair. Both protected repeats
verified the title-to-field transition, cancellation while the Framework
continued updating, and a fresh baseline after reload. The new journal
begins logging with its first sample. Its previous generation can close
before the new header. Both generations sealed, replayed and produced
HP-only summaries through the installed tools. The runner verified normal
game exit and original profile restoration. Integer HP changes during
combat remain open. [Installed watch and journal](../../reference/combat-observations.md#sample-the-selected-players-resources)

## Daybreak selected resource watches

Two fresh installed trials per build used the protected `c0000` copied
saves. Independent reads matched the selected controller, its Scene slot,
and the build-specific savedata row before and after runtime reload.
Daybreak I reported 756/756 HP, 210/210 EP and 200/200 CP. Daybreak II
reported 1,797/1,797 HP, 320/320 EP and 200/200 CP.

The startup repeats observed unavailable resources while the selected
Actor was absent, then delivered the present baseline. The guarded slot
declared six read-only integers on the selected Actor. A same-name
nonselected Actor withheld those properties, and a wrong stored name
returned a missing slot. Both journal generations sealed and replayed.
Explicit cancellation held while Framework updates advanced. Every owned
process exited normally and restored its original profile and preferences.
Field resource changes during combat remain open.
[Resource watch interface](../../reference/combat-observations.md#sample-the-selected-players-resources)

The Kyoto and Daybreak read/watch slice shipped in [v0.8.0-rc.4](../RELEASES.md#published-v080-rc4).

## Sky 1 selected resource watches

Two fresh protected `mp0000` runs from the published RC4 installation
matched 1,220/1,220 HP, 650/650 EP and 192/200 CP before and after
reload. An independent read checked the complete pinned original
getter and its dispatch tables, the selected Actor, and the six
indirect status words. The direct watch, guarded exact-slot copy,
and installed PlayerResourceJournal agreed.

The exact slot declared six integer fields. Its schema exposed
conditional edits for the current values, while the maxima were
read-only. The wrong stored name returned a missing slot. Each
generation published its own baseline and replayed after stop.
Cancellation held through at least 20 further Framework updates.
Both runs closed normally and restored the original profile and
settings. Natural resource changes, unavailable/recovery, and writes
remain open for this check. [Resource watch interface](../../reference/combat-observations.md#sample-the-selected-players-resources)

## Horizon selected resource watches

Two fresh protected `d6010` runs from the published RC4 package matched
967/967 HP, 310/310 EP and 66/200 CP before and after reload. The
independent checks matched three original gauge bodies, the selected
Actor and its savedata row. The six integer slot fields, direct
watch, display and PlayerResourceJournal agreed. The guarded slot
refused the wrong stored name. The schema lists a conditional edit
for current CP. This check used only reads.

Both journal generations stopped and replayed separately. The
first run also recorded an interrupted read followed by a fresh
present baseline. The interruption cause remains open.
Explicit cancellation held while owner updates advanced. Both
runs closed normally and restored saves and preferences.

## Nordics selected and party health watches

Two fresh protected `scene/mp_s0001.json` runs per Nordics build
matched the installed selected and party-health observers against
independent reads before and after reload. The reader checked 12
pinned original health routines per build. The copied float32
values were 157/157 HP for controlled ADOL and 73/73 HP for KARGIA.
Party IDs, row indices, stored names, and control flags agreed.

PartyHealthView matched both baselines. The event subscriber
received both PartyHealth rows. The selected observer cancelled
while updates continued. Stopping NordicsParty cleared its
snapshots. Both journals stopped and replayed each generation
separately. All four runs exited normally and restored
the original saves and preferences. Control changes and natural
availability transitions remain open for this route.

### Protected startup recovery

Each Nordics build also completed a protected startup trial for selected
health and a separate trial for both party IDs. The installed journals
recorded absence before independent field readiness. At `scene/mp_s0001.json`
they matched 157/157 HP for ADOL and 73/73 for KARGIA. The stopped
recordings replayed, the native hooks restored, and every owned game
exited normally with its original saves and preferences restored.

A separate protected Proud Nordics trial posted the documented default
switch key to its owned window. The selected ID stayed on ADOL across
44 independent samples while Framework updates advanced.
The control-switch test remains open pending a working protected input
route. [Proud Nordics controls](https://defkey.com/ys-x-proud-nordics-shortcuts)

## Sky 1 startup resource recovery

Two protected Sky 1 resumes recorded an unavailable player sample
before the independent reader reached `mp0000`. The installed RC4
journals then reported an empty roster and the same 1,220/1,220 HP,
650/650 EP and 192/200 CP as the pinned getter and indirect status
read. Both player recordings sealed and replayed. The protected runner
verified native restoration, ordinary exit, and save restoration.

Sky 1 used the read-only field audio probe. The first attempt used
the quiet-startup audio gate and measured an unmuted peak. The
Sky 2 regression still passed its existing startup audio gate and
matched the `mp2000` resource baseline.

The [ownership milestone](M04-ownership.md) tracks guarded references and invalidation.

## Scene observers across loader completions

An RC10 host reproduction kept the same Scene path and slot count across
an observed completion. The hierarchy watcher suppressed the first sample
of the new load. When a later read spanned a completion, it compared the
new slot count with the old baseline.

The updated runtime checks the observed completion sequence around each
sample on the six copied Scene adapters. It resets the comparison even if
the load failed, the identifier stayed the same or both values were absent.
The runtime fixtures cover those cases, unreadable markers, cancellation,
reader and callback failures, and the three optional Actor interruption
handlers. See the [observer contract](../../reference/scene-loads.md#scene-observer-baselines).

In an initial protected Proud Nordics startup a refused inventory copy
stopped the class watcher. Class, stored-name and transform watchers now
accept an optional handler to report a failed copy and resume sampling.
On Daybreak II the field name was already visible when only two of
fourteen Scene nodes were present. A property query then refused a page
read. Passing `true` after its interruption handler opts into recovery.
An observer using the original arguments keeps its reader error behavior.
The regression tests also check identifier drift without a handler and
unchanged absence across a completion.

Two fresh protected starts per Nordics build exercised six subscriptions
from the empty completion cache through the logo and the copied field.
The field terrain became visible while the stored Scene still named the
logo. Both games delivered a new initial sample after the field completion
even when the terrain count was already one. One Nordics class copy
reported `read_failed` on update 92 and resumed on update 93. A Proud
Nordics repeat recovered from two class gaps and a name-count gap.
All four runs verified timer cancellation, loader and Framework restoration,
normal exit and original storage.

The revised build passed 14 protected starts, three per Daybreak build
and two apiece on Kyoto, Horizon and both Nordics builds. All 84
subscriptions delivered an initial sample before field completion and
a fresh one after it. Each trial checked cancellation, restored hooks,
normal exit and original storage. The field
identifier on both Daybreak games, Horizon and Kyoto was already visible
before the first completion. The class-count watcher delivered these
equal counts with an empty previous value after the boundary.

| Build | Stored identifier | Count before | Count after |
| --- | --- | ---: | ---: |
| Daybreak I | `c0000` | 39 | 39 |
| Daybreak II | `c0000` | 1 | 1 |
| Horizon | `d6010` | 17 | 17 |
| Kyoto | `scene/d0052.json` | 37 | 37 |

One additional Horizon trial cancelled immediately after an interrupted
query. Its history and restoration checks passed, but it did not prove
recovery. The repeat waited for all six field observations before cancelling.
The installed [history command](../../reference/isolated-game-tests.md#verify-a-candidate-native-build)
also ran separately on the five supported resume fixtures. It delivered
seven completions across five processes, matched each final path and
independent stored value, and stopped delivery on cancellation.

The installed development build also passed eight protected field runs.
Each of the six copied adapters exercised the six observers and a wrong-name
slot control before and after Lua reload. Both Sky builds exercised hierarchy,
slot pose, wrong-name refusal and query properties with their existing guarded
readers. Independent reads agreed on the tree, selected slot and position.
Where supported, the class count, stored name count and named transform
also matched. All 100 subscriptions cancelled while updates continued.
The eight processes closed normally and restored the original profiles.

We repeated the eight field checks with 100 subscriptions using the
[published RC11 package](../RELEASES.md#published-v080-rc11). In six
additional starts, each observer delivered an initial sample before and
after field completion. All six observers on both Daybreak builds, Horizon and
Kyoto saw the final field identifier before the first completion. The
earlier identifier alone could not establish readiness.

A callback can run after the loader advances. A separate protected Kyoto
start recorded the sequence at the end of each copy and again on callback
entry. All 54 pairs agreed. A synthetic host test advanced the sequence
between those reads. The observer delivered the stable sample, then treated
the next identical sample as initial. Five independent runs of the installed
history command delivered seven completions with none missed. All 20
accepted processes passed their cancellation, hook restoration, normal
close and profile restoration checks. An additional Daybreak I run closed
cleanly but lacked verified renderer progress. A fresh run passed the same
checks.

Consecutive completions at the same path, a failed completion and forced
sequence drift during a read have synthetic coverage. A sampled Actor can
be replaced between reads without an observed load.

## Stored Scene recovery

The two-argument `fdk.observe_current_scene` stops if a read fails.
With an [interruption handler](../../reference/current-scene.md#resume-after-a-refused-read),
the observer discards its previous value and waits for a verified copy.
The example clears its status snapshot during the gap. A valid empty
field still counts as an observation.

The installed development build passed eight separate protected field
runs. The two Nordics games, both Daybreak games, Horizon and Kyoto
each supplied two comparisons at startup, before Lua reload and after
reload. All 36 matched the independent stored field reads on both sides
of the Lua copy and the example's status. On those builds we cancelled
a separate observer in each Lua generation and saw at least nine more
owner updates without delivery. Both Sky games refused the subscription
before and after reload and kept their map readers available.

Five further starts subscribed before the first observed load. Each
began with a verified empty field. The loader history recorded seven
completions.

| Build | Stored value before completion | Fresh value after completion |
| --- | --- | --- |
| Nordics and Proud Nordics, first load | Empty | `scene/logo.json` |
| Nordics and Proud Nordics, second load | `scene/logo.json` | `scene/mp_s0001.json` |
| Daybreak I and II | `c0000` | `c0000` |
| Horizon | `d6010` | `d6010` |

All seven boundaries delivered `initial=true` with no previous value.
Each subscription stopped on cancellation while updates continued.
All 13 processes exited normally with hooks and original storage restored.
A stored name can appear before load completion. It cannot prove field
readiness or that the same object is still alive.

No refused copy occurred in these 13 runs. Synthetic host tests cover
repeated refusals, recovery to an identical or absent value, a completion
during a read, a failed load, callback errors and reload during a gap.
They exercise the example's distinction between absence and
interruption. The [report checks](../../reference/game-tests.md) reject
interrupted samples and inconsistent counters.

## RC25 package checks

The [RC25 Windows package](../RELEASES.md#published-v080-rc25)
ran on the eight [pinned builds](../../reference/installation.md#pinned-game-builds).
Each protected field run used a fresh process and a copied save.
On the six supported builds, the independent reader, Lua API and
observer agreed on 36 samples across startup and both sides of reload.
Both Sky builds refused the subscription in each Lua generation.

Five additional processes started observation before field load.
The observer established a fresh baseline at all 7 load completions.
The 3 unchanged identifiers were `c0000` in both Daybreak games and
`d6010` in Horizon. Each completion delivered `initial=true` and
`previous=nil`, even when the name stayed the same.

All 17 cancellations stopped delivery while updates continued. All 13
processes exited normally. We verified that hooks and original storage
were restored. No live read failed during these observations. Synthetic
tests cover a refused read followed by a fresh copy. A stored name alone
cannot establish field readiness or object lifetime.

The installed tests covered 18 Scene reader cases, 51 orchestration
cases, 42 report cases, 40 Actor export cases and 16 SDK cases.
The installed Lua scenario and native example also passed.

## RC34 package checks

[RC34](../RELEASES.md#published-v080-rc34) established
`P09.inspector.copied-slot-selection` in the Windows inspector.
We used two fresh protected processes on each
[pinned executable](../../reference/installation.md#pinned-game-builds)
with the downloaded package. The first process ran the check before
runtime reload. The second ran it after reload. Each opened an
[original export](../../reference/actor-export-query.md#check-one-record-in-the-windows-inspector)
and selected two records with the same nonempty name bytes and class.
We clicked to read the first and pressed Enter for the second.
We checked the displayed record numbers, classes and position against the
guarded command and independent field observations. The position
check compared all three components as 32-bit floats.

The table gives each original ordinal followed by its (Scene, slot)
pair. These numbers belong to individual exports. For example,
Horizon records 3551 and 2 refer to different Scenes even though
both use direct slot 2. The times cover launch through the end of
the native check, or through exit for Kyoto, in the same order.

| Profile | Before reload | After reload in a fresh process | Seconds |
| --- | --- | --- | --- |
| `daybreak1` | 994 (3, 2), 6 (1, 6) | 994 (3, 2), 6 (1, 6) | 23.77 / 23.32 |
| `daybreak2` | 1216 (2, 2), 6 (1, 6) | 1216 (2, 2), 6 (1, 6) | 22.11 / 20.78 |
| `horizon` | 3551 (2, 2), 2 (1, 2) | 3551 (2, 2), 2 (1, 2) | 24.69 / 24.74 |
| `kyoto` | 60 (2, 1), 3 (1, 3) | 60 (2, 1), 3 (1, 3) | 34.72 / 33.39 |
| `sky1` | 3 (1, 3), 2 (1, 2) | 3 (1, 3), 2 (1, 2) | 24.08 / 23.50 |
| `sky2` | 1364 (5, 2), 1 (1, 1) | 1364 (5, 2), 1 (1, 1) | 27.27 / 28.54 |
| `ysx` | 45 (1, 45), 43 (1, 43) | 45 (1, 45), 43 (1, 43) | 19.67 / 18.28 |
| `ysxpn` | 46 (1, 46), 44 (1, 44) | 46 (1, 46), 44 (1, 44) | 21.15 / 19.66 |

Both full export traversals agreed in each process. Three independent
samples also agreed on the selected positions. The inspector ran on
an isolated Windows desktop. Its longest session took 1.94
seconds against a 7.5-second limit. Peak process commit reached
48.0 MiB against a 160 MiB limit. The launch limits were 30
seconds and 75 seconds for Kyoto. The measurements describe these
fields and workloads.

For each process we changed a name in a test copy of the export.
Reading that record cleared the previous values. The first process
also rejected a changed Scene identifier on Sky or a changed observed
load sequence on the other builds. The second rejected a changed
slot count. These controls changed only test files. The window
disabled further reads after a failed guard. Synthetic cases
covered process and module mismatch, delayed replies and a selection
that changed away and back before a reply arrived.

The Sky builds passed 16 independent page samples. The other six
passed 72 current Scene observations. Both Horizon cases used verified
backups. Kyoto used only the ordinary copied field under the
[existing deferral](../DECISIONS.md#defer-the-kyoto-classroom-route).
All 32 accepted runtime generations stopped. The games closed
normally. Checks covered hooks, saves, settings and display restoration.

We excluded an earlier Daybreak I process after a Python child
added 13 bytecode files to the test installation. All 977 shipped
files still matched. We verified the origin and contents of the
extra files, removed just those files, checked the restored tree and
disabled bytecode writes in child processes for the fresh series.

Each read reports the current occupant. Same-name replacement and
an unobserved return to the same Sky map can escape detection.
Export again after a known departure. The comparisons establish
only the sampled values. Persistent identity and atomic reads remain
open.
