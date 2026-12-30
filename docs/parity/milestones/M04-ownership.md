# M04 Native lifetime and general-object prerequisites

## Sky Actor page issuance

[Decision](../DECISIONS.md#guard-cached-sky-actor-pages) ·
`P03.sky.cached-page.issuance` · Sky 1 and Sky 2.

December 30, 2026. The Windows profile fixture copied a one-Actor Scene
and held the first reference. A worker then notified the lifetime registry
of destruction after the fixture removed that Actor from the Scene. The
memory remained readable. On both Sky adapters the first reference expired,
but another page request in the same update issued a new reference with
status `current`. A constructor notification at the same address also
allowed a new reference from the old page.

RC27 records the lifetime registry revision at the owner update boundary.
A constructor, destructor or registry reset changes that revision before
the next selection. The adapters compare it under the registry lock
when issuing a reference, then check again before delivering the page.
The lock never covers game reads or result callbacks. A later notification
can still expire a selected reference during delivery. Recheck each use.

The first repair sampled too late when the first request followed a
retirement or retried a failed copy. The revised Windows tests cover both
cases, the next page of an interrupted search, filtered and empty results,
worker retirement and same-address reuse. Both adapters refused stale
pages without a cursor or references. On the next update, an empty
collection stayed empty, a replacement received a distinct reference and
an unaffected Actor kept its reference. The tests also distinguish
temporary unavailability from expiry in property reads.

One development timing run exceeded the Sky 1 limit. A matched comparison
rotated RC26, the initial guard and the revised implementation across
four logical processors. Each build ran 12 times per profile with seven
sets of 128 calls after warmup. Median time per synthetic 63-Actor page
was 149 microseconds for Sky 1 and 87 for Sky 2 in the revision, within
the original limits of 192 and 125 microseconds (rounded). This measures
enumeration overhead only.

## RC27 package checks

The [released package](../RELEASES.md#published-v080-rc27) ran in two
fresh processes per Sky build. Each checked two Lua generations with two
samples at least ten owner updates apart. Independent reads before and
after each query agreed on the field, Actor order, player, direct slots
and copied values. Both page sizes (1 and 32) matched all 87 Actors in
Sky 1 and 195 in Sky 2. All 16 samples also rejected an incorrect name,
an oversized page and a reference with a deliberately changed epoch.

The other six [pinned builds](../../reference/installation.md#pinned-game-builds)
each passed one protected process with six independent current Scene
comparisons. Kyoto used `scene/d0052.json`. All ten processes verified
native updates in both generations, stopped each generation once,
restored hooks and closed normally. Original profile data and display
settings matched after exit. Copy-local save changes stayed within the
expected files.

The controlled fixtures establish interruption at the selection boundary.
Steady fields and a deliberately stale epoch cannot establish coverage
of unobserved retirement or natural address reuse.
The [Kyoto deferral](../DECISIONS.md#defer-the-kyoto-classroom-route)
applies at every handoff. Earlier proposals below are historical.

## Guarded Sky 1 reference reads

Two fresh protected runs from the published RC5 package exercised the
selected Sky 1 Actor. The current reference stayed valid while at least
20 owner updates advanced in each generation. Independent reads
matched the stored class, name `chara`, entity ID `0`, XYZ, and the
direct Scene slot. The installed ObjectProbe reopened the same slot
and agreed with the held reference copy. A fresh Lua generation
reacquired the reference after reload.

A control changed only the Scene epoch in the reference. The status
reported `expired` and the property read refused. Each game exited
normally and restored the original saves and settings. The later Return to
Title trials verified natural removal for the selected player Actor. Same-address
Actor reuse and general retained ownership remain open.
[Actor reference interface](../../reference/engine-api.md)

## Sky 1 destructor evidence

The 28 opt-in discovery and caller tests passed with the pinned local evidence.
A fresh scan of the pinned Sky 1 executable identified 28 complete static
cleanup caller walks and one incomplete walk. The selected character's
deleting-destructor body decoded completely. The direct-call scan found no
direct caller for that entry and leaves indirect dispatch unresolved.

The protected Return to Title route verified the selected Actor's destruction.
A same-address Actor replacement still requires a separate natural observation.
Record Scene epoch changes separately from destructor events.

## Copied Sky inventory

The published RC6 InventoryExport example copied sparse stock and
selected acquisition marks before and after reload. Sky 1 matched 202 held
entries in `mp0000` and Sky 2 matched 906 in `mp2000`. Each run compared
all 5,000 candidate IDs across ordinary and wide storage and 15 selected
records. The original manager and getter bodies matched their pins.

Both trials refused duplicate or out-of-range requests, preserved an existing
filename, and verified the prior JSON bytes across reload. Each game
closed normally and restored its original saves and settings. The runtime
regression covers an empty export and the maximum 5,000-row export.
[Export copied inventory](../../reference/engine-api.md#export-copied-inventory)

## Sky 1 title controller

The pinned field-manager publisher allocates the controller and fills its
callback slots. The original TopMenu creation callback stores the constructed
menu in that controller. Later indirect dispatch remains unresolved.

Two ordinary launches on separate desktops each observed the TopMenu class
and active record index zero in three consecutive samples. The two copied-save
resumes observed an empty controller slot after manager creation. All four
sessions closed normally and restored their original saves and settings.

The installed diagnostic checked the original publisher and dispatcher bodies,
matched the active record and TopMenu against independent process reads, and
reported an empty controller slot on copied-save resume. The maintained
protected title route recorded three advancing samples and replayed both the
foreground and save-restoration checks. The original title cleanup disposes
the controller before clearing the manager slot, so the operation publishes
only copied values. [Sky 1 title diagnostic](../../reference/title-phase.md#sky-1-title-diagnostic)

The RC7 archive repeated the maintained title route and both independent diagnostic comparisons. A separate protected observation matched five menu records with stored command IDs 0 through 4. The original constructor associates command zero with Continue. The settled title sampled that selection in state 5 without input.

## Protected Sky 1 Continue

Two fresh runs used the published RC7 runtime with a staged test helper.
An ordinary launch reached the settled TopMenu with Continue selected.
The first Enter press opened the original Continue confirmation. Its default
choice was index zero in three stable samples. The second Enter press took
that choice through the original load states.

In both runs, three stable independent reads matched the copied `save000`
contract in `mp0000`, including the player's position and an empty battle
roster. The title controller was absent in those reads. Both releases were
verified on the owned window thread. The original input handler was restored
after detach, and each game closed normally with its original saves and
settings restored. The desktop remained separate from the active input
desktop throughout the runs.

## Protected Sky 1 Actor destruction

Two fresh runs used the published RC7 runtime with a staged test helper and a
copied save in `mp4041`. The verified background update setting let the field
controller advance while the desktop stayed separate. The original CampMenu,
System and Return to Title confirmation handled the inputs.

The held player Actor was current in the field, in System and at confirmation.
Each return emitted one event for the held Actor's address and exact class.
Independent reads found the old Actor absent from the Scene's direct slots
after return, even though the Scene address stayed the same. The held reference
reported `expired`, and reading its position raised the expired-reference error.

One run continued to the same copied field in the same process. The new player
Actor matched the independently read field at a different address. Its reference
was current while the held reference stayed expired. Same-address Actor reuse
and retained ownership beyond the selected scope remain open.

Both runs verified key releases, restoration of the original input handler and
background preference, normal game exit, and restoration of the original saves
and settings.

## Kyoto title Actor retirement

Protected Continue runs used the published RC7 runtime and a staged test
helper. The selected `chara` Actor was in the fourth direct slot of
`scene/e9999.json`. The original Continue route loaded the copied save into
`scene/d0052.json`. Independent reads found 404 Actors across the field Scene
tree and found no slot containing the old Actor address. The root Scene
address stayed the same.

The pinned original retirement branch removes the Actor from the Scene list
before calling its deleting destructor. The helper observed one entry and one
return with deleting flag `1`, on a different thread from the Framework
owner. Two independent call stacks matched the original worker callback
chain up to its thread entry. Original code supplies that entry to
`CreateThread`.

Each accepted run restored the original destructor slot and exited normally.
The protected runner verified save restoration and an unchanged foreground
desktop. The evidence covers the selected title Actor on the pinned Continue
route. A synchronization contract for retained Kyoto references and safe
reacquisition after same-address Actor reuse remain open.

## Kyoto Continue job completion

The pinned Scene state saves the submitted job ID and polls for its removal
from the original queue. The worker releases the queue lock before invoking
the job callback. It reacquires the lock and removes the job after the
callback returns.

Protected tests matched the submitted job ID to the title Actor's destruction
and the Scene state's pending and completed results. The Scene state polled on
a third thread, separate from both the worker and the Framework owner. The
first completed result followed the destructor's return. The Framework owner
ran mod update callbacks between the first pending result and completion.
Those updates alone cannot establish that the transition has finished.

The tested handoff covers the pinned Continue job. Retained references need a
lifetime contract that covers concurrent retirement and replacement.

## Kyoto Actor pages during Continue

Two fresh protected runs compared the installed RC7 Actor page for the fourth
root Scene slot with independent slot and path reads. Before Continue and
again while the job was pending, the page copied the selected title Actor.
After the destructor returned and before the game reported job completion,
the same request returned an empty page. After the copied field settled it
returned a field row with different class or name metadata.

The helper preserved the original Actor vtable throughout each run and
verified restoration of both observed function bodies before detach. A
settled Lua query returned one field row after restoration. Both sessions
closed normally and restored the original saves. These observations cover
one copied page on the pinned Continue route. Other retirement paths and
same-address Actor reuse remain open.

## Kyoto field retirement dispatch

On the pinned build, the Application publishes separate update callbacks for
states 2 and 3. Its indexed dispatcher selects the callback, and both callbacks
can reach the field Manager's update routine. Under the Manager lock, the
routine appends pending registrations to the Scene and separately checks the
deferred deletion list. A separate Manager removal routine can erase the Actor
immediately or append it to the deferred deletion list. When the update finds a
deferred entry whose Actor and linked-object flags permit deletion, it erases
the Scene entry and invokes the original deleting destructor.

The original ParallelUpdate replay verified the worker's Application dispatch
and the failed-wait and stop paths. In two fresh protected RC8 runs, independent
reads matched both registered callbacks in the copied field. The worker's
native thread ID belonged to the owned game and differed from the Framework
owner's ID before and after reload. Both sessions closed normally and restored
the original saves.

The deferred deletion list stayed empty in all six observations per run. A
natural field route through the deferred branch remains open.

## Kyoto registration during Continue

Three fresh protected Continue runs with the published RC8 package sampled
both lists from title confirmation into the copied field. Each observed 12
pending Actor registrations and an empty deferred deletion list. Two runs
also copied the direct Scene slots and matched each queued Actor address to
one settled slot. The pending list was empty when the field settled. The
sessions closed normally and restored the original saves.

The 1,023 accepted samples cover the Continue registration path. One sample
was discarded when the field changed during the read. Natural deferred
deletion in the field remains open.


## Sky reference invalidation during inspection

The Sky reference inspector returns `expired` when it observes invalidation
after the membership refresh, vtable read, or type check. The Windows
regression expires the stamp during each stage. Expiration during membership
refresh skips the vtable read. Expiration during the vtable read skips
the next type check.

Fresh protected runs from RC9 verified both Sky profiles before and after
reload. Each compared the held player Actor against independent class,
name, and position reads and refused an altered Scene epoch. The Sky 2
position comparison accommodates 0.0001 units of idle drift. Both runs
verified original profile restoration. Same-address Actor reuse and
general retained ownership remain open.

## Kyoto monster table ownership

On the pinned Kyoto build, the field initialization script loads the monster
table through the game's resource cache. The loader publishes the cache
result to the game-owned data-table holder. Original shutdown code invokes
the holder's deleting destructor before clearing the Manager slot. The
holder releases its resource through the cache, which can retain an entry
at zero references for deferred reclamation.

Two fresh protected RC9 runs observed an empty holder at title confirmation
and six loaded records in the copied field. Each matched the stored names and
Actor IDs to the source table. The holder, resource, and one-reference cache
entry stayed the same across FDKss reload and detach. Two separate protected
ordinary close runs observed the Manager clear the holder slot before the
Manager root cleared. All four runs closed normally and restored the saves.

These observations cover game-owned table membership and ordinary shutdown.
The protected Return to Title test below covers the field unload separately.

## Kyoto protected Return to Title

Two fresh protected RC9 sessions continued to the copied field and used
Camp System to return to the title. The test delivered six bounded game
keyboard inputs on the unswitched Windows desktop and verified each key
release. The Framework owner held each press until the original frame
timestamp advanced. Kyoto's own input and menu updates selected Return
to Title and accepted the affirmative response.

In both sessions independent reads observed the monster-table resource
pointer clear while the original data-table Manager and holder stayed
present. The second run confirmed the cache entry held one reference
before the choice, matched the original field unload body, and observed an
advancing title controller. The original field unload calls the cache
release routine before clearing the resource pointer. The final timing of
cache reclamation remains open.

The two runs accepted 6,260 samples and discarded four samples that changed
during the read. The deferred Actor list was empty in the accepted samples.
This leaves the deferred deletion path open. Both games detached, closed
normally, and restored the original saves.

## Kyoto projectile registry

The original field unload calls the battle Manager's projectile cleanup,
which walks the preallocated entries and calls the field Manager's Actor
removal for every non-null Actor. It passes zero for the force-defer
argument. The original removal routine can still defer based on the Actor
or linked-object flags.

A fresh protected RC9 run found four registered character Actors before
Return to Title. The same projectile registry became empty while the
field scene was still current, then held four different Actor addresses
after the title loaded. The deferred list stayed empty in the 3,287
accepted transition samples. Registry membership establishes that the
pool entries changed. The guarded observations did not time each
Actor destructor or test same-address reuse.

The protected Camp cancel input restored the same field player. Two
fresh sessions processed eight frames of the bound Left Shift input,
advanced the Shooting charge timer, and observed no active projectile or
deferred entry in 30,003 accepted samples. The second run matched the
copied ability table to the live data and found Shooting 1012 disabled.
The original player dispatch requires that ability.
The recorded runs detached, closed normally, and restored the saves.

In the second September 2 exercise, examining the Soul Mirror enabled
node 88, Shooting 1012. Independent reads matched the live rows to the
copied ability table. A fresh protected Continue from the dungeon
entrance replayed the unlock and processed one frame of Left Shift. The
original input update accepted the press and released the key.

The first pool entry's active ID changed from 0 to 10 and back to 0 over
nine field ticks. The registry, its four entries and their Actor addresses
remained stable. The deferred deletion list stayed empty in 17,226
accepted samples. This verifies retirement of the shot within the pool.
The run passed the protected RC9 core lifecycle checks, closed normally
and restored the original profile.

In a separate fresh RC9 run, the Framework owner released the shot key
and pressed Escape after the active ID appeared. The stock menu froze
the field with ID 10 still active. The shot stayed active through the
System menu, affirmative confirmation and the start of field unload.
In the same registry, all four entries cleared while the dungeon scene
was still current. The title scene then registered four different Actor
addresses with inactive IDs. The deferred list stayed empty across
216,503 accepted samples. Two changing snapshots were discarded.

The original unload and Actor removal bodies matched their pinned hashes,
and independent title-controller reads advanced after the transition.
The original profile was restored after normal process exit. The generic
RC9 lifecycle check timed out on its fixed dungeon-scene expectation
after the intentional return to title. The transition verified removal
from the pool. Per-Actor destruction timing and a natural deferred Actor
deletion remain open.

## Kyoto costume Actor rebuild

A fresh protected RC9 Continue opened the September 2 training field
from a copied save. The stock inventory granted Rei's blue Hirasaka
Komachi costume from an installed add-on. The Protection menu equipped
the costume, and Rei wore it after returning to the field. Removing it
through the same menu restored Rei's academy uniform in the field.

An independent observer followed the player's option-child collection
and the Scene's direct registrations during both changes. The parent
Actor address stayed the same. Each change reduced the Scene count from
479 to 472 while all seven child registrations cleared. The replacement
collection filled before the Scene returned to 479. One address from
the equipped costume appeared again in the restored collection after
an observed gap in Scene membership. A retained address alone cannot
establish continuous membership through these changes.

The deferred deletion list stayed empty across 130,764 accepted reads.
Nine reads were discarded. The observation proves the membership gap
and address reuse. Destructor timing and a natural deferred deletion
remain open. The protected lifecycle passed, closed normally on the
secondary desktop, and restored the original profile.

## Kyoto prologue boss Actor replacement

A protected RC9 replay entered the prologue boss scene and progressed
through both original combat phases and the post-battle event. An
independent observer copied the battle Manager's Monster entries, their
Actor addresses and the matching Scene slots throughout the fight.

The first and second Monster selectors initially occupied Scene slots
72 and 73. Each Actor set and cleared its asset-work flag while
registered. Both registrations later cleared. A different Actor used
the second selector in slot 72 and completed another observed asset
load. The Scene instance stayed the same during those changes.

The deferred list stayed empty across 401,007 accepted reads of the
boss scene. A second observer followed Scene changes from the Soul
Accel lesson and also sampled an empty list. The lifecycle passed,
closed normally on the secondary desktop and restored the original
profile. Natural deferred deletion remains open.

## Kyoto WaveBattle Actor removal

A fresh RC9 replay took the stock monster door into the training arena
from a copied save. Independent reads matched the original inactive,
active and completed WaveBattle dispatches. The encounter recorded four
regular enemy selectors and the boss selector reaching zero HP. Each
selector showed an asset-work flag while registered during the run.

The deferred list stayed empty across 446,499 accepted arena reads.
Seventeen changing reads were discarded. A separate observer accepted
142,601 reads after the original return to the training dungeon and
also sampled an empty list. The game closed normally on the secondary
desktop and restored the original profile. The scoped scenario stopped
before the separate core reload check.

The pinned event table maps EV_01_18_04 to the training dungeon. Its
compiled script contains a character-release call candidate. The
running game's command table matched the native removal handler for
that command. Live reachability and the target Actor's lifetime remain
open.

## Large Kyoto Scene and slot replacement

The protected training dungeon exceeded RC9's aggregate traversal limit.
The installed development runtime copied 42 Scenes with 4,290 direct
references before the portal crossing and 4,296 after runtime reload.
Both exports covered 174 page requests across two sweeps. Independent
reads around each export matched the hierarchy, counts, concrete classes,
direct slots and first-name bytes. The installed filter and exact-slot
inspector matched the selected records. The five full projections still
refused this tree. Index and path pages agreed on a filtered 64-row page,
its continuation and the last match in Scenes 34 and 42.

The root's slot 480 held a named Actor, became missing on exit and
matched the same name and class at a different address on re-entry.
The stored Scene and observed load sequence did not change. Wrong-name
reads returned missing. The independent inventory discarded a changing
read during re-entry. The selector observer accepted 153,438 samples
and rejected two, with an empty deferred list in the accepted samples.
The original profile and display mode verified after normal exit.
Same-slot replacement remains a limitation of saved locators. Deferred
deletion, retained Kyoto references and general ownership remain open.

The [published RC10 package](../RELEASES.md#published-v080-rc10) repeated
the portal crossing on a fresh copied save. Independent reads confirmed
the 42 Scenes and both totals. Each export made 174 page requests over two
sweeps. All five full projections refused the tree. The class filter and
index and path pages agreed on the first 64 matches, continuation and
final row in Scenes 34 and 42. The installed query and slot inspector
matched the independent reads. The reader refused a changed load sequence,
slot 4,097 and a 65-row request.

Slot 480 was empty on exit and held a different Actor with the same
locator on re-entry. The Scene and load sequence stayed constant.
The selector observer accepted 142,410 samples and discarded three.
The deferred list stayed empty in the accepted samples. All nine input
steps had verified captures. Two unavailable startup captures were
excluded. The game closed normally on the secondary desktop and the
original profile and settings verified after exit.

## Kyoto training event prerequisites

The protected portal replay landed nearest the first of three R1 entrances
in the pinned Scene.
The map script sends all three monster doors to the same entry event.
The clear routine tests three door flags and has a branch that sets the
flag referenced by the next training event, `EV_01_09_00`. Two table rows
share the clear event code and reference different sets of flags. The
earlier WaveBattle clear alone cannot establish this later transition.

The target `EV_01_18_04` follows a separate sequence that includes another
field. Its main function calls the character-release wrapper with selector
`1`. The script checks matched the calling function, return offset,
argument, callee and wrapper command. Live event
selection, command dispatch and retirement of the selected Actor remain open.

## Kyoto moving platform and enemy removal

After publication, a separate protected RC10 replay reached the first R1
room. Selector `60000` occupied direct slot 480 before the enemy's defeat
and disappeared from the Scene. The observer accepted 39,343 samples.
The deferred list stayed empty in those samples. This establishes a
change in registration. The Actor's lifetime remains unknown.

With input idle, the installed inspector read the moving platform
`Move_r1_a_01` at direct slot 212. All 60 reported heights fell between
independent reads taken immediately before and after each query. All
three values agreed in 32 samples. The inspector returned 32 distinct
heights from −21.5 through −17.5. A wrong name returned `missing` and a
stale load sequence returned `scene-changed`. The reads were sequential
and provide no atomic snapshot guarantee.

An ordinary jump on clear ground rose 3.24 units without moving east.
Jumps below the platform rose less. Flags `6802` and `12064` were set at
entry and at the end. The three door flags, `6805` and `12065` stayed
clear at both checks. The game closed normally on the secondary desktop.
The original profile and display settings verified after exit.

## Kyoto moving platform crossing and proximity

Two further protected RC10 replays used separate copies of the same save.
A 25-frame eastward jump caught the edge of platform 212. A second jump
pulled the player onto it. In the first replay, 162 hanging samples and
161 standing samples followed the platform over its four-unit travel.
The player's height relative to the platform changed from about −1.05 to
+1.00. The installed inspector returned heights inside the independent
before-and-after bounds for all 248 reads across slots 212, 215, 216 and
217. Each slot rejected a wrong name and a stale load sequence.

Walking off the high end dropped the player to the floor. In the second
replay a 42-frame eastward jump crossed the gap, and two climbs reached
the upper ledge. Both movement and jump keys were released. The second
motion comparison retained 173 hanging and 189 standing samples. It
excluded 17 samples where the motion or depth check failed.

Selector `60004` disappeared from the nearby list as the player changed
height. During 123,149 accepted samples the registration stayed in direct
slot 481. The installed inspector and independent position reads agreed
at four points, including outside the proximity window and after return.
This is a negative control for retirement. Loss of proximity alone gives
no evidence that the Actor left the Scene. No deferred entry was observed.

Both runs closed normally and restored the original profiles.
The door flags, `6805` and `12065` were still clear at the final checks.
The stock release in `EV_01_18_04` and receiver lifetime remain open.

## Kyoto slot reuse within one load

A protected replay used the installed RC10 inspector and a separate
registration observer on the September 2 training save. After Game Over,
loading the last save returned to the same field. The sampled Scene and
manager addresses matched across the reload. The observed load sequence
advanced from 1 to 2.

Before reload, selector `60000` occupied direct slot 480. One sample
during reload still found the selector in the manager after its Actor
had left the Scene array. The next distinct sample, 15.861 ms later,
found neither registration. That interval measures sample spacing.
It gives no bound on the Actor's lifetime.

With sequence 2, the installed inspector returned `missing` for the
empty slot, then `unique` when `60000` registered at a different address.
After that enemy's defeat, the same path, slot, class and stored name
again returned `unique`. Independent reads on both sides of the query
found selector `60002` at a third address, agreed with the copied
position and found no remaining slot for the previous Actor. The load
sequence was still 2. A wrong name gave `missing`. At each check the
sequence 1 locator returned `scene-changed` without values.

The observer accepted 221,071 samples at entry, 92,328 during the
reload and 250,398 on return. It refused 31 samples and excluded one
outside the field. The deferred list was empty in the accepted samples.
These sequential observations demonstrate slot reuse. They leave
destruction, same-address Actor reuse and retained references open.

## Kyoto second moving platform

On the return trip, a 42-frame westward jump caught platform 215 at its
low pause. Both keys were released. Two moving traces exceeded the
comparison tolerance. A separate check used only pauses where three
player readings and two interleaved platform readings were stable.
At both heights, the vertical offset was −1.05 while hanging and +1.00
after climbing. The comparison kept 146 hanging and 143 standing samples
and excluded 144 and 146 respectively.

All 70 installed reads of each of slots 215 and 217 fell within the
independent before-and-after bounds. A receipt check compared a tuple
with a decoded JSON array. The recorded bytes were unchanged when all
140 rows and the process identity were checked again. Four expired
requests never applied. The run closed normally on the secondary desktop
and restored the original profile and display.

The player reached the west edge at X 34.68. Flags `6807`, `6808`,
`6809`, `6805` and `12065` remained clear.

## Kyoto shifts in direct slot order

A protected RC10 replay followed the end of the training Scene's Actor
array over three loads of the same dungeon. Two ordinary Game Over
reloads advanced the observed sequence from 1 to 2 to 3. The Scene and
manager addresses sampled before and after each reload were unchanged.
After the first reload, the installed inspector refused four ordinals
from the first export with `scene-changed` and no copied values.

Within each load, selector `60004` and its sampled Actor address matched
on both sides of a change in the array. The table uses one-based slots.

| Load | Earlier entries removed | Slot before | Slot after | Later result at 484 |
| --- | ---: | ---: | ---: | --- |
| 1 | 1 | 484 | 483 | `unique` for selector `60005` |
| 2 | 1 | 484 | 483 | `unique` for selector `60005` |
| 3 | 2 | 484 | 482 | `missing` |

Independent reads checked the array and manager before and after each of
50 installed inspections. Each of 50 stale sequence controls returned
`scene-changed` without values. The independent reads supplied the
selectors. The public inspector returned the matching class, Scene class
and position, or a missing result. An author following a particular
character must account for changes in slot order even within one load.

Four overlapping observations followed selector `60000`. They sampled
four different Actor addresses. During the first reload, one registration
moved from slot 480 to 476 and then disappeared. During each reload a
sample still found the selector in the manager after it left the array.
The next distinct samples, 16.601 and 28.729 ms later, found neither.
These are sample intervals. No deferred entry was observed and the
samples cannot establish the time of destruction.

## Kyoto arrival at the R1 door

The installed RC10 inspector and independent position reads agreed at
platforms 215 and 217, the moving platform above the door and the door
itself. Each of two protected replays checked 144 positions before the
crossing and 252 after it. Each also refused five wrong names, three wrong
classes and five stale sequences. On the last replay the player jumped
from 215 to 217 and then reached the fixed floor at the door. Each jump
used 42 accepted frames and released both keys. Five subsequent samples
and the client view confirmed the landing.

Three intervening runs stopped after a fall, an out-of-range takeoff
position and a low-health check respectively. They supplied separate
controls. In one, 96 position copies for a moving character fell between
the independent readings, including eight pairs with different endpoints.
In another, 256 copies across four registered characters passed. Nine
nearby lists omitted selector `60004` while it remained registered.

The last run excluded three expired input requests, two unreadable
captures and one hanging sample outside the strict height tolerance.
All five runs closed normally on the separate desktop and restored the
original profiles and displays. At the door, flags `6807`, `6808`, `6809`,
`6805` and `12065` were clear. The player had yet to examine the door.
The stock `EV_01_18_04` release and retained Actor lifetime remain open.

## Inspect several exported slots

The [inspector](../../reference/actor-export-query.md#export-and-filter-direct-actor-slots)
takes up to 64 different ordinals from one direct-slot export. It checks
the saved process, module and Scene before and after each read. A late
Scene failure discards the earlier copies. If an occupant is missing,
the other rows remain available. Those rows can come from different
moments.

### Development checks

Each protected field check exported the Scene, selected eight ordinals in
descending order and compared the installed results with independent
reads around the command. All 128 positions matched bit for bit. All 16
altered exports returned `scene-changed` with an empty list. The two Sky
games used a different Scene identifier. The other six used a different
observed load sequence.

| Pinned build | Positions before Lua reload | Positions after Lua reload | Protected processes accepted |
| --- | ---: | ---: | ---: |
| Kyoto Xanadu | 8 | 8 | 1 |
| Ys X: Nordics | 8 | 8 | 1 |
| Ys X: Proud Nordics | 8 | 8 | 1 |
| Trails through Daybreak | 8 | 8 | 2 |
| Trails through Daybreak II | 8 | 8 | 2 |
| Trails beyond the Horizon | 8 | 8 | 2 |
| Trails in the Sky 1st Chapter | 8 | 8 | 2 |
| Trails in the Sky 2nd Chapter | 8 | 8 | 2 |

Where two processes are listed, both completed the full lifecycle. Each
ran the export and inspection in one designated Lua generation. The
table counts only the corrected client. An earlier build completed seven
profiles. Two other runs of that build exceeded the 30-second lifecycle
budget and two Sky 2 attempts failed the stable position comparison.
A trace showed that the height of one character changed during a read.

Sky 2 used eight fixed LookPoints for the comparison above. An additional
command in each generation inspected three characters. For all six
positions the independent reader observed the exact component bits during
the command. This checks the copied values without requiring a character
to stay still for the entire command.

A Daybreak I trial with the corrected client missed the final display
sample deadline. The last sample came 558 ms after exit. The limit
was 550 ms. The replacement trial passed the same check. The excluded trials
and the accepted runs closed normally on separate desktops. The runner
verified the original files and display settings after each exit.

The synthetic Lua host tests cover the 64-row boundary, skipped slots, duplicate
names, late failures, absent and missing rows, and the original
single-record output. A separate host test caught a signed-zero conversion
in the original position decoder. Both output formats now preserve the
sign bit. These checks leave Actor retention and atomic snapshots open.

### RC12 package verification

We repeated the checks in the table with the
[published ZIP](../RELEASES.md#published-v080-rc12). All 13 processes
completed on separate Windows desktops. The runner verified restoration
of the original saves, settings and display after each exit. No run in
this set required a replacement.

Before and after Lua reload, each build passed a single-record query,
an ordered eight-record query and a refusal with no rows. The 128 fixed
positions matched bit for bit. In Sky 2, the additional six character
positions matched independent samples during the two commands. A moving
character can have several positions during a command, so this check
compares each row with its own observations.

The packaged client also passed 30 synthetic checks, including the
64-record limit and signed zero. Live groups used eight fixed positions.

## Kyoto room exit and re-entry

In a protected RC10 replay, five locators stopped matching and later
matched again **without a Scene load**. All five Actor addresses changed.
The Scene and manager stayed at their original addresses.

| September 2 training dungeon | First room | Outside the room | Back inside |
| --- | --- | --- | --- |
| Observed load sequence | 1 | 1 | 1 |
| Registered slots | 484 | 479 | 484 |
| Selectors 60000 through 60004 | Slots 480–484 | Missing | Slots 480–484 |
| Addresses shared with the first observation | 5 | 0 | 0 |

The installed inspector queried the five original locators six times each
outside the room and six times each after re-entry. All 30 outside reads
returned `missing`. All 30 on return gave `unique`. Each slot again matched
the same class and stored name. The independent observer accepted 37,805
samples across the round trip and saw neither selector 1 nor a deferred
entry. Of 80 position checks in the two occupied states, 79 were stationary.
The moving copy fell between its independent readings. The run stopped at
low health and passed reload and cleanup.

The synthetic Lua host test repeats the three states with the same export
on all eight profiles. It checks request order, null values during the gap
and fresh positions on return. Changing the observed load sequence or, for
exports without a sequence, the Scene identifier invalidates the whole
group before another slot read.

## Kyoto first challenge entry

Two short walks from the ledge brought up the door prompt. Examining the
door opened the first R1 challenge menu. All 64 position checks at slot 131
agreed with independent reads. Across the approach and interaction, 14,972
accepted samples showed 481 registered slots, no selector 1 and an empty
deferred list. This RC10 trial passed reload and restoration.

Two further trials reached the arena. Their lifecycle checks failed. Both
games closed normally and restored hooks, saves and displays.

- Holding the stock confirmation loaded `scene/b0101.json` from
  `scene/d0200.json`. The load sequence advanced from 1 to 2. Three old
  lookups returned `scene-changed` without values. Selector `60002` appeared
  at different addresses in dungeon slot 480 and arena slot 70. Independent
  checks covered 24 dungeon and 64 arena positions. The lifecycle scenario
  timed out after defeat, before the second trace.
- In another battle, selector `60000` stayed registered at zero HP for
  seven controller observations. When it disappeared, the array shrank
  from 70 slots to 69. The survivors shifted from slots 69 and 70 to 68
  and 69 with their addresses unchanged. The input journal failed before
  the next request was sent. All 14 earlier arena inputs had confirmed
  key releases.

## Kyoto repeated Actor address in one battle

A later RC10 replay found the same Actor address, selector `60000`, status
key and direct slot 68 in two waves. The linked combat unit had a different
address and maximum HP on the second appearance.

| Observation | Registered slots | Occupant of slot 68 | Maximum HP for 60000 |
| --- | ---: | --- | ---: |
| First wave | 70 | 60000 | 443 |
| After removal | 69, then 68 | 60001 | Absent |
| Before the next wave | 67 | No slot | Absent |
| Next wave | 70 | 60000 | 573 |
| Boss | 68 | 61100 | Absent |

Between appearances, 4,924 independent samples and 18 controller checks
found no registration for `60000`. The observer accepted 70,680 samples
from the door through defeat, refused five and excluded one outside the
two Scenes. The lifecycle scenario timed out waiting for the dungeon.

In a separate replay the maximum HP stayed at 443 across a gap of 4,770
accepted samples. The same Actor address reappeared with a different
combat unit, selector `60002` and slot 70. Earlier in this replay the
manager listed the first enemy in four samples before it had a Scene
slot. This trial stopped at the shield tutorial and timed out before
the second trace. Both runs verified exit and restoration.

An address can recur after an absence. These observations cannot
distinguish reuse of an existing Actor from a new allocation at the same
address. They also show why manager membership alone cannot establish
Scene registration.

## Kyoto boss slot after battle

A fresh RC10 replay defeated the first R1 boss, selector `61100`. The
inspector queried the same Scene path, direct slot, class and stored name
before and after the fight ended.

| Observation | Load sequence | Registered slots | Direct slot 68 |
| --- | ---: | ---: | --- |
| Shield tutorial | 2 | 68 | 64 `unique` positions |
| Results | 2 | 67 | 64 `missing` responses |

Every position matched independent reads on both sides of the query.
At results the independent checks found the same Scene and manager.
The boss was absent from the manager list and its earlier address was
absent from the registered slots. Every missing response carried null
values. In contrast, the transition into the arena invalidated all three
dungeon locators with `scene-changed` after 24 matching position checks.

The observer accepted 176,147 samples and refused ten. No accepted sample
showed selector 1 or a deferred entry. The slot change establishes removal
from the array. The time of destruction remains unknown.

The run reached the equipment screen after nine reviewed results inputs.
All 33 field and 119 arena inputs had confirmed releases. The controller
stopped there because its equipment exit covered a different arena. The
lifecycle scenario timed out waiting for the dungeon. Normal exit and
restoration passed. The stock `EV_01_18_04` release remains unobserved.

## Kyoto return to identical dungeon slots

A fresh protected RC10 run returned from the first R1 challenge. It
started on the pinned Kyoto build with a copied save. The Scene load
sequence advanced from 1 in `scene/d0200.json` to 2 in `scene/b0101.json`
and 3 on return. The manager and Scene addresses stayed the same across
all three loads.

Two dungeon locators matched the same Scene path, slot number, class,
stored name and position on both visits. Both Actor addresses changed.

| Direct slot | Selector on load 1 | Selector on load 3 |
| --- | ---: | ---: |
| 480 | 60002 | 60000 |
| 481 | 60005 | 60001 |

Independent reads around each inspection confirmed 16 positions on each
visit. The arena refused both dungeon locators. Back in the dungeon, 32
rounds per slot produced the following results.

| Query on load 3 | Results | Values |
| --- | --- | --- |
| First visit, sequence 1 | 64 `scene-changed` | Null |
| Current visit, sequence 3 | 64 `unique` | Same coordinates as on load 1 |
| Current visit with the wrong stored name | 64 `missing` | Null |
| Arena boss, sequence 2 | 64 `scene-changed` | Null |

During battle, an enemy and the later boss occupied direct slot 68 with
the same Actor and combat unit addresses. Their selectors were `60000`
and `61100`, and their maximum HP values were 573 and 4,268. Between
appearances, 4,298 samples of the enemy list omitted the Actor address.
Thirteen intervening controller checks found neither address among
the combatants. This leaves object destruction and allocation unresolved.

The independent observer accepted 88,215 samples and refused 21. No
accepted sample showed selector 1 or a deferred entry. At the equipment
screen, 64 observations confirmed the menu state before one Back input.
The dungeon flags `6805`, `6807`, `6808`, `6809` and `8801` were set
after the return. Flag `12065` remained clear.

All 33 field and 125 arena inputs had confirmed releases. The two
lifecycle traces passed, with 4,290 and 4,292 direct locators across
42 Scenes. Only the isolated autosave changed. The game closed normally
and the original profile, display and hooks were restored.

### Continuing from the cleared door

A second protected RC10 process loaded that autosave with three stock
Continue inputs. The player returned to the same coordinates in
`scene/d0200.json` with the menu open. All five flags persisted and
`12065` remained clear. The controller sent no field input.

The new process started at load sequence 1. Both exports matched the
previous process's final snapshot, including all 4,292 stored records
and their order. The independent selector lookup found `60000` and
`60001` at direct slots 468 and 469. They had occupied 480 and 481
on the previous return. The positions still matched. All 48 fresh
inspections agreed with independent reads across 12 samples before
and 12 after mod reload.

In each generation, the inspector refused the prior process identity,
an altered creation time and an altered module base before sending a
query. Both lifecycle traces passed. The copied saves were unchanged,
and normal exit restored the original profile, display and hooks.
Neither generation showed selector 1 or a queued release. The stock
`EV_01_18_04` release and Actor lifetime remain open.

### Kyoto lower passage

Two protected RC10 processes continued from the cleared door. Escape
closed the menu. Four short walks west led to a drop onto the crystal
ledge at X 12.8, Y −18. The first run stopped when another westward
walk left the position unchanged. In the second run, two walks east
reached the floor at Y −24. The player then walked west through the
passage. The last input ended after 20 frames as the event state changed.

The Scene stayed at `scene/d0200.json`, load sequence 1. The root Scene's
direct slot count changed while the stored locators at 468 and 469
continued to describe Actors named `chara` in both exports.

| Observation | Root slots | Selectors 60000 and 60001 | Exported locators |
| --- | ---: | --- | ---: |
| Before the walk | 481 | Slots 468 and 469 | 4,292 |
| At the passage | 479 | Neither observed | No export |
| After mod reload | 480 | Neither observed | 4,291 |

The final export matched the initial list with root slot 481 omitted.
That comparison describes the copied records. It cannot determine which
Actor left the list or whether the game destroyed an object.

Both processes confirmed every input release, restored the original
profile, display and hooks, and left the copied saves unchanged.
Flag `12065` stayed clear in the samples. Neither selector 1 nor a
deferred entry appeared. An active event alone cannot identify the
script or establish the character release.

### Check direct slot counts

The installed [slot inspector](../../reference/actor-export-query.md#check-the-owning-scenes-slot-count)
can compare the count at each selected Scene path with the count from
the export. The check runs on both sides of the property copy in the
same Lua request. If the count changes, a single selection returns
null values and a group loses all rows.

Thirteen protected processes exercised the local Windows install
on all eight pinned builds. Each profile checked eight fixed positions
before and eight after Lua reload. All 128 positions matched independent
reads. Each test also supplied a valid copy of the export with one
additional skipped slot in the root Scene. All 16 groups returned
`slot-count-changed` with no rows. In eight groups the altered root
followed records from other Scenes.

Every process exited normally and restored the original profile, display
and hooks. Daybreak and Horizon wrote to their isolated save copies.
The tests cover the sampled counts on the selected paths. A replacement
can leave the count unchanged.

A separate Kyoto check used this installed command with the protected
RC10 runtime during the lower passage. Slots 468 and 469 initially held
selectors `60000` and `60001`. After crossing, both addresses changed
and the selectors were `50100` and `50101`. The Scene path, observed
load sequence, class and stored name stayed the same.

| Export | Observed root count | Count check | Result |
| --- | ---: | --- | --- |
| Original, 481 slots | 481 | On | Two matches |
| Original, 481 slots | 480 | On | No rows before or after mod reload |
| Original, 481 slots | 480 | Off | Two current occupants |
| Fresh, 480 slots | 480 | On | Same two current occupants |

Independent reads matched all six returned positions. The fourth
dialogue entry matched message key 300 in `EV_01_09_00`. Flag `12065`
remained clear. The two lifecycle checks and restoration passed. The
target `EV_01_18_04` character release remains open.

#### RC13 package checks

We repeated the count checks with the [RC13 package](../RELEASES.md#published-v080-rc13)
on copied saves for all eight pinned builds. Each profile
checked eight positions before Lua reload and eight after it. In the 13
accepted sessions, all 128 positions matched independent reads.

Each phase also tested an export with one extra skipped slot in the root
Scene. All 16 groups returned `slot-count-changed` with no rows. In eight
groups, the first mismatch came after one or more matches in other Scenes.
The inspector discarded all 22 earlier matches across those groups.

The first Sky 2 run before reload took 32.27 seconds against a 30-second
observation limit. We excluded that run and verified process exit and
restoration before retrying. A fresh process passed in 22.42 seconds
with the same package and limit. All 14 sessions closed and restored the
original profiles, display settings and hooks. Daybreak and Horizon
changed only their isolated save copies.

These checks cover sampled counts. They leave Actor identity, lifetime
and the pending Kyoto character release open.

### Kyoto barrier tutorial

Four further protected RC10 processes continued from the same isolated
save at the cleared door. The first reached message 300 at a slightly
different position. The independent comparison after reload disagreed
with the export. We excluded that run.

In the second process we let the dialogue advance on its own.
Across 156 readings, the root slot count went from 479 at the crossing
to 480 during the event and back to 479 at the barrier tutorial.
The initial count before the walk was 481. The Scene path and load
sequence stayed the same. Only flag `12065` changed among the 36 checked.
The final 479 slots matched the ordered addresses at the crossing.
The intervening count change shows how a pair of equal samples can
miss a change in the list.

The third process missed one reading before the flag changed. We
withheld the tutorial input. In the fourth, all 150 readings succeeded.
After 82 stable tutorial samples and a second check of the panel, one
Return press dismissed it. The updated objective asked the player to
investigate a point of interest. All 16 subsequent samples remained
in `scene/d0200.json` with 479 slots.

In the last three processes, four independent copies matched each
export before and after Lua reload. All four processes closed normally
and restored the hooks, display and original profile. No copied save
changed. These observations concern `EV_01_09_00`. The later
`EV_01_18_04` release, selector 1 and a corresponding deferred entry
remain unverified.

### Watch an Actor's slot count

The [optional pose watch check](../../reference/scene-actor-spatial.md#check-the-owning-scene-during-a-watch)
discards a sample if it sees the wrong count in the owning Scene.
The public fixtures cover a change and return, including a drop to zero,
loss of the Scene, a malformed read and a Sky count change during lookup.
They also verify that an interruption resets the comparison even without
a handler. A same-size replacement can still pass the count check.

#### Installed development checks

We ran the installed ObjectProbe watch function on copied saves, before
and after Lua reload in each protected process. Each row gives the
direct slot counts for the paths sampled in both phases. A dash means
we tested only the root on that build.

| Build | Root | Nested Scene |
| --- | ---: | ---: |
| Sky 1 | 109 | — |
| Sky 2 | 229 | 449 |
| Nordics | 49 | — |
| Proud Nordics | 50 | — |
| Daybreak I | 891 | 101 |
| Daybreak II | 1214 | 323 |
| Horizon | 3549 | 8 |
| Kyoto | 59 | 33 |

The 16 phases covered 26 path samples, including ten nested samples.
The watches with matching counts agreed with independent copies of all
182 position and quaternion components. The 26 wrong-name controls
reported `missing`. All 52 stale-count controls withheld the sample and
reported one interruption each. The 26 watches without a count kept
their original behavior. All 130 subscriptions cancelled and stayed
quiet for at least seven more timer ticks.

Each process exited and restored the hooks, display and original
profile. Daybreak I, Daybreak II and Horizon changed their isolated
save copies. These runs used the local development install.

#### Count changes at the Kyoto barrier

We watched slots 468 and 469 from the last approach to the passage
through the automatic dialogue and barrier tutorial. Each slot had one
watch per expected count and one without the check. The Scene identifier
and observed load sequence stayed the same.

| Expected count | Approach, 481 | Crossing, 479 | Dialogue, 480 | Tutorial, 479 |
| --- | --- | --- | --- | --- |
| 481 | Initial | Interrupted | Quiet | Quiet |
| 480 | Interrupted | Quiet | Initial | Interrupted |
| 479 | Interrupted | Initial | Interrupted | Initial |

Each interruption reported `slot_count_changed`. The two watches without
a count each delivered one initial sample and one change. Independent
copies on both sides of each watch read agreed at the approach, dialogue
and tutorial. The selectors at the two slots changed from 60000 and
60001 to 50100 and 50101. Their poses matched across the last two
readings even though the count differed. All eight watches stayed quiet
for another 270 timer ticks after cancellation.

The separate route sampler discarded three unstable readings before
recording 153 successful samples. We sent no dialogue or panel input.
Four independent copies matched each export before and after Lua reload.
The hooks and original profile were restored and no save changed.

We excluded three earlier attempts. One had no completed acknowledgement
for a walk. Another stopped on a controller import error before movement.
The third acknowledged the walk but stopped at an unexpected position.
All three processes exited and restored the original files. We kept
the movement limits, reduced the polling frequency and started the
watches only on the final approach. Polling costs under other workloads
and the later character release remain open.

#### RC14 package checks

We repeated the settled-field checks with the [published RC14 package](../RELEASES.md#published-v080-rc14)
on all eight pinned builds. Each game ran in a fresh process on a
separate desktop. The root and nested slot counts matched the
development table in both generations.

We checked 13 Scene paths before and after Lua reload. Across the 26
samples, including ten in nested Scenes, the watches matched all 182
independently read position and quaternion components.
All 26 wrong-name checks reported `missing`. All 52
stale-count checks reported one interruption and delivered no sample.
The 26 watches without a count kept their original behavior. After
cancellation all 130 watches stayed quiet for at least seven more
timer ticks.

Each process exited normally. We verified both NativeClock generations,
hook restoration and the original display, saves and preferences.
Daybreak I, Daybreak II and Horizon updated only their isolated copies.
These checks used deliberately stale counts in settled fields.
The live count changes at the Kyoto barrier remain development evidence.
The later character release and Actor lifetime remain open.

### Resume after the barrier tutorial

On a protected Kyoto copy using RC10, we closed the barrier tutorial
and objective once each. The event words cleared for 20 samples and
stayed clear for 12 more after Lua reload. The game wrote a new autosave
in the isolated profile. We did not activate the relic.

A fresh process loaded that copy at the same position with flag `12065`
set. The export again covered 479 root slots and 4,290 records across
42 Scenes. All 48 position comparisons for slots 468 and 469 matched
independent reads. Neither run saw selector 1 or a deferred entry.
Both restored the original profile and exited normally.

### Watch a Kyoto character by selector

The [Kyoto pose operation](../../reference/scene-actor-spatial.md#watch-a-kyoto-character-by-selector)
copies a character's stored selector with its transform. The owner
thread checks the selected slot and repeats the reads before returning
either value. The operation uses the exact character class and requires
the pinned build, dispatch owner and function bodies. It does not
follow the Unit or retain a reference.

Generated tests cover zero and the maximum unsigned selector, changes
during copying, and a selector change with an identical pose. They also
cover name and class mismatches, missing Scenes, invalid replies, load
changes and recovery without an interruption handler.

#### Installed selector checks

On the local development install, ObjectProbe read the 13 character
slots in a 59-slot Kyoto Scene before and after Lua reload. All 26
selectors, including zero, and 182 transform components matched
independent reads. The separate Actor key API agreed. The read returned
nil for wrong selectors, names, a different class and a slot past the end.

We ran six watches on each of the first and last characters in both
generations. Open and matching watches delivered the expected poses.
Wrong names gave `missing`. Stale selectors and counts interrupted
without delivering a pose. All 24 subscriptions cancelled. The seven
other games omitted the binding and refused both operations in both
generations.

The existing 130 slot watches also passed on all eight builds. They
matched all 182 transform components on 26 path samples, rejected all
52 stale counts and stayed quiet for at least six ticks after cancellation.
All eight processes exited normally. The original profiles, display
and hooks were restored. Daybreak I, Daybreak II and Horizon updated
their isolated copies.

#### Two selector changes at the barrier

In a separate development run, we watched slots 468 and 469 across the
same passage without requiring a slot count. The Scene identifier and
load sequence stayed fixed. Independent reads on both sides of each
observation agreed on both selectors and both poses.

| Watch | Approach, 481 slots | Dialogue, 480 slots | Tutorial, 479 slots |
| --- | --- | --- | --- |
| Require 60000 or 60001 in its original slot | Initial | Interrupted | Quiet |
| Require 50100 or 50101 in its new slot | Interrupted | Initial | Quiet |
| Follow either slot without a selector check | Initial | New initial | Quiet |

Each interruption reported `actor_selector_changed`. Both open watches
started the second comparison with no previous pose. All six watches
stayed quiet for 197 more timer ticks after cancellation.

The separate route sampler discarded three unstable reads before
recording 161 samples. We sent no dialogue or tutorial input. Four
independent copies matched each export before and after Lua reload.
The process exited normally, restored its hooks and original profile,
and left the copied save unchanged.

These observations cover the early barrier event. Selectors can repeat.
The later `EV_01_18_04` release, deferred list entry, and general Actor
lifetime remain unverified.

#### RC15 package checks

We tested the [RC15 download](../RELEASES.md#published-v080-rc15)
on all eight pinned builds with copied saves. On Kyoto, ObjectProbe
read 13 character slots before and after Lua reload. Independent reads
matched all 26 selectors and 182 transform components. The separate
key lookup agreed. We checked a selector of zero and both ends of the
character list.

All 24 Kyoto selector watches passed. A stale selector interrupted the
watch with `actor_selector_changed`. A stale slot count took
precedence, and a wrong name gave `missing`. Cancellation stopped
delivery. The other seven games refused both operations in all 14
checks across the two generations.

The portable watches covered 13 Scene paths in each generation. All 182
components matched across 26 samples. The 52 stale-count checks withheld
poses. All 130 watches stayed quiet for at least 6 more timer
ticks after cancellation. The eight processes exited normally and
restored the original hooks, profiles and display settings. Daybreak I,
Daybreak II and Horizon updated only their isolated copies.

The first Ys X run reached 30.579 seconds before teardown, past the
30-second limit. It exited normally. We verified that its job was empty
and that hooks, saves, preferences and display settings were restored.
We excluded that attempt. The fresh run took 17.681 seconds under
the same limit. All counts above use the eight accepted runs.

These were settled fields. The two selector changes during the barrier
event used the development build. The later character release and the
deferred list remain open.

#### Kyoto west mirror

With RC10 and a copy of the post-tutorial save, we examined the west
mirror in `d0200`. The game enabled node `18` before we acknowledged
the Transfer notice. We closed the skill tree and made no further
input during automatic dialogue.

The first 37 paired reads found selector `43000` in the Manager and the
same address in Scene slot 480. The next 164 found neither the Manager
entry nor the slot. The first 479 addresses stayed in the same order
throughout the accepted reads. One changing sample was refused.

The last read with the extra slot and the first without it were 173 ms
apart. Each accepted read found an empty deferred list and no selector
`1`. The gap leaves the order of removal and any brief queue entry
unknown. Flag `14573` was set on the first read without the slot.
Flag `18090` followed, and the copied save stayed unchanged.

Before and after Lua reload, four independent copies matched each
export of 4,290 actors across 42 Scenes. The two tracked positions in
slots 468 and 469 matched all 48 checks. An earlier attempt refused
an export that changed between traversals. That attempt contributes no
post-reload snapshot. This observation leaves `EV_01_18_04` and general
Actor lifetime unverified.

#### West mirror timing

A later RC10 run narrowed the gap around the removal of the extra
entry. We matched selector `43000` to its Actor address in the Manager's
14th position and direct Scene slot 480. We then compared copied
addresses in the two lists. We did not follow a removed address.

Of 20,633 paired reads, the first 18,325 included that address in
both places and the remaining 2,308 included it in neither. The other
479 Scene addresses kept their order. The last pair with the address
and the first pair without it spanned 236 microseconds in total.
No read caught a deferred entry. These sequential copies cannot
establish the order of removal or rule out a shorter queue entry.

### Find a Kyoto character after its slot moves

The [selector lookup](../../reference/scene-actor-spatial.md#find-a-kyoto-character-after-its-slot-moves)
searches all direct character Actors in one Scene on the verified
owner thread. It checks the pinned build, function bodies, exact
class and table. The traversal repeats all character selector reads,
including those for nonmatches. A second match suppresses the first
pose even at the native binding. No Unit or status pointer is needed.

Generated cases cover a moved slot, a duplicate in the same Scene,
a matching child Scene, a different Actor class, a nonmatch that
changes during the read, unsigned endpoints and malformed replies.
The installed development SDK and ObjectProbe passed on Windows.
Across two Lua generations, 26 single matches in the 59-slot Kyoto
field agreed with independent reads of the slots, selectors and all
182 transform components. A missing selector and an unrelated path
yielded no pose. All seven other profiles refused the operation in
both generations.

#### Development barrier crossing

On a separate copy of the dungeon save, we compared four lookups
against independent character lists immediately before and after each
set of calls. The Scene path and load sequence stayed fixed.

| Sample | Direct slots | Character Actors | Selectors 60000 and 60001 | Selectors 50100 and 50101 |
| --- | ---: | ---: | --- | --- |
| Approach | 481 | 15 | 468 and 469 | 470 and 471 |
| Dialogue | 480 | 14 | Missing | 468 and 469 |
| Tutorial | 479 | 13 | Missing | 468 and 469 |

All eight returned poses matched the seven stored components in the
independent reads. All four missing results withheld the pose.
Reusing the old direct slots would have selected other characters.
The six accompanying watches stayed quiet for 249 timer ticks after
cancellation. We sent no dialogue or tutorial input.

The route sampler discarded two unstable reads and recorded 162
samples. All three lookup comparisons passed on the first attempt.
The process exited normally, restored its hooks and original profile,
and left the copied save unchanged. A selector can repeat. These
checks support fresh discovery within a Scene. They leave retained
identity, release order and the later `EV_01_18_04` event open.

#### RC16 package checks

The [published package](../RELEASES.md#published-v080-rc16) ran on
all eight pinned builds. Each test used a fresh process and copied
profile on its own non-input Windows desktop. Each compared the
settled field before and after Lua reload.

On Kyoto, 26 unique lookups agreed with independent reads of the
direct slots, selectors and all 182 transform components. Each
generation also checked a missing selector and a different path.
Neither returned a pose. The lookup rejected 16 malformed requests
across the two generations. The 24 selector watches passed. The other
seven profiles refused the lookup in all 14 checks. Ambiguous matches
have generated test coverage.

Across the eight builds, 13 Scene paths produced 26 samples, including
10 in child Scenes. The existing 130 pose watches matched all 182
stored components and withheld samples in all 52 stale-count controls.
After cancellation, each test observed at least 6 more updates
without another delivery. Only Daybreak I, Daybreak II
and Horizon wrote to their copied profiles.
The runner verified normal exit and restoration of all eight original
profiles.

The [barrier crossing](#development-barrier-crossing) used the
development build.

### Observe a Kyoto selector as slots move

The [new watch](../../reference/scene-actor-spatial.md#watch-a-kyoto-selector-across-slot-changes)
repeats the checked lookup at each interval. It holds a copied path
and selector. Missing and ambiguous results carry a count without a
pose. A changed slot or slot count starts a new comparison even when
the transform stays the same. The existing fixed-slot watch continues
to monitor its original slot.

Generated cases cover movement, a change of first name, ambiguity,
an unavailable Scene, a load or Scene change during the read, recovery
without an interruption handler, edits to callback tables, callback
failure and cancellation. The installed development SDK and ObjectProbe
passed on Windows.

In the pinned Kyoto field we watched 13 selectors before and after
Lua reload. Independent reads matched the slots and selectors in all
26 results and all 182 transform components. In each generation an
unused selector returned `missing` and an unrelated Scene path
interrupted the watch. The other seven builds refused the new watch
before and after reload. All eight passed the 130 existing pose
watches, including the stale-count checks.

#### Development watch at the barrier

We started four selector watches and six fixed-slot controls on a
separate copy of the dungeon save. The Scene path and load sequence
stayed constant. Each selector watch delivered four initial samples.

| Observation | Direct slots | Selectors 60000 and 60001 | Selectors 50100 and 50101 |
| --- | ---: | --- | --- |
| Approach | 481 | 468 and 469 | 470 and 471 |
| Crossing | 479 | Missing | 468 and 469 |
| Dialogue | 480 | Missing | 468 and 469 |
| Tutorial | 479 | Missing | 468 and 469 |

At the approach, dialogue and tutorial we compared the four latest
watch results and four fresh lookups with character lists read before
and after the calls. All 12 comparisons agreed, including every
available transform. The crossing row comes from the callbacks.
The separate passive trace recorded 163 samples and two gaps.
It cannot establish release order. No dialogue or tutorial input was
sent. All ten watches stayed quiet after cancellation. The game
exited normally, restored the hooks and original profile, and left
the copied save unchanged.

A selector can repeat between samples. Retained Actor identity and
lifetime remain open. The field investigation continues with
`EV_01_18_04` to compare character release with the Scene slot and
the deferred list.

#### RC17 package checks

The [published package](../RELEASES.md#published-v080-rc17) ran on the
eight pinned builds, each on a separate non-input desktop. In Kyoto we
observed 13 selectors before and after Lua reload. The 26 unique results
matched independent readings of the direct slot, selector and all 182
transform components. Each generation also reported one missing selector
and interrupted one watch for an unavailable path. Neither supplied a
pose. These 30 watches and 24 fixed-slot controls account for all 54
Kyoto watches. The other seven builds refused the new operation in all
14 checks.

The existing lookup also matched all 26 unique results. It refused
16 malformed requests. The 130 existing pose watches covered 13 Scene paths
in each generation across the eight games. The 26 samples matched all
182 components. Both sets of stale-count controls withheld their poses
in all 52 checks. After cancellation, the watches stayed quiet for at
least 6 more updates. All processes exited normally.

Daybreak I, Daybreak II and Horizon wrote to their isolated save
copies. The runner verified that every original profile was restored.

The barrier crossing above used a separate development build. The
package tests establish field observations across reload. They cannot
rule out a replacement between samples.

### Bound slot poses across updates

The [bound reader](../../reference/scene-actor-spatial.md#bind-a-slot-pose-for-later-reads)
lets a mod sample one direct slot on demand and stop after the first
failed check. It copies the path and first stored name, checks the exact
class and full direct slot count, and compares the Scene identifier around
each copy. The six builds with loader observations also compare the
completion sequence. On Sky, the reader checks the guarded reference
before reading properties. On Kyoto it compares the selector for the
character class, including zero.

The installed development build passed in eight separate copied-save
fields. In each Lua generation we bound 13 slots across the eight games,
including five nested paths, and another 13 Kyoto characters. Each reader
returned an initial pose and two later copies. Across both generations
all 156 poses matched the independent reads for all seven stored float
components. All 52 wrong counts and 26 wrong names were refused.

The first attempts on each Sky build ended during audio sampling before
FDKss loaded. We verified both exits and repeated the full checks in
fresh processes. All accepted processes exited normally. The Daybreak
games and Horizon wrote to their isolated save copies. The runner
verified restoration of every original profile.

#### Held readers at the Kyoto barrier

We sampled a separate copy of the dungeon at three points. The path and
load sequence stayed the same. Each new reader returned an initial copy
and a second copy after we edited the first table. All 16 copies matched
the independently sampled selectors, slots and transforms.

| Sample | Direct slots | Newly bound slots | Earlier readers returning `slot_count_changed` |
| --- | ---: | --- | ---: |
| Approach | 481 | 468 through 471 | 0 |
| Dialogue | 480 | 468 and 469 | 4 |
| Tutorial | 479 | 468 and 469 | 6 |

The four selector watches also saw 479 slots between the approach and
dialogue. Selectors 50100 and 50101 moved from slots 470 and 471 into
468 and 469. Selectors 60000 and 60001 disappeared. All six expired
readers still refused after we cancelled the ten watches. The separate
passive trace had three sampling gaps. We sent no dialogue or panel
inputs, and the copied save was unchanged.

Generated tests cover a changed Sky token at the same address, a Kyoto
selector change with an unchanged slot count, changes during a read,
failed loader completions and restored counts after refusal. The live
tests cannot rule out reuse between calls or establish release order.


#### RC18 package checks

We ran the downloaded [RC18 package](../RELEASES.md#published-v080-rc18)
in a fresh isolated process for each of the eight pinned builds.
Before and after Lua reload, we checked 13 Scene paths across the games,
including five nested paths, plus 13 Kyoto character slots. The 52
readers returned 156 poses. All 1,092 transform components matched the
independent readings. Editing a copy left the next read intact. All 52
incorrect counts, 26 wrong names and 26 calls with arguments were refused.

The ordinary slot checks matched 182 components across 26 samples.
The 130 pose watches included 52 that withheld poses for stale counts.
Kyoto also passed 54 selector and control watches. We verified 26 unique
lookups, missing selectors, unavailable paths and 16 malformed requests.
The other seven builds refused Kyoto-only lookups in all 14 checks.
After cancellation, the watches stayed quiet for at least 6 more
updates. Both NativeClock generations passed on each build.

The first Daybreak II run timed out on a read-only status query before
reload. We verified shutdown, hook restoration and the original profile,
excluded this attempt and reran the full test in a fresh process.
The two Daybreak games and Horizon wrote to their isolated save copies.
All eight accepted processes exited normally. The runner verified that
every original profile was restored.

The separate [barrier crossing](#held-readers-at-the-kyoto-barrier)
tested permanent refusal after a slot count change. Neither test rules
out reuse between samples.

### Bound player locations

Use a [bound player reader](../../reference/scene-actor-spatial.md#track-one-player-selection)
when a movement measurement must stop on a detected change in selection.
Both Nordics games, both Daybreak games and Horizon copy the controller's
selection, Scene path, direct slot count and pose in one traversal. A new
load completion ends the measurement even when the label stays the same.
Sky checks the map ID, the guarded Actor and the current player selection.
The copied coordinates carry no authority to move an Actor.

#### Development field checks

We ran the installed development build in eight isolated processes. On
the five controller builds and both Sky builds we sampled three times
before Lua reload and three times after it. We took independent readings
on both sides of each sample. The bound reader, one-time snapshot and
FieldBookmarks comparison returned 126 position copies. All 378 coordinate
components matched the independent readings bit for bit. Editing a result
left the next comparison intact.

Each of the seven runs created a new bookmark, refused to overwrite it and
read the original bytes after reload. All 14 region watches reported an
initial `inside` sample and stayed quiet for at least eight more timer ticks
after cancellation. Kyoto refused player location reads and watches in
both generations. Across the eight builds the existing 52 bound slot
readers returned 156 matching poses.

We excluded four attempts. Proud Nordics and Daybreak II each exceeded
the 30-second observation limit once. The first Daybreak I comparison
used a verifier without that profile. Both Daybreak comparisons now
check their own controller, original getter slots, code bodies and Scene
membership. A second Daybreak II attempt timed out before the field
settled. The runner observed both mod stops but could not verify hook
restoration before process exit. After confirming exit, we recovered
both original directories and checked their identities and file hashes.
Fresh runs passed with the same limits. All eight accepted runs verified
normal exit, hook restoration and original profile contents.

#### Sky 1 return to title

We bound two readers in a copied field. One continued to match independent
readings in camp, in the system menu and at the confirmation prompt.
The other stayed idle. Returning to title removed the selected Actor
from the Scene. One destruction arrived with no overflow. The first
reader returned `scene_unavailable` and kept that result after Continue.

The Scene address stayed the same at title. Continue loaded the same map
with a different Actor address. On its first call since binding, the idle
reader returned `reference_changed`. A fresh reader matched the replacement
Actor. We verified all 11 input releases, original bodies and settings,
normal exit and restoration of the original save directory.

This tests a destroyed Actor with a different replacement address. A switch
and return between samples can escape detection. A matching locator and
slot count on a controller build still leave continuous identity open.


#### RC19 package checks

We ran the downloaded [RC19 package](../RELEASES.md#published-v080-rc19)
on all eight pinned builds with isolated desktops and copied saves.
On both Sky games, both Nordics games, both Daybreak games and Horizon,
we compared three samples before Lua reload and three after it.
Independent observations bracketed each sample. The bound reader,
one-time snapshot and FieldBookmarks comparison returned 126 copies
across 42 samples. All 378 coordinate components matched bit for bit.
Each of the seven bookmarks survived reload. All 14 region watches
stayed quiet for at least 7 more timer ticks after cancellation.
Kyoto refused player location reads in both generations.

We excluded the first Daybreak I attempt because the independent
observations around the first read differed. We verified hook restoration,
exit and the original files. A fresh process passed the full test under
the same limits. Both Daybreak games and Horizon wrote to their isolated
copies. All eight accepted processes exited normally after hook restoration.
The runner verified the original profiles on every build.

In a separate Sky 1 run, an active reader returned `scene_unavailable`
at title. A second reader stayed idle until Continue loaded the same
map, then returned `reference_changed`. A new reader matched the
replacement. The Scene address stayed the same and the Actor address
changed. We observed one destruction without overflow. All 42 components
from 14 copies matched. We verified all 11 input releases, restored
code and settings, normal exit and the original save directory.

The existing checks covered 13 Scene paths and 13 Kyoto character slots
in each Lua generation. The 52 bound readers returned 156 poses with
1,092 matching components. They refused 52 incorrect counts, 26 wrong
names and 26 calls with arguments. The 26 ordinary samples matched all
182 components. All 130 pose watches passed, including 52 that withheld
a pose on a stale count. We observed at least 3 more updates after
cancellation without another delivery. Kyoto passed 54 selector and
control watches, 26 unique lookups, missing and unavailable controls
and 16 malformed requests. The other builds refused Kyoto lookups
in all 14 checks.

The Sky 1 test leaves same-address reuse open.

### Bound party inventory

On Sky 1 and Sky 2, [bind a party stock comparison](../../reference/engine-api.md#compare-party-stock-for-one-player-selection)
to the current field player. The reader keeps the starting counts and
available acquisition marks private. Each call checks the map and the
guarded player's reference and selection around a new copy. A failed
check ends the comparison. A mod must explicitly start another one.

#### Development inventory checks

We ran the installed development runtime on copied saves for all eight
builds. The two Sky fields contained 202 and 906 distinct held IDs.
In each field we compared 64 selected counts and 54 available marks
three times before Lua reload and three times after it. Independent
reads on both sides of each observation agreed. The reader and the
InventoryExport example agreed on the initial rows. All four exports
contained empty change lists and refused to replace an existing file.
The six other builds refused the reader in both Lua generations.

During the location regression checks we excluded three Daybreak I
attempts because the independently sampled poses differed. In the third
attempt only the vertical coordinate changed, by two single-precision
steps. We allowed the field to settle and moved the identity checks
outside the pair of readings to shorten the sampling interval. In a
fresh process all six comparisons passed. Two identical independent
readings preceded each call and the following reading matched exactly.
Across the seven location profiles, all 126 position copies matched the
42 independent observations. Kyoto refused the location reader.
The runner verified hook restoration, process exit and the original
profiles for all eight builds and the three excluded attempts.

#### Sky 1 inventory across a return to title

In a separate copied field, two inventory readers started with the
same 16 IDs. One continued through the camp menu, system menu and
confirmation. At title it returned `scene_unavailable` twice. The
second reader stayed idle until Continue loaded the same map again.
It returned `reference_changed` and kept refusing. A new reader
matched the replacement player's field. Nine successful copies matched
144 independently checked rows. All seven refusals preserved the first
failure of the corresponding reader.

We observed one Actor destruction without overflow. The Scene address
stayed the same and the Actor address changed. All 11 inputs were
released. An earlier run stopped before the first comparison because
the test script referenced an out-of-scope variable. Both inputs on
that run were released. We verified restored code, settings, original
save directories and normal exit on both runs.

These live checks cover stable party stock. Synthetic tests cover
positive and negative count changes, a changed mark at an unchanged
count, edited copies, malformed records, absent data and replacement
at the same address. The reader retains no inventory manager pointer.
It cannot establish continuous manager identity or attribute a change
to the selected character. A switch away and back can escape observation.

#### RC20 package checks

We tested the extracted [RC20 package](../RELEASES.md#published-v080-rc20)
on all eight pinned builds. Each test ran in a fresh process on a separate
desktop with a copy of the field save.

| Check | Sky 1 | Sky 2 |
| --- | ---: | ---: |
| Lua generations | 2 | 2 |
| Independent comparisons | 6 | 6 |
| Matching counts | 384 | 384 |
| Matching acquisition marks | 324 | 324 |
| New exports | 2 | 2 |
| Refused overwrites | 2 | 2 |

We selected 64 IDs per build. Each sample had 54 marks. The reader
reported no mark for ID 0 or IDs 310 through 318. All four exports
preserved the selection and wrote an empty change list. The other six
builds refused the inventory call before and after Lua reload.
Synthetic checks cover positive and negative count changes and a
changed mark at an unchanged count.

In a separate Sky 1 run, the active reader returned `scene_unavailable`
at title. The idle reader returned `reference_changed` when Continue
loaded the same map. A new reader matched the new player. Across six
observations, nine copies of 16 rows matched the independent reads
on all 144 rows. Seven refused reads preserved the first failure of
each reader. All 11 inputs were released. We observed one Actor destruction
without overflow. The replacement had a different address.

On the seven builds with a player location reader, 126 copies matched
all 378 components from 42 independent observations. Seven bookmarks
survived Lua reload. All 14 region watches remained quiet for at least
7 ticks after cancellation. Kyoto refused both player requests.
Across all eight builds, 52 bound Scene readers returned 156 poses
with 1,092 matching components. The 26 ordinary samples matched all
182 components. The 130 pose watches and 54 Kyoto selector and control
watches passed. Each pose watch stayed quiet for at least three
updates after cancellation.

Every accepted run verified restoration of the original profile and
hooks, normal exit and no remaining owned process. These comparisons
sample party stock. They cannot establish continuous inventory or
Actor identity or detect every switch between reads.

## Kyoto after the Return prompt

December 29, 2026. A private RC10 run on the separate desktop loaded a
copied training-dungeon save. Four exports agreed on 42 Scene nodes and
4,290 direct references. The fixed player reader stopped at a change.
An earlier attempt lacked evidence of submission at the Return prompt.
It closed without a retry. The fresh run confirmed once and released
all 44 field inputs. No further input advanced dialogue.

Independent observations found `C0020` at load sequence 2, then `E0020`
at sequence 3 with flag 12066 set and again at sequence 4 with 12067 set.
The longer passive interval gave 290 paired observations and one transition
gap. After Lua reload, 12 more checks agreed on the field, sequence and
34 flags. Flags 12068 and 12081 remained clear. A path alone cannot
distinguish these two loads.

The test controller rejected the 4,400,317-byte combined record after
normal exit because its limit was 4 MiB. A separate check of the same
sealed record raised only the size limit and rejected 36 altered cases.
It confirmed hook and profile restoration, unchanged saves and no
remaining owned process.

In an earlier part of this run, the managed entry and direct Scene slot
for selector 43000 both disappeared across a 41.3 ms sampling gap. None
of 12,022 paired observations found that address in the deferred list.
The gap leaves the order unresolved. This is a separate selector from
the target release. Continue from the second `E0020` load and use the
[event index](M12-offline-assets.md#event-index) to distinguish candidates.

## Kyoto after the second E0020 load

December 29, 2026. A fresh private RC10 run on the separate desktop
confirmed Return once and released all 44 field inputs. The controller
retained 14,494 foreground samples in a 3,213,898-byte record within
the same 4 MiB limit. The private verifier rejected 197 altered cases.
The public report reader still excludes this private route.

No further input advanced the dialogue. The independent readers agreed
on 362 observations and excluded nine slow pairs. From the first paired
`C0020` observation at sequence 2, the two `E0020` loads took about
36 and 605 seconds to appear, with flags 12066 and 12067 respectively.
At about 970 seconds the field changed to `C0301` at sequence 5 with
12068 set. Five observations agreed there. After Lua reload, 12 more
agreed on the field, sequence and all 34 sampled flags. Flags 12069 and
12081 remained clear. Exit, hook restoration, profile and saves verified.

Earlier in the same run, selector 43000 lost both its managed entry
and its direct slot across a 35.2 ms gap. None of 15,874 paired reads
caught its address in the deferred list. A short-lived entry could have
fallen inside the gap. The removal order remains unknown.

The [copied program search](M12-offline-assets.md#local-call-candidates)
distinguishes these candidates in the pinned programs. The argument is
a signed value decoded from the copied word. It cannot identify a live
character by itself.

| Event naming the program | Enclosing function | Local target | Call offset | Argument |
|---|---|---|---:|---:|
| 1270 | `EV_01_11_00_END` | `EVENT_END_PHASECHANGE` | 50029 | -1 |
| 1276 | `EV_01_15_00_END` | `chr_release` | 36819 | 201 |
| 1280 | `EV_01_18_01` | `chr_release` | 95390 | 1 |
| 1283 | `EV_01_18_04` | `chr_release` | 124405 | 1 |
| 1405 | `EV_01_SUB_42` | `chr_release` | 5403 | 1 |

Events 1283 and 1405 even share `d0200`. Check the actual event and
caller before comparing a release with deferred membership and the
direct Scene slot. The two `_END` functions are other callers in those
programs. Neither is the declaration named by the corresponding row.

## Kyoto between the training floor and the classroom

December 29, 2026. Two fresh runs on the separate desktop each
confirmed Return once, released all 44 field inputs and then waited.
Both reached `C0301` at load 5, `E0022` at load 6 with flag 12069 set
and the planner in `C0015` at load 7. The second run recorded 91
consecutive matching pairs in the classroom over 227 seconds. Twelve
more checks after Lua reload agreed on the field, sequence and all
36 flags. Neither 12070 nor 12081 was set.

The next run refused a planner request before sending a classroom key.
An offline replay showed that the controller had cleared the text behind
its previous action label. The replacement remembers the action by
value and consumes that marker once. Another run stopped when a floor
review expired. A missing import also prevented the controller from
writing the final observations. Both processes exited with restoration
verified. Neither run passed the full lifecycle.

A fresh run recorded 496 matching pairs after the floor confirmation
and excluded one transition. Flag 14524 was set in the first observation
of `C0015`. Flag 14525 appeared four samples later. One reviewed Return
at the planner opened the action card tutorial. No card was selected.
Nine pairs over 8.8 seconds and 12 checks after Lua reload agreed on
the field, sequence and all 36 flags. All 45 field inputs were released.
The game exited normally with hooks, save data and display preferences
restored.

The same run preserved one interrupted comparison alongside 19,749
accepted pairs during the earlier mirror dialogue. Both reads of the
deferred list in that comparison were empty. The direct Scene list
shrank from 480 to 479 entries within 81.4 microseconds. The managed
list shrank from 14 to 13 within 91.1 microseconds. Both lost the
address observed for selector 43000. The windows overlap, so the
interrupted comparison stays excluded. These reads cannot establish
removal order, continuous absence from the queue or character lifetime.

## Kyoto planner and release callers

December 29, 2026. A later run refused the planner action before
submission because its screen check was too old. Another stopped
after five field inputs when a movement review expired. A third
reached `E0020` before the desktop monitor reported Windows error 5.
The isolated job stopped. The original saves, settings and display
were restored. That interruption cannot establish normal shutdown
or hook restoration.

The next run on the separate desktop recorded 466 matching pairs
and excluded two gaps after leaving the training floor. Loads 3 and
4 both named `E0020`. The route reached `C0301`, then `E0022` and
the planner at `C0015`. Flag 14524 was set on arrival. Flag 14525
appeared three samples later. The 75-second review expired before
any planner input. All 44 field inputs were released. Twelve checks
after Lua reload agreed on the field, sequence and 36 flags. The game
exited normally and the original saves were restored.

During the earlier mirror dialogue on that run, 8,515 pairs agreed.
One additional pair disagreed on the Scene slots and stays excluded.
The timing permits either removal order and even a short unobserved
queue entry. Neither the observations nor the timing examples establish
the order or a character's lifetime.

The three candidate releases with integer argument 1 use identical
22-byte wrapper bodies in different programs. Their stored return
offsets are 95393, 124408 and 5406 for events 1280, 1283 and 1405.
The [typed view](M12-offline-assets.md#typed-call-arguments) shows
`wait` with a float argument of 0.5 at byte 124279 and 1.5 at byte
124429 in `EV_01_18_04`. These file positions help distinguish the
caller. They give no runtime stack layout or proof of execution.

Two more copied runs reached the training floor. In the first, the
planner and two explanations accepted one input each. The next
explanation showed how to redraw. A second image check disagreed, so
the controller stopped before sending input. Both journals recorded
seven loads. The state trace survived Lua reload. The next console
read reported a timeout. The second run stopped during passive observation
after load 2, `C0020`, with the same message. Neither run passed
the lifecycle check. Both released every input, restored the original
hooks and profile, and exited normally. Flag 12081 remained clear.

At the mirror, 11,981 and 11,614 comparisons agreed respectively. Each
run excluded one observation in which the managed list and direct slots
changed. The possible removal times overlapped by 23.9 and 24.4
microseconds. Both orders still fit the measurements. Even though both
queue samples were empty, the gaps between samples leave room for a
short-lived entry.

## Kyoto console observations

December 29, 2026. On a fresh copied run, the first menu review expired
before any field input. The next run recorded all three
[console transfers](../../reference/tools.md#console-transfer-timeouts)
on 1,336 passive queries and 12 queries after reload. The client waited
for 1,345 replies. The longest observed wait was 199.5666 ms against a
one-second limit. The request and acknowledgment writes completed without
waiting. No query needed a retry. These timings cannot explain the two
earlier failures.

At the mirror, 8,223 pairs placed the copied address in managed entry 14
and Scene slot 480. The next 1,788 pairs found it in neither list. The
40.1275 ms gap between those groups could hide a deferred entry or
either removal order. The address alone cannot establish identity.

After leaving the training floor, 443 of 446 observation pairs agreed.
Two transitions and one disagreement stayed excluded. The two load
journals agreed on all seven loads, including consecutive visits to
`E0020`. At `C0015`, the planner and two explanations each accepted one
input. Two pixels in the Close control failed the image check on the
illustrated redraw explanation. The controller stopped there. All 47
field inputs were released. No card, redraw, class or save was selected.

The route check verified the transition from `D0200` to `C0015`, reload,
hook restoration, normal exit and the original profile. The standard
single-field report correctly refused the changed field. Keep these
results separate.

## Kyoto route reassessment

December 30, 2026. Trials 85 through 107 all carried the same character
release objective. Nine passed a narrower test. Trials 85 through 88
omitted the release-order result. The remaining 19 reviewers explicitly
reported it unconfirmed by design. These were route and observation checks.
They could establish a new field, a load sequence or a transport result
without identifying a character release.

Trials 104 and 107 stopped at the illustrated redraw explanation. Trial
105 stopped during a console read and trial 106 expired during review.
On 107 the mirror observer tracked selector 43000. The later field checks
considered events 1271, 1374 and 1375. Flag 12081 was clear after reload.
Neither the flag nor the shared field identifies the caller of
`chr_release(1)`. The two Close patterns passed offline checks.

The [decision](../DECISIONS.md#defer-the-kyoto-classroom-route) defers
`P03.kyoto.stock-character-release.order`, including trial 108.
Any future navigation test still needs a fresh protected copy and separate
review of each explanation. Stop before card selection, redraw, class or
save. No live retirement or retained-reference claim follows from this work.

## RC26 package checks

The [RC26 Windows package](../RELEASES.md#published-v080-rc26)
ran on the eight [pinned builds](../../reference/installation.md#pinned-game-builds).
Each test used a fresh process, a separate Windows desktop and copied
saves. Across both Lua generations, 56 timed read-only queries completed
the request write, reply read and acknowledgment write. All eight
processes exited normally. The tests verified restored hooks, display
settings and original storage.

Independent reads agreed with 36 stored Scene samples on six builds.
Both Sky builds refused the stored Scene observer in both generations.
In Kyoto the observer reported `scene_changed` and resumed with
`scene/d0052.json` before reload. The notification does not identify
the cause of an earlier console interruption or establish character
release order.

The installed client passed six local pipe cases. In both CLI and
stdio mode a test peer returned a value, refused a request or withheld
the reply. The silent peer received one request. The client reported
a reply timeout without resending it. Separate tests exercised
cancellation and reuse of a Windows pipe. Failed waits and races with
completion were simulated.

The 221 installed checks included 11 console and 19 integration runner
tests. The installed Lua scenario and native example also passed.
