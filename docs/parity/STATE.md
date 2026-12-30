# FDKss parity state

December 29, 2026. The [charter](GOAL.md) governs the eight-game program.

- Active work is [M04 native lifetime and general-object prerequisites](milestones/M04-ownership.md).
  Scoped [M03 typed inspection and watch evidence](milestones/M03-typed-inspection-and-watches.md)
  remains in the operation ledger.
  [M01](milestones/M01-installed-author-platform.md) shipped the installed SDK
  and core lifecycle slice. Broader author-platform work remains open.
  M00 completed its exact-commit publication rehearsal.
  [PR #1](https://github.com/rebelshadowrm/FDKss/pull/1) merged the charter and
  Windows candidate workflow at `d91df79ab6875568c1de9a123378815934139f78`.
- The development checkout starts at `93bedfd10c596aa52029ca5a6fb586321728ec1a`
  and has extensive unpublished work. The release lane uses a separate worktree.
- The [latest verified public release](RELEASES.md#published-v080-rc26) is `v0.8.0-rc.26`. All eight
  installed executables matched the [published pins](../reference/installation.md#pinned-game-builds)
  in a read-only inventory. No game was running at the time of inspection.
- The [capability records](CAPABILITIES.json) index current claims and distinguish
  scoped historical live acceptance from installed-package and fresh evidence.
  The [crosswalk](CROSSWALK.md) and [decisions](DECISIONS.md) retain later dependencies.

The publication rehearsal passed 207 public CTest groups. NativeClock rebuilt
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

[PR #6](https://github.com/rebelshadowrm/FDKss/pull/6) integrated protected
Actor queries before and after reload. The installed runner passed both
Nordics records routes, Daybreak II metadata, and Horizon spatial and
metadata. Daybreak I spatial had a pass and a refusal. Daybreak I metadata
and Daybreak II spatial initially refused and verified cleanup.

The optional inventory readiness check from [PR #7](https://github.com/rebelshadowrm/FDKss/pull/7)
verified Daybreak I metadata and spatial and Daybreak II spatial on fresh
repeats. They matched 1,970 references in Daybreak I and 2,730 in Daybreak II
before and after reload. A wrong expected count timed out before any query
and verified process and data restoration.

The installed protected runner now opts into the pinned Kyoto copied-save
route. Fresh metadata and spatial trials each reached `scene/d0052.json`
and matched 404 Actor references before and after reload. Both receipts
verified the three menu actions, the expected field through detach, normal
exit, and the original profile. The earlier private diagnostic established
the same field using the pinned menu methods on the Framework owner thread.

The published RC2 package verified the full protected lifecycle and sampled
Scene paths, two consecutive Actor pages, terminal cursors, and guarded exact
slots on each pinned build. The bounded comparison verified selected property
copies and distinguished duplicate stored names before and after reload.

The locally installed direct-slot exporter matched the full independently read
Scene hierarchy and Actor locators on all eight pinned builds before and after
runtime reload. The saved query preserved every class match in order, including
2,711 of Sky2's 4,133 locators, and verified Scene-path and stored-name byte
filters. See the [protected export results](milestones/M02-copied-discovery.md#installed-direct-slot-export).

The protected Kyoto Continue transition exposed a raw locator match between
the title and field Scenes. The installed inspection command now checks the
stored Scene identity, process, and module. It refused the stale title
locator and matched fresh field positions before and after reload. Installed
inspection matched independent positions on all eight pinned fields.
See the [Scene transition evidence](milestones/M02-copied-discovery.md#inspect-an-exported-locator-in-its-scene).

The [verified RC3 package](https://github.com/rebelshadowrm/FDKss/releases/tag/v0.8.0-rc.3) shipped the copied discovery
workflow on all eight pinned builds. The exact archive passed installed
authoring, protected field export and inspection, and the Kyoto stale
Scene and process refusal checks. GitHub assets were downloaded and
verified again after publication.

Kyoto's protected Continue route verified unavailable HP at the title and
530/530 in the field against independent reads before and after reload. The
installed examples now display and record the HP pair. Both journal
generations independently seal and replay, and cancellation passed while
Framework updates continued. [Typed watch evidence](milestones/M03-typed-inspection-and-watches.md#kyoto-hp-and-scene-watches)

Both Daybreak builds matched independent selected HP, EP and CP reads in
two protected trials each. Startup watches recovered from an unavailable
Actor, and typed slot queries withheld resources from a same-name
nonselected Actor. Closed journals replayed on both sides of reload.
[Daybreak resource evidence](milestones/M03-typed-inspection-and-watches.md#daybreak-selected-resource-watches)

The [verified RC4 package](https://github.com/rebelshadowrm/FDKss/releases/tag/v0.8.0-rc.4) shipped the Kyoto HP journal and verified
the Daybreak resource watches. The exact archive passed the three
watch trials, Sky 2 journal regression, installed authoring, and all
eight protected core lifecycles.

Two protected Sky 1 trials from the RC4 archive matched independent
HP, EP and CP reads and the selected integer slot schema on both
sides of reload. The installed journal replayed each generation.
[Sky 1 watch evidence](milestones/M03-typed-inspection-and-watches.md#sky-1-selected-resource-watches)

Two protected Horizon trials from the RC4 archive checked the selected
HP, EP and CP reads against the original savedata row before and after
reload. The guarded integer schema, installed report and journal
matched. [Horizon watch evidence](milestones/M03-typed-inspection-and-watches.md#horizon-selected-resource-watches)

The installed Nordics and Proud Nordics watches matched both party
members in two protected trials per build. Selected and party-health
journals replayed across reload with the original float32 values.
[Nordics watch evidence](milestones/M03-typed-inspection-and-watches.md#nordics-selected-and-party-health-watches)

The updated protected runner verified two Sky 1 startup recoveries
using the RC4 runtime and a Sky 2 startup regression. The Sky 1
unavailable sample preceded independent `mp0000` readiness.
[Sky startup evidence](milestones/M03-typed-inspection-and-watches.md#sky-1-startup-resource-recovery)

Both Nordics builds recorded absent selected and party HP before field
readiness and replayed the recovered field values. The protected
Proud Nordics key trial left the selected ID unchanged.
[Nordics startup evidence](milestones/M03-typed-inspection-and-watches.md#protected-startup-recovery)

The loader-sequence guard passed the Lua host regressions and protected
field inspection across all eight profiles. Live Nordics startup checks
refused an earlier observed sequence in the current locator.
[Loader scope evidence](milestones/M02-copied-discovery.md#observed-loader-completion-guard)

The [verified RC5 package](https://github.com/rebelshadowrm/FDKss/releases/tag/v0.8.0-rc.5) shipped sequence-aware
Actor inspection and Sky 1 startup evidence. The exact archive passed
all eight protected field checks, both Nordics loader controls, and
both Sky startup journal checks.

Two protected Sky 1 runs from RC5 matched the held Actor with independent
slot, class, name, entity ID and position reads. The installed
ObjectProbe reopened the same Actor after reload. An altered Scene
epoch refused inspection. [Ownership evidence](milestones/M04-ownership.md)

The locally installed inventory export passed on both Sky builds. Independent
reads matched all 5,000 item IDs and the selected acquisition marks in two
runtime generations per title. The same checks passed from the [verified RC6 package](https://github.com/rebelshadowrm/FDKss/releases/tag/v0.8.0-rc.6).

The protected Sky 1 ordinary launch observed the pinned title controller and TopMenu. Its copied-save resume left the controller slot empty. [Title evidence](milestones/M04-ownership.md#sky-1-title-controller)

The installed Sky 1 diagnostic matched record index zero, state and requested
state 4, and advancing frame values between independent reads. The maintained
protected title run replayed successfully. The copied-save route reported an
empty controller slot. All sessions restored original saves and settings.

The [verified RC7 archive](https://github.com/rebelshadowrm/FDKss/releases/tag/v0.8.0-rc.7) passed the three protected Sky 1 diagnostic routes and all eight protected field regressions. Separate passive trials recorded the stored TopMenu commands and a settled Continue selection.

Two protected Sky 1 Continue trials loaded the copied `save000` into `mp0000`.
Each trial verified both Enter releases, the selected Continue confirmation,
the expected player position and an empty battle roster. [Continue evidence](milestones/M04-ownership.md#protected-sky-1-continue)

Two protected Sky 1 Return to Title trials emitted one destruction event each
for the held player Actor. Its original Scene slot emptied, the reference
expired, and a property read refused. Reloading the same copied field acquired
a current Actor at a different address while the old reference stayed expired.
[Actor lifetime evidence](milestones/M04-ownership.md#protected-sky-1-actor-destruction)

Protected Kyoto Continue trials observed the selected title Actor's removal
and destruction on a game worker thread. The copied field used the same root
Scene address. Independent reads found no field Actor slot with the retired
Actor's address.
[Kyoto retirement evidence](milestones/M04-ownership.md#kyoto-title-actor-retirement)

The Kyoto Scene state polled the original Continue job on a third thread.
The Framework owner continued running update callbacks while the job was
pending. [Completion evidence](milestones/M04-ownership.md#kyoto-continue-job-completion)

The installed Kyoto Actor page still copied the title Actor before destruction
while the Continue job was pending. It then returned an empty page while the
job was pending, and a field row after the load settled.
[Copied query evidence](milestones/M04-ownership.md#kyoto-actor-pages-during-continue)

RC8 shipped the load-sequence check around copied Scene and Actor reads on
six adapters. Synthetic checks verified the refusal across a same-identifier
completion. The verified archive passed all eight protected core lifecycles
and independently matched bounded Actor projections on the six copied
adapters. [Release evidence](RELEASES.md#published-v080-rc8)

Kyoto's original ParallelUpdate worker calls the Application state dispatcher
that selects both field retirement callbacks. Two fresh RC8 runs confirmed the
registered callbacks and the distinct worker thread in the copied field. The
retirement list stayed empty in both generations. [Field dispatch evidence](milestones/M04-ownership.md#kyoto-field-retirement-dispatch)

The pinned code identifies separate Actor registration and deferred deletion
lists. The Manager removal routine can enqueue a deferred deletion, and the
worker checks the entry before removing it from the Scene.

During protected Continue, the copied Kyoto field queued 12 pending Actor
registrations. Two runs matched each queued entry to a direct Scene slot
after the field settled. [Registration evidence](milestones/M04-ownership.md#kyoto-registration-during-continue)

The published RC9 package adds intermediate lifetime checks to Sky Actor
reference inspection. Both protected Sky profiles matched independent player
reads and refused a stale epoch before and after reload.
[Reference evidence](milestones/M04-ownership.md#sky-reference-invalidation-during-inspection)

Kyoto's game-owned monster table stayed attached across FDKss reload and
detach. Two protected ordinary close runs observed the data-table Manager
clear its holder slot before the Manager root cleared.
[Table ownership evidence](milestones/M04-ownership.md#kyoto-monster-table-ownership)

Two protected RC9 Camp System returns reached the Kyoto title. In both
runs, the field monster-table resource cleared while the same Manager and
holder remained. The deferred Actor list stayed empty in the accepted
samples. [Return to Title evidence](milestones/M04-ownership.md#kyoto-protected-return-to-title)

A protected Kyoto return observed four inactive projectile registrations
clear before the field changed and four different Actors register at the
title. A protected September 2 run unlocked Shooting at the second Soul
Mirror. A fresh Continue from the dungeon entrance replayed the unlock
and fired one stock shot. The active ID subsequently cleared while the
same four pooled Actors remained in their slots. The deferred deletion list
stayed empty. A separate trial kept a shot active through the stock
Return to Title confirmation. The same registry emptied while the dungeon
scene was still current, then refilled with four different Actors at
the title. The deferred list stayed empty in the accepted samples.
[Projectile lifecycle evidence](milestones/M04-ownership.md#kyoto-projectile-registry)

In the protected September 2 training field, equipping and removing a
stock costume each replaced seven option-child Actors under the same
player Actor. One child address reappeared after it cleared from the
Scene. The deferred deletion list stayed empty in the accepted samples.
[Costume evidence](milestones/M04-ownership.md#kyoto-costume-actor-rebuild)

A protected Kyoto prologue replay observed asset loads and direct Scene
registration changes across both boss phases. Both old registrations
cleared before another Actor took the second boss selector. The deferred
deletion list stayed empty in the accepted samples.
[Prologue evidence](milestones/M04-ownership.md#kyoto-prologue-boss-actor-replacement)

A protected Kyoto WaveBattle replay matched the original active and
completed dispatch states and observed ordinary enemy and boss defeats.
The deferred list stayed empty through combat and in the sampled
return to the dungeon.
[WaveBattle evidence](milestones/M04-ownership.md#kyoto-wavebattle-actor-removal)

Kyoto's training dungeon exceeded the direct Actor traversal limit in RC9.
The [large Scene decision](DECISIONS.md#large-scene-discovery) records the
prerequisite for comparing copied locators across replacements. The stock
EV_01_18_04 character release and the deferred list remain open.

The installed development build [copied the larger tree](milestones/M04-ownership.md#large-kyoto-scene-and-slot-replacement)
and distinguished an empty slot between two occupants with identical
locators. Before and after reload, the installed direct-slot consumer
matched independent field reads on all eight profiles. Thirteen protected
controls passed. Seven unsuccessful attempts were excluded, including
two Sky 2 preflight refusals before launch. In both subsequent Sky 2
controls the windowed copy used a measurable display, preserved the
stored ID and restored the original settings.

[PR #46](https://github.com/rebelshadowrm/FDKss/pull/46) merged at
`ee3aca21934f4e02f162bdb585d4b62626d46148`. The published RC10 Windows
package passed protected field, reload and direct-slot checks on all eight
profiles. Its [Kyoto portal replay](milestones/M04-ownership.md#large-kyoto-scene-and-slot-replacement)
again found a different Actor behind the same locator. The deferred list
remained empty in the accepted samples. Retained Kyoto references stay open.

The [training event script](milestones/M04-ownership.md#kyoto-training-event-prerequisites)
links the next dungeon objective to the R1 monster doors. In a separate
[protected replay](milestones/M04-ownership.md#kyoto-moving-platform-and-enemy-removal),
the first enemy cleared from slot 480. The installed inspector matched
the range of independent platform readings in all 60 samples. An ordinary
jump stopped short of the platform. Two [later runs](milestones/M04-ownership.md#kyoto-moving-platform-crossing-and-proximity)
reached it with a timed jump. The second crossed to the upper ledge and
verified both key releases. Selector `60004` left the proximity list and
returned while its registration stayed in slot 481. Flag `6805` stayed
clear.

[RC11](RELEASES.md#published-v080-rc11) resets six Scene and Actor observer
baselines after an observed load. All 36 subscriptions in the six packaged
startup checks produced fresh initial samples after field completion. On
both Daybreak games, Horizon and Kyoto, all six had already observed the
field identifier. The eight field checks covered 100 subscriptions across
Lua reloads. Retained Actor identity remains open.

The RC11 archive omitted the [M04 guide](milestones/M04-ownership.md)
referenced by the capability ledger. RC12 includes it.
The installed authoring check verifies that each evidence file is present.

A [further RC10 replay](milestones/M04-ownership.md#kyoto-slot-reuse-within-one-load)
separated two cases. Reloading the same dungeon invalidated the earlier
export. Later, two different Actors matched slot 480 during one load.
The inspector copied the current occupant each time. The player reached
platform 215 and climbed onto it. The three door flags were still clear.

[PR #50](https://github.com/rebelshadowrm/FDKss/pull/50) merged at
`93d8ea4404fbb30f84889c247cd1172f5954a71b`. In subsequent RC10 checks,
[slot order changed within each of three loads](milestones/M04-ownership.md#kyoto-shifts-in-direct-slot-order).
The same selector moved from slot 484 to 483 or 482. The player crossed
platform 217 and [landed by the first door](milestones/M04-ownership.md#kyoto-arrival-at-the-r1-door).

[PR #51](https://github.com/rebelshadowrm/FDKss/pull/51) merged at
`0b84cc6fdf2a3aed9000b68074f5cfb467ed7304`. The
[slot inspector](../reference/actor-export-query.md#export-and-filter-direct-actor-slots)
accepts several export ordinals in one call. A lost Scene guard discards
the entire group. The results are sequential copies of current occupants.
[Installed checks](milestones/M04-ownership.md#inspect-several-exported-slots)
matched all 128 fixed comparison positions across the eight pinned
builds and rejected 16 altered exports without rows. The Lua host
reproduced a negative-zero decoding error. The corrected inspector
preserves the sign in both output formats.

The [first package](https://github.com/rebelshadowrm/FDKss/actions/runs/52074267601)
passed the build and authoring checks but still identified itself as
RC11. It was excluded before tagging.
[PR #52](https://github.com/rebelshadowrm/FDKss/pull/52) merged at
`dc828a59c5f35e0b9c39f68f2decc7f00e864863`. The
[candidate workflow](../reference/release-definition.md#stage-a-windows-candidate)
now checks the requested tag against the packaged README and capability
ledger. The [published RC12 archive](RELEASES.md#published-v080-rc12)
passed a fresh set of protected checks in 13 processes across all eight
builds.

[PR #53](https://github.com/rebelshadowrm/FDKss/pull/53) recorded RC12 at
`ca2fc697f224b9834472897b1014370665ce47a4`. Further protected RC10
observations showed [five locators matching different Actors after room re-entry](milestones/M04-ownership.md#kyoto-room-exit-and-re-entry).
In the [first R1 challenge](milestones/M04-ownership.md#kyoto-first-challenge-entry),
an [Actor address, selector and slot recurred with a different combat unit](milestones/M04-ownership.md#kyoto-repeated-actor-address-in-one-battle).
The [boss locator](milestones/M04-ownership.md#kyoto-boss-slot-after-battle)
returned `missing` at results without a Scene load. The run stopped on
the equipment screen. Cleanup passed, but the lifecycle check timed out.

[PR #54](https://github.com/rebelshadowrm/FDKss/pull/54) merged the
slot regressions at `986621018bfc7b3471905f417857557e80bfe9d9`. A fresh
protected RC10 run [returned to the dungeon](milestones/M04-ownership.md#kyoto-return-to-identical-dungeon-slots)
after one reviewed Back input. Two matching positions belonged to
different Actors on the second visit. The first visit's load sequence
rejected both stale lookups. Both lifecycle traces and restoration passed.

[Continuing from the isolated autosave](milestones/M04-ownership.md#continuing-from-the-cleared-door)
preserved the player position and all five changed flags. The new process
exported the same 4,292 stored records, but the two selectors occupied
different slots. Flag `12065` stayed clear.
[PR #55](https://github.com/rebelshadowrm/FDKss/pull/55) merged the
revisit checks at `bb62c108fcbfa70fbb161308a0d6e07d143b2cdf`.

Two further RC10 runs verified the menu exit and the
[lower passage](milestones/M04-ownership.md#kyoto-lower-passage).
The root slot count changed from 481 to 479 and then 480 during
one load. The exports still matched the class and name in two slots
where the original selectors were no longer observed. The event was
active and flag `12065` remained clear at the last check.

The [optional count check](milestones/M04-ownership.md#check-direct-slot-counts)
passed on the local Windows install for all eight pinned builds. A fresh
Kyoto passage confirmed the change of occupants and matched the fourth
dialogue entry of `EV_01_09_00`.

[PR #56](https://github.com/rebelshadowrm/FDKss/pull/56) merged the check
at `6c0086e72805508481fe1585b849f173e6b09f0d`.
[RC13](RELEASES.md#published-v080-rc13) shipped that commit. The packaged
inspector matched 128 independent readings across all eight builds and
returned no rows for all 16 groups with a changed count. An unchanged
count can still hide a different occupant.

[PR #57](https://github.com/rebelshadowrm/FDKss/pull/57) recorded RC13 at
`37c9aca42735657484a69ecaff5aabb5f2d69e22`.
Further [Kyoto passage checks](milestones/M04-ownership.md#kyoto-barrier-tutorial)
on RC10 reached the barrier tutorial, observed flag `12065` and dismissed
the panel. The same 479 ordered slots appeared on both sides of a
480-slot observation. The stock save stayed unchanged.

[PR #58](https://github.com/rebelshadowrm/FDKss/pull/58) added the
[slot pose count check](milestones/M04-ownership.md#watch-an-actors-slot-count)
at `0d616f436d30bb25d1945aa96b0602ee015a400f`. On the development build, two
Kyoto watches expecting 479 slots restarted when the count rose to 480
and returned to 479.

The [RC14 package checks](milestones/M04-ownership.md#rc14-package-checks)
passed on all eight pinned builds. Across 26 samples before and after
Lua reload, the watches matched all 182 transform components and withheld
every stale-count sample. All 130 watches stayed quiet after cancellation.
Each game exited normally and the original profile was restored.

[PR #59](https://github.com/rebelshadowrm/FDKss/pull/59) recorded RC14 at
`a182157775a5cb58726e4e681d0998e06e79c46e`.
On a copied save, Kyoto's [post-tutorial autosave](milestones/M04-ownership.md#resume-after-the-barrier-tutorial)
reopened at the same position with flag `12065` set and 479 root slots.

[PR #60](https://github.com/rebelshadowrm/FDKss/pull/60) integrated the
[Kyoto selector and pose watch](milestones/M04-ownership.md#watch-a-kyoto-character-by-selector)
at `8cda44d8970c0d04246ff526094fad03af3bb577`.
The [RC15 package](milestones/M04-ownership.md#rc15-package-checks)
matched all 26 Kyoto selector and pose samples and passed the existing
watches on all eight builds. The seven other builds refused the new
operations. The development run observed two selector changes at the
barrier. A selector can repeat, so Actor lifetime remains open.

The [west mirror observation](milestones/M04-ownership.md#kyoto-west-mirror)
on RC10 found selector `43000` in a temporary 480th slot during dialogue.
The character and slot disappeared between samples. The deferred queue
was empty at each successful read. The release path remains open.

[PR #63](https://github.com/rebelshadowrm/FDKss/pull/63) integrated the
[Kyoto selector lookup](milestones/M04-ownership.md#find-a-kyoto-character-after-its-slot-moves)
at `2c114c62d5d028155f1817da4f7c56d485a39a07`.
The [RC16 package](milestones/M04-ownership.md#rc16-package-checks)
matched 26 unique Kyoto lookups across Lua reload. The other seven
builds refused the lookup. All eight passed the existing pose watches.

During a separate [development run at the barrier](milestones/M04-ownership.md#development-barrier-crossing),
selectors `50100` and `50101` moved from slots 470 and 471 to 468 and
469. Queries for the earlier occupants returned no pose. A selector
can repeat, so lifetime remains open.

[PR #65](https://github.com/rebelshadowrm/FDKss/pull/65) integrated the
[Kyoto selector watch](milestones/M04-ownership.md#observe-a-kyoto-selector-as-slots-move)
at `8c5dfa4a3597bce5fe73ae66acfb11e61c5542e9`.
The [RC17 package](milestones/M04-ownership.md#rc17-package-checks)
matched 26 unique observations before and after Lua reload. The seven
other builds refused the watch. All eight passed the existing pose checks.

In a separate [development crossing](milestones/M04-ownership.md#development-watch-at-the-barrier),
the watch followed two selectors into new slots and reported two missing.
A replacement between polls can go undetected. Actor lifetime remains open.

[PR #66](https://github.com/rebelshadowrm/FDKss/pull/66) recorded RC17
at `88b03dc4bac281069913e58414909a7986be4507`.

[PR #67](https://github.com/rebelshadowrm/FDKss/pull/67) added the
[bound slot pose reader](milestones/M04-ownership.md#bound-slot-poses-across-updates).
[PR #68](https://github.com/rebelshadowrm/FDKss/pull/68) corrected the
eight-game installation and Actor guides at
`2f93f6c2cd1ca2728fa66b375855eae0224f4911`.

In the [RC18 package checks](milestones/M04-ownership.md#rc18-package-checks),
52 readers returned 156 poses that matched independent observations on
all eight builds. In a separate Kyoto crossing, six earlier readers stopped
after slot count changes. Actor lifetime remains open.

[PR #69](https://github.com/rebelshadowrm/FDKss/pull/69) recorded RC18 at
`95e524dd7dfc43a901ae86b7872a1ae732440dbd`.

[PR #70](https://github.com/rebelshadowrm/FDKss/pull/70) added
[bound player locations](../reference/scene-actor-spatial.md#track-one-player-selection)
at `42d21587725f969b9b277380e1d7a8bee4e98a52`.
In the [RC19 package checks](milestones/M04-ownership.md#rc19-package-checks),
126 copies matched 42 independent samples on seven builds. Kyoto refused
the operation. After a return to title and a second load of the same map
on Sky 1, an idle reader detected a stale player. The replacement had a
different address. Continuous identity and natural same-address reuse
remain open.

[PR #71](https://github.com/rebelshadowrm/FDKss/pull/71) recorded RC19 at
`20c17fffe34c40889559b6d16080518cb4b8dd78`.

[PR #72](https://github.com/rebelshadowrm/FDKss/pull/72) added the
[party inventory reader](../reference/engine-api.md#compare-party-stock-for-one-player-selection)
at `c3c47a494485bc08c3cc4f580373b2f5faef30b0`.
In the [RC20 package checks](milestones/M04-ownership.md#rc20-package-checks),
both Sky builds matched independent copies before and after Lua reload.
The other six builds refused the call. On Sky 1, one reader stopped at
title and a second stopped after the same map loaded again. Live stock
stayed stable. Changes to counts and marks have synthetic coverage.

[PR #73](https://github.com/rebelshadowrm/FDKss/pull/73) recorded RC20 at
`fb75120bc7f14531b08f491eaf5d8b3395a1f187`.

[PR #74](https://github.com/rebelshadowrm/FDKss/pull/74) added the
[offline event index](milestones/M12-offline-assets.md#event-index)
at `ada05f9857797746e3d5194e543de03cff1f62b5`.
The [RC21 package checks](milestones/M12-offline-assets.md#rc21-package-checks)
matched the independent reader on all eight games. In Kyoto, event 1283
points to `EV_01_18_04` in `01_18_04.dat`. The declaration gives a
place to look for the character release. Execution order remains open.

[PR #75](https://github.com/rebelshadowrm/FDKss/pull/75) recorded RC21 at
`5f96c43a4810bbe6b096f59f01446c8446954e56`.

[PR #76](https://github.com/rebelshadowrm/FDKss/pull/76) added the
[local call search](milestones/M12-offline-assets.md#local-call-candidates)
at `42ba803f82cf67dc815be5b898151b0a18d8e881`.
The [RC22 package checks](milestones/M12-offline-assets.md#rc22-package-checks)
matched an independent reader on all eight games. Kyoto events 1280,
1283 and 1405 all contain a candidate call to `chr_release` with
argument 1. Events 1283 and 1405 also share the field `d0200`.

[PR #77](https://github.com/rebelshadowrm/FDKss/pull/77) recorded RC22 at
`87fe17731414e89e2a7ac70412a0277eacd60bc0`.

[PR #78](https://github.com/rebelshadowrm/FDKss/pull/78) added the
[event call search](milestones/M12-offline-assets.md#event-call-search)
at `75bbc004a55d87334ff60ff0ea2fd908fb882294`.
The [RC23 package checks](milestones/M12-offline-assets.md#rc23-package-checks)
matched the independent readers on all eight profiles. In Kyoto,
20 `chr_release` sites linked to event rows. Eleven others, including
one in `EV_01_15_00_END`, had no matching event row.

[PR #79](https://github.com/rebelshadowrm/FDKss/pull/79) recorded RC23 at
`e26ebe345b5eb94014c948e7577f5895ad84dba8`.

[PR #80](https://github.com/rebelshadowrm/FDKss/pull/80) added the
[typed argument search](milestones/M12-offline-assets.md#typed-call-arguments)
at `e7627be4a137e2b1df04dbc80619425791a2cb3e`.
The [RC24 package checks](milestones/M12-offline-assets.md#rc24-package-checks)
reproduced the eight-profile results. In Kyoto's `EV_01_18_04`, four
`wait` sites have a float argument of 1.5. Only the site at 124429
follows the `chr_release` candidate at 124405 in file order.

[PR #81](https://github.com/rebelshadowrm/FDKss/pull/81) recorded RC24 at
`b9d8d97e68f4d6ea8ff838474cba2129be4b1e20`.

In earlier [Kyoto route checks](milestones/M04-ownership.md#kyoto-planner-and-release-callers),
one run reached the illustrated redraw explanation. The controller
stopped before sending input there. Two read-only queries reported
timeouts and left the lifecycle checks incomplete. Both runs closed normally and
restored original data. The order of removal remains unresolved.

[PR #82](https://github.com/rebelshadowrm/FDKss/pull/82) added
[recovery for the stored Scene observer](milestones/M03-typed-inspection-and-watches.md#rc25-package-checks)
in [RC25](RELEASES.md#published-v080-rc25) at
`635c7b30fd9575fbfa1e4bdef7fb2c4f818f0f2c`.
The package passed protected field and reload checks on all eight builds.
Six support the interruption callback. Both Sky builds refused the
subscription and kept map ID access. Synthetic tests verified recovery
after a read failure. No such failure occurred in the live runs.

[PR #83](https://github.com/rebelshadowrm/FDKss/pull/83) recorded RC25 at
`b37e3a8c67372ef9e50bec02d3748a7923bec7b3`.

In a later [Kyoto run](milestones/M04-ownership.md#kyoto-console-observations),
all 1,348 timed reads completed. The cause of the two earlier
interruptions remains unknown.

[PR #84](https://github.com/rebelshadowrm/FDKss/pull/84) shipped
[console wait diagnostics](../reference/tools.md#console-transfer-timeouts)
in [RC26](RELEASES.md#published-v080-rc26) at
`050c8d7e2b4c0c53505ca5eaab743c159ed3482c`.
The [downloaded package](milestones/M04-ownership.md#rc26-package-checks)
passed protected lifecycle tests on all eight builds. Separate client
tests verified reply timeouts without replaying the command.

The two observed Close patterns passed offline checks. Use a fresh
copy for the next run and confirm each explanation before input.
Stop before choosing a card, redrawing or starting a class.

Trace Kyoto's stock EV_01_18_04 dungeon event from a copied save, then compare its character release with the deferred list and the Scene slot.

Machine state and prior consumer checkpoints remain in ignored records.
