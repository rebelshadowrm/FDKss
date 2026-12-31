# Supports

Updated December 31, 2026. Support is per capability and exact build. Build hashes are recorded in
[installation](installation.md).

The [saved slot window](tools.md#inspect-a-saved-actor-slot) passed
[two protected runs per build](../parity/milestones/M03-typed-inspection-and-watches.md#rc34-package-checks)
on all eight pinned Windows executables. Select a saved record by
its original number to read the current occupant. A match can
describe a replacement. Always export again after leaving a Scene.
The Sky maps have no observed load sequence.

The shared runtime checks the exact mod folder name and supports
[single-mod reload](lua-api.md#reload-one-running-mod) for Lua and hybrid
mods. A failed attempt leaves the old instance running. See the
[reload checks](../parity/milestones/M01-installed-author-platform.md#selective-replacement)
for the distinction between host checks and installed game coverage.

The [Lua version field](lua-api.md#runtime-version) uses the SDK version
compiled into the runtime. Both ABI version numbers remain at 1.

The [external mod panel](tools.md#inspect-a-mod-panel) uses the same
Lua helper on both Sky builds, both Nordics builds, both Daybreak builds,
Kyoto and Horizon. RC33 targets the pinned Windows executables. The
[panel checks](../parity/CROSSWALK.md#inspector-mod-panels) separate
standalone tests from protected interactive acceptance. SceneDisplay
uses only the [copied scene identifier](current-scene.md). A stored name
can outlast a scene and does not establish gameplay readiness.

In the [standalone host](installation.md#run-the-standalone-host),
`unload MyMod` stops one running instance without deleting `enabled.txt`.
Both interactive and batch mode enforce provider requirements.
CurrentSceneObserver and SceneLoadJournal report unavailable scene
bindings when running outside a game.

The RC30 loader resolves [declared requirements](lua-api.md#require-another-mod)
on startup and replacement. The [provider order checks](../parity/milestones/M01-installed-author-platform.md#provider-startup-order)
distinguish the older alphabetical behavior from the new candidate.
Check the release record for tested game coverage.

All eight profiles use the same [Windows console client](tools.md#console-transfer-timeouts).
It distinguishes a transfer timeout from a failed Windows wait. The
diagnostics describe the local pipe. Verify game state separately before
repeating a command that changes it.

Kyoto, both Nordics builds, both Daybreak games and Horizon share the
[copied Scene reader](scene-inventory.md). Inventory, ungrouped trees and
direct pages can inspect up to 8,192 direct references across a tree.
Kyoto's training dungeon exercised 4,290 and 4,296 references in 42 nodes.
The other five builds have ordinary field coverage and synthetic bounds
checks. The Sky adapters use separate guarded readers. Full record arrays,
group limits and the conditions for writes are unchanged.

On those six copied builds, [Scene and Actor observers](scene-loads.md#scene-observer-baselines)
start a fresh comparison after a recorded loader completion. Class counts,
stored-name counts and named transforms accept an optional interruption
callback for recovery after failed reads. Property queries offer the same
recovery with a handler and a final `true`. All six builds have
[protected startup evidence](../parity/milestones/M03-typed-inspection-and-watches.md#scene-observers-across-loader-completions).
On the Daybreak builds, Horizon and Kyoto, an unchanged stored identifier
spanned the first field completion. Fixtures cover consecutive loads of
one path and a forced completion during a read.
Neither Sky build supplies this loader sequence.

The shared [game-test orchestrator](game-tests.md) has fresh-process acceptance
for core lifecycle scenarios on all eight pinned builds and for Sky2's
known-save field scenario. Actor, property and VM support is operation-specific.
Combat logging exercises the toolkit's resource observers and recording APIs.
Sky2's three journals ran before the protected Krone Trail field became available.
The selected player changed from unavailable to present, the roster was empty
and the setter journal recorded zero writes during that resume.

The [shared combat observation API](combat-observations.md) exposes sampled
battle windows on both Sky builds, both Daybreak builds, Horizon and Kyoto's
WaveBattle mode. The
resource stream covers all eight profiles, with HP only on Kyoto and both
Nordics builds. The shared API and recorder
have deterministic standalone fixture coverage. A protected Horizon field
trial matched the installed recorder's idle flag and all resource values. Both
Nordics builds matched exact HP and the selected party ID in protected fields
and verified unavailable activity. A Sky2 field trial matched idle activity,
an empty roster and selected-character resource pairs. All four trials restored
storage. Individual source and state acceptance appears below.

Both Sky profiles declare the owned resource setter callback. A separate
protected Sky2 idle trial verified registration and cancellation twice. Positive
deliveries, callback-local roster matches and the opt-in copied target status
word have fixture coverage. The raw word is local to the matched callback.
[Resource setter observations](combat-observations.md#observe-native-resource-setters-on-sky)

The [protected separate-desktop tests](isolated-game-tests.md) have passing
known-field trials for both Sky, Nordics and Daybreak builds, plus Horizon.
That guide records the distinct minimized clock and Present results.
[Combined copied Actor details](scene-actor-spatial.md#combined-actor-details)
also have independent Terrain comparisons on both Nordics builds and Daybreak II.
Sky2, Horizon and both Nordics builds have protected live acceptance for the original
quaternion-vector call on copied values, including directions derived from
the selected character.

Daybreak I and II expose the rotation call with separate executable, routine
and consumer checks. Each complete original passed 40 numerical and ABI cases.
The installed Lua mod replayed a duplicate-name Daybreak I selection and a
unique Daybreak II terrain selection offline. Both protected Daybreak field
attempts stopped at unmuted startup audio and restored saves and preferences.
The ActorAxes mod ran live in Horizon, where the three axes of the uniquely
named GodRayActor matched independent reads on three updates.

The Kyoto call uses a separately pinned 393-byte routine. The existing protected
Kyoto field route still lacks unattended acceptance. Its offline SDK and original
math tests can be used without starting the game.

| Game | FDKss runtime | Offline asset tooling | Combat observations and replay |
| --- | --- | --- | --- |
| Trails in the Sky 1st Chapter | Pinned core runtime and bounded object/resource APIs | Explicit tables, FPAC and selected model workflows | Battle activity and selected HP/EP/CP. Installed resource journal baseline and original setter evidence. |
| Trails in the Sky 2nd Chapter | Pinned core runtime and bounded object/resource APIs | Explicit tables, FPAC and selected model workflows | Protected idle activity, empty roster and selected HP/EP/CP. Archived Details effect report. Fresh natural action capture remains open. |
| Ys X: Nordics | Pinned core Framework runtime, [copied application state](application-state.md), copied application timing, [Scene class inventory and group counts](scene-inventory.md), copied Actor string metadata, copied Actor names/raw flags, stored scene path and scoped scene-load completions | Explicit tables, P3A and selected model workflows | Selected and fixed-member HP streams, a paired baseline journal and copied boss Actor absence matched independent reads in protected fields. Activity stream unavailable. |
| Ys X: Proud Nordics | Pinned core Framework runtime, copied application-state ID, copied application timing, [Scene class inventory and group counts](scene-inventory.md), copied Actor string metadata, copied Actor names/raw flags, stored scene path and scoped scene-load completions | Explicit tables, P3A and selected model workflows | Selected and fixed-member HP streams, a paired baseline journal and copied boss Actor absence matched independent reads in protected fields. Activity stream unavailable. |
| Trails through Daybreak | Pinned core Framework runtime, copied tracked state ID, [copied Framework timing](framework-timing.md), Scene class inventory, copied Actor string metadata, stored scene name and scoped scene-load completions | Explicit tables, P3A, selected model workflows and [105 static Quartz entries](offline-assets.md#daybreak-quartz-catalogs) | Turn-battle flag and selected HP/EP/CP with pinned original and fixture checks. Protected live recorder baseline awaits a verified quiet startup. |
| Trails through Daybreak II | Pinned core Framework runtime, copied tracked state ID, [copied Framework timing](framework-timing.md), Scene class inventory, copied Actor string metadata, stored scene name and scoped scene-load completions | Explicit tables, P3A, selected model workflows and [126 static Quartz entries](offline-assets.md#daybreak-quartz-catalogs) | Turn-battle flag and selected HP/EP/CP with pinned original and fixture checks. Protected live recorder baseline awaits a verified quiet startup. |
| Kyoto Xanadu | Pinned core Framework runtime, copied tracked state ID, [copied Framework timing](framework-timing.md), Scene class inventory, copied Actor string metadata and [exact-slot keys](scene-actor-spatial.md#copy-kyoto-actor-selectors-and-status-keys), presentation rectangle, stored scene path and scoped scene-load completions | Explicit tables, FPAC and selected model workflows | Selected field-player HP, exact-slot HP and WaveBattle dispatch activity with original-code and fixture checks. Protected live baseline and transitions pending. |
| Trails beyond the Horizon | Pinned core Framework runtime, copied tracked state ID, [copied Framework timing](framework-timing.md), Scene class inventory, copied Actor string metadata, stored scene name and scoped scene-load completions | [Read-only catalogs of 116 Shard Skills and 126 Quartz items](offline-assets.md#horizon-shard-skill-catalog). The preset check uses 106 rows with the English table or 109 with both pinned language tables. Slot eligibility remains unavailable. | Protected idle turn-battle flag and selected HP/EP/CP. Positive turn-battle transitions and action attribution remain open. |

Offline support means the bounded copied workflows in [offline assets](offline-assets.md).
The [event index](offline-assets.md#find-event-functions-in-copied-scripts)
first shipped in [RC21](../parity/RELEASES.md#published-v080-rc21).
On all eight profiles it matches pinned base-language event rows to
copied scenario declarations. Unresolved names stay visible.
The [local call search](offline-assets.md#find-local-calls-in-a-copied-program)
first shipped in [RC22](../parity/RELEASES.md#published-v080-rc22).
It finds candidate calls with immediate arguments in copied programs
on all eight profiles. A match cannot establish runtime selection or
event execution.
The [event call search](offline-assets.md#find-events-that-call-a-local-function)
first shipped in [RC23](../parity/RELEASES.md#published-v080-rc23).
On all eight profiles, it links each candidate to the event rows naming
its caller. It lists unmatched callers separately and cannot
follow calls through helpers.
Both searches gained [typed arguments](offline-assets.md#inspect-typed-arguments)
in [RC24](../parity/RELEASES.md#published-v080-rc24). On all eight
profiles they distinguish nil, integers, stored floats and string offsets.
Float filters compare packed words, including the sign of zero.
Neither tool follows string offsets or evaluates computed arguments.
The Daybreak I, Daybreak II and Horizon [preset checks](offline-assets.md#xipha-item-line-restrictions)
enforce 42 documented item line restrictions per title. Character slot
checks can verify affinity, openness and adjusted totals against a
[supplied layout](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/evidence.md).
The [saved exchange check](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/evidence.md)
compares indexed slots and shared stock against an independent expectation.
Live slot and application evidence remains unavailable.
The six non-Sky builds' [stored identifiers](current-scene.md) are non-atomic copies from the
sampled root, with no successful-load, gameplay or lifetime guarantee.
On those builds, a mod can [resume observation](current-scene.md#resume-after-a-refused-read)
after an interrupted read. The Sky map reader has a separate contract.
Unknown formats/sections retain raw data or are refused. It does not establish
native loading, every asset or runtime capture. Upstream Ingert compatibility
does not promote the FDKss Horizon row.

Promote logging support only with verified event meaning, identity or declared
absence, ordering, measured loss, replay checks and transition/cleanup acceptance.
List damage, healing, resources, actions, status and encounter boundaries
separately as each becomes accepted. Resource changes alone do not identify an
attacker. Action games may need boundaries different from command battles.

See [direction](direction.md) for staged delivery and [features](features.md) for
broader modding limitations. Complete shared-service combat logging has not been
accepted for any game yet.


Both pinned Nordics builds additionally provide [copied scene-load completions](scene-loads.md).
The six non-Sky builds provide [copied stored Actor translation/quaternion components](scene-actor-spatial.md),
with paginated exports and independent float-bit comparisons. Coordinate frame,
units, attachment effects and retained-object lifetime remain unassigned.
The [named transform watcher](scene-actor-spatial.md#watch-a-named-transform)
has protected live checks for unique references in Proud Nordics and ambiguous
references in Horizon.
Both Nordics builds and Horizon have protected live coverage for the copied
controlled-character snapshot. Both Daybreak SDKs expose the same query
through their separately pinned field-map controllers. Both selectors have original-code
replay and synthetic transition coverage. Protected live SDK acceptance is pending.
[Controlled character snapshots](scene-actor-spatial.md#read-the-controlled-character)
Both Nordics builds provide [current and effective maximum health for the selected party character](scene-actor-spatial.md#read-current-health).

Installed ObjectProbe matched 157/157 HP and the selected Actor's exact pose through the common Scene-slot property query in separate protected Adamas runs on both builds. Each query exposed read-only `hp` and `max_hp` as numbers and kept pose available for the unselected PlayerActor. The observer delivered one baseline and cancelled while owner updates continued. Both staged SDKs declare the operation. [Inspect an Actor by its direct Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

Horizon provides integer current and maximum health for its selected field Actor when the status wrapper resolves to a matching party table row. In the protected `d6010` field, CurrentSceneObserver and independent reads agreed on 967/967. The observer cancelled as owner updates continued. [Read current health](scene-actor-spatial.md#read-current-health)

Horizon also exposes copied HP, EP and CP pairs through `fdk.player_resources()`. Five original field HUD replay cases verified individual and combined gauge inputs. CurrentSceneObserver matched the independently read 967/967 HP, 310/310 EP and 66/200 CP on two owner updates in a fresh protected field. [Read player resources](scene-actor-spatial.md#read-current-health)

Horizon PlayerResourceJournal sealed one protected field baseline with all three resource pairs. An independent Scene traversal and savedata-row read agreed with the observer, which cancelled while owner updates continued. Two recording and replay passes produced identical bytes. Selection boundaries and resource changes have generated fixture coverage. [Sample the selected player's resources](combat-observations.md#sample-the-selected-players-resources)

Horizon ObjectProbe copied the exact selected slot's pose and all six integer resources in one property read. An independent traversal matched the values, and the observer cancelled while owner updates continued. A second Actor of the same class had pose access and no selected-character resource properties. Both Daybreak builds declare the same resource properties with original-code and fixture coverage. [Inspect an Actor by its direct Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

Horizon accepted a protected conditional CP assignment from 66 to 65 and back to 66. The installed API refused stale expected CP and HP/EP requests. Independent reads matched the precise one-word edit and exact restoration of the full status row. PlayerResourceJournal recorded the decrease and increase with unknown attribution. The run advanced 28 Presents over 133 foreground observations, exited and restored saves and preferences. [Conditional resource edit](engine-api.md)

Horizon and Sky2 verified `fdk.set_scene_actor_resource_if_current` with exact Scene-slot locators in protected fields. Horizon's direct call refused a wrong slot, class, name and path and restored 66 CP from 65. Sky2's PropertyTuner used the guarded Actor path and restored 200 CP from 199. Both refused stale values, exited and restored storage. Sky1 has generated SDK and fixture coverage. [Conditional resource edit](engine-api.md)

PropertyTuner discovered the conditional properties of named Scene slots in protected Horizon and Sky2 fields. The same query submitted and restored a one-point CP edit in each game. Both position comparisons refused stale coordinates. Horizon exposes CP and position on the selected slot. Sky2 also exposes HP and EP on the guarded player. [Scene-slot query API](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

The sealed Horizon CP recording replays as a partial Details window. The schema 3 file and protocol 2 fixture receiver agree on both observed CP changes and the Horizon build. The outcome is unknown and all six meter projections are empty. Live Details capture remains Sky2-only. [Sampled resource replay](https://github.com/rebelshadowrm/FDKss/blob/v0.6.0-rc.1/docs/reference/combat-observations.md#replay-sampled-resource-changes-in-sora2-details)

SelectedHealthJournal recorded the same 967/967 values during a fresh Horizon trial, with an independent field comparison. The installed full and LiveIntegrationTools packages produced byte-identical sealed recordings, raw replays and timelines. Generated fixtures cover both Nordics builds, both number formats, gaps and absent values. The installed RC4 journal also matched the independent selected float32 HP before and after reload on both Nordics builds. [Record selected-character health](combat-observations.md#record-selected-character-health)

Daybreak II has an independent integer health adapter for a selected Actor with a direct savedata status row. Exact original resolver replay and generated fixtures cover the first matching key, slot stride, changed or unknown sources and integer precision. The SDK and selected-health recorder declare the pinned build. Its protected live comparison remains pending. [Read current health](scene-actor-spatial.md#read-current-health)

Daybreak I uses its own verified savedata row layout and selected Actor key. It also checks the save lock. Original-code and generated fixtures cover exact first-match behavior, integer precision and lock refusal. The SDK and selected-health recorder declare Daybreak I. Its protected trial stopped on the startup audio guard before the health comparison.

Daybreak I's original status-plate replay confirmed the stored HP, EP and CP pairs, including a stored CP maximum other than 200. Protected field tests matched 756/756 HP, 210/210 EP and 200/200 CP with the selected original status row before and after reload.

Daybreak II's original status plate uses a separately pinned row resolver and reads the three pairs after its derived-stat refresh. Protected field tests matched 1,797/1,797 HP, 320/320 EP and 200/200 CP with the selected original status row before and after reload.

In both protected Daybreak fields, the resource watch reported unavailable
before the selected Actor appeared. The six read-only integer properties
were available on the guarded selected slot and absent from a same-name
nonselected slot. Both journal generations sealed and replayed.
[Player resource watches](combat-observations.md#sample-the-selected-players-resources)

Kyoto's protected Continue route verified unavailable HP at the title and
530/530 HP in the copied-save field before and after runtime reload. The
installed journal and report preserved the integer HP pair. Both closed
journals replayed independently, and cancellation was checked while
Framework updates advanced. [Player resource watch](combat-observations.md#sample-the-selected-players-resources)

Both Daybreak status readers supply `hp` and `max_hp` to the exact selected Scene slot alongside its copied pose. Generated fixtures cover first-match priority, integer precision, an unrelated same-class slot, invalid status sources and safe absence. A protected Horizon regression matched 967/967 with the shared reader. The Daybreak slot projections have offline and SDK coverage. [Inspect an Actor by its direct Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)
These owned path/result observations retain no Scene/Actor reference and do not
approve arbitrary native loading or generic gameplay readiness.
Pinned Daybreak I/II, Kyoto and Horizon also provide separately pinned field-manager completion
observations, compared after natural loading of their respective copied saves.
Daybreak I additionally exposes owned [title-phase scalars](title-phase.md).
The copied-fixture test independently gates its Continue/confirmation inputs;
other builds and games remain unsupported for this API.
Horizon's copied-save tests use its separate read-only title-memory gates; these
diagnostics do not add a public title-phase capability.

## November 21 mod-facing acceptance

| Capability | Build-specific evidence |
| --- | --- |
| Indexed Actor details | Horizon field, three independent comparisons. The six non-Sky adapters select the copied layout. Both Sky games use their own Scene search. |
| Property copies from discovered Actor references | Sky2 field, independently matched class, name and entity ID. Sky 1 also matched class, name, entity ID, position and the direct slot in two protected RC5 runs. |
| Actor selection by entity ID | Sky2 independently matched unique, ambiguous and missing selections in a field with 4,133 supported Actors. Sky1 exposes the same guarded reference workflow with offline SDK coverage. |
| Sampled player resources | The installed Sky2 journal recorded CP 200, 199 and 200 during a protected edit and restoration. Independent reads matched both changes. Sky 1 matched 1,220/1,220 HP, 650/650 EP and 192/200 CP in two protected RC4 trials and replayed both reload generations. No combat action was involved. |
| ResourceJournal | Sky2 field lifecycle and empty recording replay. Both Sky adapters passed native fixtures with setter observations, overflow, post-copy failure and reload. |
| Details combat replay | Pinned Sky2 archival observations reproduce the saved partial encounter through the Details projection. |
| Exact named Actor position | Horizon unique selection and Sky2 ambiguous/missing selections passed protected comparisons. Other profiles have no new live acceptance for this API. |
| Quartz inspection | Sky2 field export and comparison of seven stored item and level pairs, with pinned English item names. Sky1 has offline original six-slot membership and level checks. Equipment legality, application and restoration remain open. |
| Script-visible inventory counts | Both Sky profiles matched all 5,000 IDs across both original storage widths before and after reload. The local InventoryExport copies stock and selected marks to create-only JSON. |
| Stored characters and QuartzNotebook | Sky2 mod listed 39 direct IDs and matched seven stored slots and counts in Krone Trail. The installed preview compared a real and a hypothetical preset. Sky1 has generated SDK and original six-slot lookup coverage. |
| Compiled script parameters | Both Sky adapters expose declared argument words and trailing defaults. Sky2 matched the copied original declarations of two equipment functions twice in Krone Trail. The six non-Sky adapters have no parameter reader. |
| Quartz slot level requirement | Sky2 preview checks the current slot level against the desired item's pinned table entry. Original code replay covers the unsigned comparison. Other legality checks and the Sky1 level rule are open. |

### Evidence for each pinned adapter

Each cell describes the highest demonstrated use of the specific operation.
SDK means the operation is exposed and has offline checks. Field means a
protected live comparison passed. Mod means the installed example exercised
the operation. A dash means this adapter does not expose that operation.

| Build | Filtered Actor's Scene index | Exact Actor position by name | Property copy on discovered Actor | Character slots and inventory | Resource setter recording |
| --- | --- | --- | --- | --- | --- |
| Sky 1st Chapter | â€” | SDK | SDK | SDK, six slots | Mod in native fixture |
| Sky 2nd Chapter | â€” | Field, ambiguous and missing | Field | Mod in field, seven slots | Mod in field, empty journal. Events in native fixture |
| Ys X Nordics | SDK | SDK | â€” | â€” | â€” |
| Ys X Proud Nordics | SDK | SDK | â€” | â€” | â€” |
| Daybreak | SDK | SDK | â€” | â€” | â€” |
| Daybreak II | SDK | SDK | â€” | â€” | â€” |
| Horizon | Field, sibling Scenes | Field, unique | â€” | â€” | â€” |
| Kyoto Xanadu | SDK | SDK | â€” | â€” | â€” |

Four Sky2 Details research traces reproduced all 54 expected encounter events
through archival replay. The Details recorder, projection, replay and storage
checks passed with the four resulting encounters. A separate protected Sky2
recording produced two sampled CP rows in the schema 3 Details timeline.
Both rows survived storage and all six meter modes stayed empty. Other builds have no
Details encounter acceptance. Sky1 and Sky2 equipment setters are under
investigation. The SDK currently exposes read-only loadout inspection.

Sky1's read-only preset preview checks the original slot-level prerequisite using
60 pinned table rows for ten characters. Offline original-code replay covers
the character/slot lookup and the six-slot level branch. The protected field
attempt stopped at the startup audio guard before any loadout observation.

The installed NordicsHealthJournal mod recorded ADOL at 157/157 HP in each
pinned Nordics Adamas field. Three independent comparisons in each process
matched the stored name, name hash, Scene count and both float32 bit patterns.
The versioned recorder retains observed absence and interruption. Timers stop
with their owning mod. Natural battle damage and action attribution remain open.

Both Nordics builds expose the selected party member's game ID and current
row alongside name and health in one owned SDK copy. The journal captured
ID 1 in row 0 for ADOL on each build. Each was checked against the current
Game row, Actor and borrowed status three times. The party row describes
the current observation and has no persistent identity across transitions.

The NordicsParty mod also inspected the other party member in both protected
Adamas fields. On each build ID 1 was ADOL in row 0 with 157/157 HP and
control. ID 2 was KARGIA in row 1 with 73/73 HP. Three independent comparisons
per game agreed on the names, hashes, Scene count, control flags and HP bits.
Generated cases cover an absent member, duplicate IDs and a foreign Actor.

Both Sky adapters support sampling a variable through the current registration
owner, group and script name. In a protected Sky2 field the installed example
observed three distinct monster registrations with `hardattack_charge` equal
to 8, and an absent fourth registration. Independent reads matched each word.
All four timers cancelled. Changed values, recovery after interruption and a
present nil variable have generated regression coverage.

Sky2 roster timeline labels have offline acceptance against the Details
September status capture and both pinned English tables. The original peer
reader reproduced the recorded matches for IDs 0, 2, 5 and 6. Two archived
October FDKss roster observations contained Estelle (0) and Agate (5).
The other two status words, 119 and 60014, stayed unlabeled. Positive setter
membership and label selection have generated coverage. A fresh battle
observation remains open.

For Sky2, the installed preset preview checked six outgoing Quartz against
the independently observed inventory and the game's loaded item table.
All 1,382 item IDs and inventory limits agreed with the pinned English table
in two field observations. Both Sky builds passed original removal-branch
checks for empty slots, full stacks and the special inventory range. Sky1
has offline acceptance for this operation.

Both pinned Sky games have original-instruction replay of the ordinary
inventory credit on Quartz removal. The preview groups repeated outgoing
Quartz into one stack. In the archived Sky2 seven-Haze example, all six
outgoing returns fit. The incoming Haze shortfall remains five. Cases with
two returns and only one free space report the excess slot.

Both Sky adapters expose copied registrations for a loaded script name. The
installed ScriptRegistrations example matched ten Sky2 registrations for
`mon5027_c11`, each with a distinct owner key in group 2. It also matched three
`ai_default_p` records in group 4, one `system2` record and a missing name.
The original Sky1 lookup has offline replay coverage.

Both Sky SDKs expose `script:observe_registrations`. During a protected
Sky2 Krone Trail resume, a Lua mod saw `mon5027_c11` grow from zero to one,
seven and ten registrations. Two independent field reads matched the final
ten indices, owners, groups and reference counts. The shipped
ScriptRegistrations example reported ten owners before cancellation. Changes
to existing rows, removals and interrupted reads have host regression coverage.
Sky1 has offline coverage for this observer.

Both Sky adapters offer a registered-variable read keyed by exact script name,
owner and group. The Sky2 example copied `hardattack_charge` from three of
the ten `mon5027_c11` registrations. Independent reads verified each
declaration, current value address within its descriptor and tagged integer
8 twice. The name-only variable lookup continued to reject ambiguity.

Sky2 setter recordings export to the Details schema 3 timeline. The native
fixture supplied 128 observations, including a failed post-write copy, and a
gap of three. All 128 passed the peer codec and store, with empty totals in
all six meter modes. A positive original setter in a protected live encounter
remains pending.

Offline preset composition supports Sky1 and Sky2. All 84 Sky1 and 128 Sky2
selectable IDs matched the respective pinned Orbment tables. Against the
archived Sky2 Krone Trail observation, a seven-Haze preset reported six
replacements and a shortfall of five. Sky1 has generated-snapshot coverage.

The Sky Lua SDK can also discover variables by declaration index within a
selected registration. On Sky2, ScriptRegistrations displayed all three
declarations of `mon5027_c11` for three different owners. Names, metadata,
tagged values and past-end behavior matched the original script and current
descriptors at two field updates. Sky1 has offline profile coverage.

Both Sky builds passed original-code tests for the slot element comparison.
In a protected Sky2 field, the installed planner checked character 1 against
all 98 loaded slot restrictions and 1,382 item elements. Two slots required
element 5. The preview rejected a mismatching element and accepted a matching
element for this individual check.

The installed BattleRosterJournal replayed archived natural rosters through its
Lua callback on both Sky profiles. Sky1 retained counts 8, 7, 0 and 5. Sky2
retained 4, 0 and 4. A fresh protected Sky2 field independently matched 32
empty reads. Positive live acceptance of the new observer remains open.

Both Sky SDKs offer a conditional XYZ placement for the current upright player.
The original call submits all three coordinates together. PlayerNudge passed
a protected Sky2 stale comparison, a two-axis move and restoration of the
original horizontal coordinates. The game continued updating height and the
example preserved that current height. Sky1 coverage is offline.

Sky2 preset previews identify both character-wide and same-line duplicate
groups. In the loaded game, all 128 Quartz IDs and groups and all 98 line
IDs matched the copied tables. The original comparison and line lookup ran
in 24 fixture cases. Installed preset editing demonstrated conflicts on one
line, a copy on a different line, and a character-wide conflict across lines.

On pinned Sky2 the loaded PlayerResourceJournal sent a protected CP change
from 200 to 199 and its restoration directly to the Details recorder. Both
stored events matched the sealed replay in sequence, time, target and values.
All six meter projections remained empty. The field test established live
sample delivery through the recorder and store. Natural battle attribution
and an on-screen meter demonstration remain open.

On the saved Sky2 Krone Trail setup, the installed planner rejected both direct
orders for exchanging Haze and Ember Blade. One order lacks a spare Ember
Blade. The other would install Haze while it still occupies its original slot.
The read-only result uses the verified Sky2 duplicate and ordinary stock rules.

In fresh original and Proud Nordics fields, a subscription to game party ID 2
reported KARGIA in row 1 at 73/73 HP while ADOL had control. Independent
reads matched on both sides of the callback. Both sessions cancelled the
observer on advancing updates. Control switches and interrupted reads have
host regression coverage.

Both Sky SDKs describe structured position copies. In a protected Sky2 field,
PlayerNudge used that property to move and restore the current player. An
Actor observer reported both changes and the engine-updated height. Sky1
has offline support for this interface.

In a protected Sky2 field, native receiver-bound placement refused another materialized Actor of the same class and a malformed reference. The selected player refused a stale position, accepted a two-axis move, and restored the original X/Z on advancing updates. Sky1 has offline coverage.

For the same Sky2 Haze and Ember Blade swap, temporary removal produced a
three-step plan. Both proposed installs passed the original duplicate scan on
the copied field inputs. This is offline plan verification.

The Sky2 slot-options tool matched the complete original compatibility function
for 896 combinations in the archived Krone Trail capture. Of 128 named choices
for slot 1, 107 passed, 20 conflicted with another equipped Quartz, and one
was already in the slot. Both proposed swap installs also passed in sequence.
Equipment application remains unverified.

In a protected Horizon field, ActorAxes queried the objects near
`d10dor01_00` in Scene 2. Independent field reads matched its three nearest
ObjectActors, their order, squared distances and rotated X axes. The query
found four eligible neighbors and excluded 3,491 ObjectActors in other
Scenes. The other five non-Sky SDKs have offline coverage for the query.

The six non-Sky SDKs also expose a two-name distance query. On Horizon,
ActorAxes measured 61 stored units from `d10dor01_00` to `d10dor01_02`
in Scene 2. Reversing the selection reversed the X displacement. Independent
reads matched both endpoints. A landmark in a different Scene and a missing
landmark each returned their selection status. The other five builds have
offline coverage.

On both Sky builds, the original install path looks up the character again
after removal. With a missing record and no fallback, it can reach the debit
call without writing a slot. With a table fallback, it can select a record
whose stored character ID differs. The offline step checker therefore compares
the slot, its neighbors, levels and observed inventory on both sides.
In a fresh Sky2 field, two QuartzNotebook captures included unequipped stock.
The checker correctly rejected a proposed install across the unchanged field.

The protected Sky2 PropertyTuner run used two different Scene character
references. The non-player character reported 200/200 CP and retained its
original status bytes after a mismatched request. On the selected player the
same method changed CP from 200 to 199 and restored 200. Both Sky adapters
have host coverage for clamping and a receiver that expires before submission.

PropertyTuner discovered different conditional edits on three held Sky2
receivers in a fresh field. The player exposed HP, EP, CP and position,
another character exposed the three resources, and an ObjectActor exposed
position for reading. An independent status copy matched all six resource
values for the other character. A player CP watch reported 200, 199 and 200
and then cancelled. Sky1 has offline coverage and generated SDK declarations.

The Sky2 Details bridge preserved game, executable, adapter and session
through the recorder, history and sealed replay of a protected field CP
change and restoration. The recorder marked the live pipe origin as Game.
Replaying an earlier recording over a fixture connection recorded Fixture.
All six meter projections stayed empty for these unattributed resource changes.

The Sky1 Quartz planner matched the original compatibility return on 5,040
checks covering 84 named Quartz, six slots and ten characters. The inputs
came from the pinned English tables and copied saved configurations. The
original loader sorted 779 item records and converted every Quartz flag
before comparison. The checks included both kinds of duplicate and locked
slots. This is offline evidence. Sky1 field application remains open.

The Sky1 copied-save exporter matched both six-slot configurations for
characters 0 and 1 from a protected Perzel Farm save against the original
character lookup on the decoded payload. A named preset replaced Silver
Shield with Attack 1 in its preview. The copied save kept its original hash.
The reader verifies the game's payload checksum before selecting a record.

The Sky1 copied-save exporter also verifies spare inventory against the pinned Orbment table. On a Perzel Farm copy, all 84 counts matched the original item-count routine. Twelve Quartz had one spare each. The slot-1 preset preview consumed the sole Attack 1 and returned Silver Shield in its projected inventory.

On the pinned Sky2 build, PropertyTuner discovered six methods on the
controlled Chara and four on a MapObject. The three type queries and all
16 transform components matched independent reads for both receivers.
Receiver-specific discovery also has Sky1 fixture coverage. Direct Sky1
method calls and property edits check the Framework update owner before
resolving the receiver.

In a protected Sky2 field, a selected character's condition observer returned
an empty list that matched independent reads. Selecting a MapObject produced
one terminal failure. Both Sky profiles have fixture coverage for storage
changes during a read. The Lua tests cover duplicate keys, changed bytes and
callback cancellation. Live observation of a changing condition is pending.

The standalone runtime and installed QuartzNotebook listed two archived
Krone Trail observations and a Perzel Farm export after reload and after
process restart. An unrelated mod saw its own empty directory. File discovery
also passed at the 4,096-entry boundary and refused an oversized directory.

The [settings capacity tests](../parity/milestones/M01-installed-author-platform.md#data-directory-capacity)
cover two processes competing for the last entry and recovery from
interrupted publication on Windows and Linux. The Windows host read the
last revision after a full-directory refusal, a mod reload and a restart.
The [save journal tests](../parity/milestones/M01-installed-author-platform.md#explicit-save-contexts)
use two synthetic labels per profile and the same key for a shared
setting. These tests use mod-owned files. Game save identity and
recovery of a gameplay change require separate evidence.

FieldBookmarks saved and compared the selected player's coordinates on Sky2
in Krone Trail and Horizon in VAR-halla. Both saved files matched independent
reads of the underlying coordinates. The installed mod also read both files
after a standalone reload and refused a bookmark from the other build.
The SDK declaration is present for both Sky builds, both Nordics builds,
both Daybreak builds and Horizon. The live bookmark comparisons cover Sky2 and Horizon.

On Sky2, FieldBookmarks observed the player inside a saved area, outside
after a guarded position change, and inside again after restoration.
Independent position reads confirmed both crossings. In Horizon, two
stationary region subscriptions correctly reported opposite states and
cancelled. The other five location adapters have offline SDK coverage.

ConditionJournal recorded a start, an independently checked empty condition
array and a stop in a protected Sky2 field session. Offline replay preserved
all 679 insertion-trace and 457 removal-trace observations from two archived
Sky2 Details recordings. The timelines recovered 38 and 100 complete condition
arrays respectively, including four empty arrays in the insertion recording.
Sky1 journal coverage is synthetic. Fresh live changes remain unverified.

The Sky2 condition counter at record offset 44 passed 21 offline original-code
cases covering signed values and update gates. Two historical Sky2 combat
recordings supplied nonempty arrays for timeline comparisons. The signed
field is declared only in the Sky2 SDK. Live nonempty Lua reads remain open.

QuartzNotebook sampled three item counts in a protected Sky2 field session.
The initial callback matched independent reads for two ordinary item IDs
and one wide count. Synthetic tests cover subsequent changes, loss and return
of storage, callback isolation and cancellation after a failed read.
[Watch inventory counts](engine-api.md#watch-selected-inventory-counts)

The copied-save exporter read the Krone Trail Sky2 slot. Fourteen characters'
seven item IDs and levels matched the original lookup and the archived
protected field reads. All 128 spare Quartz counts matched the original
script getter on the copied payload. The original checksum loop reproduced
the stored checksum. [Saved Quartz loadouts](offline-assets.md#working-with-saved-quartz-loadouts)

Character discovery from a copied Sky save follows the Lua SDK's stored-ID
rules. The Perzel Farm save yielded 24 IDs and 76 excluded records. The
Krone Trail save yielded 39 IDs and 61 excluded records, matching two
independent live copies of the complete 100-record key array.

On Sky2, HookProbe discovered 17 currently available phases across nine native
hook names. Its update observers received both phases on successive frames.
The core regression verifies that an observer returning an integer cannot
replace a native result and that removal and reload each preserve delivery
counts. [Hook discovery](engine-api.md#discover-and-observe-native-hooks)

In a protected Sky2 field, VMProbe received 2,792 pre and 2,792 post
commands. Four natural calls to group 1 (commands 46 and 11) supplied
complete argument copies. Their logical word order matched independent
decoding of the legacy pre-hook bytes. Sky1 has fixture coverage.
[VM command arguments](engine-api.md#inspect-vm-command-arguments)

In a protected Sky2 run, VMProbe received 30 natural calls to group 1,
command 46. The unfiltered stream confirmed the program, function and
argument words for each call and counted 1,636 other commands before
removal. Three further matching calls arrived on the unfiltered stream after
removal. Sky1 has SDK and fixture coverage for selective subscription.

In Sky2, all 28 command groups returned the same implemented IDs as independent
field reads. Of 1,043 slots, 1,023 were populated. VMProbe selected command 46
from group 1 and received 114 calls by the end of enumeration. Sky1's
adapter passed the sparse-group fixture.

On Sky2, a protected field test compared the selected player's structured
`rotation_xyzw` property and all three ActorAxes results against an independent
read of the player's transform. The observer delivered one stationary sample
and accepted cancellation. The core regression covers changes between samples
and isolation of callback copies. Sky1 has offline coverage for this property.

On Sky2, QuartzNotebook reported all seven equipped slots and levels for
character 0 on Krone Trail. The rows matched independent reads on updates 12
and 18. An absent character produced one separate callback, and both timers
cancelled. Offline regressions cover changes in item, level, character
presence and manager availability. Sky1 has offline SDK coverage.

CurrentSceneObserver showed that the selected Horizon character belonged to
the root field-map Scene with 3,549 Actor references. Two external traversals
agreed with the SDK path and count. Nested same-class sibling selection has
synthetic coverage. The other four declared character-path adapters have
offline coverage.

In Horizon, the nearby-player query found 85 other character Actors in the
selected Scene. Its five nearest names, Scene slots, XYZ coordinates and
squared distances matched an independent traversal. CurrentSceneObserver
listed duplicate stored names in distinct slots. The other four declared
non-Sky builds have offline coverage.

On Sky2, the loaded item table matched 1,382 item IDs and stack sizes from
the pinned table file. QuartzNotebook matched independent reads of selected
ordinary, special and missing IDs on updates 10 and 15. Each Sky build's
original lookup was replayed for all 5,000 supported query IDs. Sky1 has
offline SDK coverage.

For the English tables, the original display paths reproduced all 779 Sky1
and 1,382 Sky2 names. In protected Sky2, the loaded names independently
matched all 1,382 rows. QuartzNotebook displayed all seven equipped names on
two updates. Other locales have no recorded name comparison.

Two archived Sky2 action recordings matched all 621 observations and all 13
action candidates in their Details ledgers. The earlier recording preserves
Tear Balm and EP Charge I as descriptor-derived item candidates. The later
one also preserves a directly captured original item ID of 1 for Tear Balm.
These are offline replay results from previously captured battles.

The original Sky1 and Sky2 count getters each returned the expected counts
for all 5,000 item IDs in generated storage. Protected Sky2 field reads
matched all 906 nonzero counts on two updates. A paged QuartzNotebook
search found one Haze (item 4340) both times. Sky1 has offline coverage.

The original slot lookup matched all 60 Sky1 definitions for 10 characters
and all 98 Sky2 definitions for 14 characters. In a protected Sky2 field,
the Lua SDK returned all 98 rules on two updates. Both copies matched the
loaded table and original lookup results. QuartzNotebook displayed all seven
rules for character 0. Sky1's level-bypass flag has offline coverage.

Offline preview of the captured Sky2 Haze and Ember Blade swap found three
steps. Both installs passed the original compatibility query in the projected
intermediate states. A Sky1 copied save yielded a one-step Attack 1 route.
A second Sky1 preset was refused for a slot element mismatch, matching
original result 3. Equipment application remains unverified.

Both Sky SDKs expose the loaded Quartz catalog. Sky1 has original-code
evidence for the 84 duplicate rules. On protected Sky2, all 128 catalog rows
matched independent loaded and file-table reads on two updates. The notebook's
held-item lists matched independent expectations for each of seven slots.
These lists cover duplicate and level restrictions.

All six non-Sky SDKs expose per-Scene Actor class counts. In a protected
Horizon field, the root and two same-class child Scenes held 3,549, 8 and
164 direct references spanning 8, 4 and 4 Actor classes respectively.
CurrentSceneObserver matched independently grouped references in every row.

Native plugin event selection is a shared runtime feature. Release tests
cover legacy broadcast, selected and empty lists, failed candidates, hook
filters and reload. In protected Sky2, NativeClock received both selected
phases on the verified owner thread before and after a shadow-DLL reload.
The stage logged two starts and two stops, and released both shadow copies.

One archived Sky2 probe recording reproduced 13 encounters and 226 events
through the Details replay reader. Every row in all six meter modes matched
direct processing by the peer, including 732,943 player damage, 18,331
healing and two deaths. Repeated exports were byte-identical. Fresh native
battle attribution remains open.

Both Sky adapter fixtures exercised paged original setters. The protected
Sky2 setter stream opened and closed a partial window in the fixture-disabled
Details recorder. The quiet field produced zero native calls or evictions.
A fresh positive game-origin setter remains open.

Both Sky SDKs expose selected Quartz item definitions. Sky1 has offline
coverage for its single character field. In a protected Sky2 field, all
128 loaded definitions matched independent reads and the copied table.
For character 1, two element-locked slots each retained 14 held choices
and an unrestricted slot retained 109. All 384 original compatibility
results agreed. All 128 shipped rows allowed any character. Restricted
character lists have fixture coverage. Equipment application remains open.

All six non-Sky copied SDKs expose direct Actor pages. In a protected
Horizon field, ten rows across the root and two same-class sibling Scenes
matched independent reads of their stored names, flags and all seven pose
components. Final partial pages and an absent Scene index also matched.

The JSON reader is a shared Lua feature with standalone Release coverage.
In a protected Sky2 field, QuartzNotebook compared a saved character 1
observation and a CLI-generated two-slot preset at two advancing updates.
Independent before/after equipment reads agreed and the wrong character
was refused. The live comparison performed no equipment edits.

On the pinned Nordics and Proud Nordics builds, NordicsParty recorded ADOL
(157/157 HP, controlled) and KARGIA (73/73 HP) in two successive recording
windows per game. Independent field reads agreed with both members. Health
stayed constant in these windows. Per-member changes and interruptions
have offline replay coverage. Live damage and action attribution remain open.

Fixed binding signatures have shared standalone coverage for Lua and native
callers. On pinned Sky2, Lua discovered both NativeClock signatures and the
packed vector rotation signature before and after reloading the plugin.
Wrong arguments produced the declared type or arity error. The identity
rotation returned the input vector on the verified engine owner thread.

On pinned Nordics and Proud Nordics, PartyHealthView displayed two members
from a separately loaded NordicsParty recorder. The display matched
independent health reads, cleared on withdrawal and observed newer revisions
after recording restarted. Standalone tests cover failed and successful
publisher reload and unload.

Both Sky SDKs expose whole-preset stock requirements. In protected Sky2,
a preset requiring six copies of item 3700 and one copy of 3701 had five
missing copies of 3700 and sufficient stock of 3701. Two live samples
matched the offline CLI and independent inventory and equipment reads.
Sky1 has six-slot fixture coverage. Equipment application remains open.

Sky1 and Sky2 renderer fixtures exercised read-only panel selection. Protected
Sky2 submitted two revisions of a QuartzNotebook stock report through the
D3D11 overlay at 1280×720. The selected revision cleared after withdrawal,
and both panels closed with zero suppressed keys. The live check observed
draw submissions. Pixel appearance and Sky1 field rendering remain unverified.

The CombatObservation panel uses the same read-only Sky overlay. Generated
fixtures check activity and resource updates, separate setter totals and
panel ownership changes. Protected live acceptance for this example remains open.

On pinned Horizon the class-filtered root page returned light probes at
slots 1, 344 and 479 and continued at 3172. Event boxes appeared at slot 3
in one sibling Scene and slots 5 and 7 in the other. Independent reads
matched the returned names, flags, transforms and next matching slots.
The other five non-Sky builds share the SDK and adapter implementation.

Pinned Sky2 delivered a compiled greeting, a sum over eight slices and
cancelled waits to their submitting mods. A second mod received only its own
job. Both retained results could be discarded inside the callback. Sky1
shares the job implementation and has offline coverage.

Pinned Sky2 read two distinct binary assets from competing mods through the
engine stream. Suspending the winner exposed the lower-priority bytes.
Suspending both yielded the original missing-resource result. Restoring and
reloading the upper mod selected its original bytes again. Sky1 shares the
selection implementation. Cached model and texture changes remain unverified.

Sky2 QuartzNotebook compared three named seven-slot presets with current
field equipment. Nine proposed installations matched return codes from the
pinned original compatibility routine offline. The live Lua output identified
element mismatches, compatible items and removals. Sky1 and Sky2 fixtures
also exercise different refusal codes for character, level and duplicates.
These checks leave equipment and stock unchanged.

The combined timeline exporter reproduced five rows from two archived Sky2
field journals and nine from three archived startup journals. Each projection
matched its single-journal replay. The latter includes the transition from
unavailable player storage to HP 10350, EP 4998 and CP 200 with an empty
battle roster. This acceptance used saved logs.

Both pinned Nordics games independently matched three pose samples for ADOL
and KARGIA, including all seven float32 components, containing Scene and
control selection. KARGIA had a materialized party row and stored translation
`(-1000000, 0, 0)` in both fields. These coordinates alone do not establish
that a companion is visible or nearby.

The shared Lua runtime exercises dynamic registration for ordinary events
and scalar filters. Protected Sky2 completed on-demand sums of 6 and 28.
A handler registered from the console removed itself and a later subscriber
during the first completion. Its replacement received the next completion
exactly once. Other games have shared-core coverage for this change.

Both Sky adapters and their generated SDKs expose guarded Actor reference
status. Sky2 independently matched the held player on two protected field
samples. Its fixture also covers removal and return to the collection, changed
vtable, unavailable reads, epoch expiry and refusal on the wrong thread.
Protected Sky 1 matched the held player before and after reload. A deliberately altered Scene epoch was refused.

Both Sky adapters check the collection before returning a
[Scene Actor page](engine-api.md#current-roots-and-scene-actors). Windows
fixtures exercise retirement, address reuse and fresh selection on the next
update. The fixtures simulate the timing of the notifications. Coverage of
unobserved removal paths remains open.

A protected Sky2 reload replaced a native-only NativeClock provider. An independent Lua consumer read its versioned update counts before and after replacement. The provider instance changed and the reported callback thread matched the independently read Framework owner in both samples. Other games have shared runtime fixture coverage for this extension.

Both Sky SDKs expose paged spare Quartz options. The protected Sky2 field produced 218 slot/item combinations across two slots. Counts and names matched independent inventory and table reads, and projected codes matched original installation checks. The six-slot adapter has fixture and SDK coverage for this operation.

Protected Sky2 returned all 13 parameter words and nine trailing defaults of AniBtlHitEffect for three distinct registrations of the same monster program. Each matched the archived original and loaded program bytes. Sky1 has build and generated SDK coverage for this operation.

A protected Sky2 field evaluated two original functions with three independently identified monster-script registrations. Two samples reproduced both AdjustSpeed branches and integer and mixed-number minimum predictions. The gameplay command refused. Sky1 has generated SDK and build coverage.

Two independently selected Sky2 monster-script registrations ran private copies of AdjustSpeed in the original VM. Completion values, cancellation, owner-scoped cleanup and unchanged loaded registration counts were checked. Sky1 has build and SDK coverage for selected-registration submission.

The protected Sky2 field displayed current Quartz equipment and two saved comparisons. The renderer submitted each selected revision, and a different mod selected its own panel without the previous owner closing it. Independent inventory and slot values remained unchanged. Exact key combinations and failed-reload isolation have fixture coverage. Both Sky SDKs declare the panel API.

In protected Sky2, NativeClock read a separate Lua provider's configuration and published at frames 10, 15 and 60 as the setting changed and was withdrawn. Reloading both mods repeated the result with new instances. Binary copies, short buffers, empty values, missing versions, failed provider reloads and native teardown have runtime fixture coverage.

Generated Sky1 player and setter journals passed the actual Details protocol 2 fixture receiver, schema 3 encounter store and six empty meter projections. The established Sky2 player recording exported byte-identical replay and message files. Sky1 live transport remains unverified.

Six non-Sky SDKs expose named Actor property queries. On Horizon updates 49 and 55, a held query returned an independently matched light probe and two ambiguous terrain references from sibling Scenes. All seven transform words, flags, class and containing Scene matched. The other five builds have SDK and shared fixture coverage for the query.

The direct-slot query independently distinguished Horizon's two terrain references named `FieldTerrain`. Both occupied slot 2, in the root and its child. Nordics matched terrain at slot 1 and a map object at slot 2. Both builds matched class, flags, containing Scene and all seven transform words through CurrentSceneObserver. Each cancelled its property observer while owner updates continued. The six non-Sky SDKs declare the query. Unnamed Actors have fixture coverage.

The portable slot pose copy has declarations for all eight pinned builds. In protected ObjectProbe tests, Sky2 matched the class, stored name, path, slot and all seven float32 transform components for two ObjectActors in sibling Scenes in two samples. Horizon matched the same fields for two `FieldTerrain` Actors at slot 2 in different Scenes. Both tests also refused wrong names and classes. Coverage for this operation on Sky1, both Nordics builds, both Daybreak builds and Kyoto is offline and SDK-level. [Copy a Scene slot pose](scene-actor-spatial.md#copy-a-scene-slot-pose-across-games)

The [slot pose observer](scene-actor-spatial.md#observe-a-scene-slot-pose)
is declared in all eight pinned SDKs. With the [RC14 package](../parity/RELEASES.md#published-v080-rc14),
watches on copied saves matched independent transforms on all eight
builds before and after Lua reload. Wrong names gave `missing`. An
incorrect [expected slot count](scene-actor-spatial.md#check-the-owning-scene-during-a-watch)
interrupted the comparison.

In a separate Kyoto development test, two watches resumed with fresh
samples when the count returned during the barrier event. Count drift
within one Sky lookup and replacement of a guarded token have fixture
coverage. A matching count cannot establish Actor identity.

The [Kyoto selector and pose watch](scene-actor-spatial.md#watch-a-kyoto-character-by-selector)
shipped in [RC15](../parity/RELEASES.md#published-v080-rc15).
On the pinned Kyoto build, all 13 character slots matched independent
selector and transform reads before and after Lua reload. The other
seven builds refused both operations in both generations.
During a separate [development run at the barrier](../parity/milestones/M04-ownership.md#watch-a-kyoto-character-by-selector),
two slots changed selectors. Watches for the old selectors interrupted.
Watches for the new selectors and those following the slots started
fresh comparisons. Equal selectors can hide a replacement.

The [Kyoto Scene lookup](scene-actor-spatial.md#find-a-kyoto-character-after-its-slot-moves)
shipped in [RC16](../parity/RELEASES.md#published-v080-rc16).
On the pinned Kyoto build, all 26 unique matches agreed with independent
slot, selector and pose reads before and after Lua reload. The other
seven builds refused the lookup. A separate [development run at the barrier](../parity/milestones/M04-ownership.md#development-barrier-crossing)
found two characters in new slots and withheld poses for two missing
selectors. Ambiguous matches have generated coverage. A selector can
repeat, so a match cannot prove continued Actor identity.

The [selector watch](scene-actor-spatial.md#watch-a-kyoto-selector-across-slot-changes)
shipped for the pinned Kyoto build in [RC17](../parity/RELEASES.md#published-v080-rc17).
Across Lua reload, 26 unique observations matched independent slot and
pose readings. The other seven games refused the watch. In a separate
[development run](../parity/milestones/M04-ownership.md#development-watch-at-the-barrier),
two selectors moved to earlier slots and two became missing. Each slot
count change started a new comparison. A selector can repeat between polls.

The [bound pose reader](scene-actor-spatial.md#bind-a-slot-pose-for-later-reads)
passed the [RC18 package checks](../parity/milestones/M04-ownership.md#rc18-package-checks)
on all eight pinned builds. Each reader returns a fresh copy and stops
at the first failed check. In a [separate Kyoto test](../parity/milestones/M04-ownership.md#held-readers-at-the-kyoto-barrier),
six readers stopped after slot count changes. A replacement between
calls can go undetected. Synthetic tests cover same-address replacement
on Sky and a changed Kyoto selector at a fixed slot count.

The [bound player location reader](scene-actor-spatial.md#track-one-player-selection)
passed the [RC19 package checks](../parity/milestones/M04-ownership.md#rc19-package-checks)
on both Sky games, both Nordics games, both Daybreak games and Horizon.
Kyoto refused the call. On Sky 1, a reader detected a stale player
when the same map loaded again after a return to title. The five
controller-based builds check a copied locator and slot count. A
replacement with the same observable values can go undetected.

On both Sky builds, the [bound inventory reader](engine-api.md#compare-party-stock-for-one-player-selection)
matched 64 selected counts and 54 available acquisition marks per
observation in the [RC20 package checks](../parity/milestones/M04-ownership.md#rc20-package-checks).
The other six builds refused the call. On Sky 1, the active reader
stopped at title. The idle reader stopped after the same map loaded
again. Sky 2 has stable field coverage. Changes to counts and marks
have synthetic coverage. The reader follows one player, but stock
belongs to the party.

The typed Scene-slot query also uses the verified property schema of a guarded Sky Actor. Sky2 ObjectProbe matched stored names, entity IDs, paths and transforms for two slots in two protected samples. Horizon regressed the copied query's update flags, Scene indices and transforms for two slots. Both runs checked locators and cancelled their subscriptions. Sky1 has generated SDK and fixture coverage for the guarded query. [Inspect a Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

The portable locator page is declared for eight pinned builds. Protected Sky2 matched three pages with 36 locators in each of two samples. Horizon matched two pages with 20 locators. ObjectProbe reopened selected rows through the property query. Empty and unverified slots, continuation and truncation have fixture coverage. [List Scene slots](scene-actor-spatial.md#list-the-direct-slots-in-a-scene)

Both Sky SDKs declare one-shot conditional resource edits from exact guarded Scene slots. In a protected Sky2 field, PropertyTuner cancelled one plan, refused a stale expected value, changed CP from 200 to 199 and restored 200 with a new plan. Independent reads matched all resource words and the exact receiver. Replaced selections and native errors have generated coverage. The live edit applied to CP on Sky2. [Prepare a Scene-slot resource edit](engine-api.md#prepare-a-scene-slot-resource-edit)

The same preparation lifecycle applies to XYZ for the guarded current player. Protected Sky2 refused a stale vector, submitted a move of about 0.01 stored X units and restored the original. Independent reads checked the original placement hook, actor position, orientation and transform. Sky1 has SDK and fixture coverage for this prepared operation. [Prepare a Scene-slot edit](engine-api.md#prepare-a-scene-slot-resource-edit)

FieldBookmarks used the public placement API to return to a saved point in a protected Sky2 field. It refused a different Scene and submitted the exact saved XYZ. The settled X and Z matched the saved point, and the original ground placement adjusted Y by about 0.0023 stored units. The installed example's synthetic tests cover changed Scene, build and selection. [Player bookmarks](scene-actor-spatial.md#save-a-player-position-bookmark)

The named query's matching locators independently found both Horizon terrain references and both selected Nordics objects. Scoping each match to its own path produced one locator and the guarded slot query reopened it. Tests reject malformed slots and keep the previous detail and page result shapes. The locator declarations are in all six copied-value SDKs.

The Windows install exports direct-slot locators, filters them by class, exact
Scene path, and first stored-name bytes, and inspects individual saved
locators on all eight pinned builds. Protected field tests matched copied
positions with independent reads before and after reload. The Kyoto
Continue route also verified refusal of a title locator in the field when
its path, slot, class, and name still matched. The inspection checks the
stored Scene identifier, which can repeat across visits.
[Direct-slot export and inspection](actor-export-query.md#export-and-filter-direct-actor-slots)

The [optional slot count check](actor-export-query.md#check-the-owning-scenes-slot-count)
passed in the local Windows install on all eight pinned builds before
and after Lua reload. It checks the owning Scene of each selected record.
A detected mismatch discards the selection. A matching count still allows
a different Actor to occupy the same slot.

The Actor radius query found two Horizon terrain locators at radius zero and one when scoped to the child Scene. A 25-unit Nordics query matched four map objects in independent distance order. Fixtures cover the inclusive boundary, derived classes, stale paths and stable ordering at equal distance. Six non-Sky SDKs declare the query.

The full and OfflinePeerTools packages produced the same Sky2 encounter placement report from copied `mp2000` resources. It links 221 monster settings against 124 authored areas. Three selected positions matched exact float32 words through the current Sky2 Actor API and independent reads. The live roster remained empty throughout the comparison.

Protected Horizon, Nordics and Proud Nordics each matched player and target coordinates, Scene slots, deltas and stored distances for the named waypoint query. Horizon selected the most distant of 3,379 exact-class candidates. Both Daybreak adapters have SDK and offline coverage. Kyoto has no player waypoint declaration.

Protected Nordics sampled the unique KARGIA Actor twice through independently cancelled subscriptions and reported a missing name. Copied position and flags matched independent reads. Positive property changes, map transitions and interruption recovery have fixture coverage. Six non-Sky SDKs declare the observer.

Protected Sky2 compared two logical keys across eight pairs of original stream reads, including lower-layer fallback, complete absence, suspension and reload. Both Sky SDKs expose per-file exclusion lists. Sky1 has offline and SDK coverage for this operation.

On Sky2, two fresh inventory subscriptions each matched all 906 nonzero entries from an independent 5,000-ID read on mp2000. Fixtures exercised positive and negative deltas, disappearance, invalid reads and changed-Scene baselines. Sky1 has SDK and offline coverage for the subscription.

Protected Sky2 matched 13 inventory records across two samples, including all seven QuartzNotebook slots, a marked item at zero stock and a clear mark at zero stock. Both original item-list gates agreed with generated mark and count cases. The local InventoryExport matched 15 separately selected records on each profile, including ordinary and special IDs, and preserved prior JSON through reload. [Inventory export](engine-api.md#export-copied-inventory)

Nordics and Proud Nordics each delivered four ordered health messages from NordicsParty across two journal runs. PartyHealthView reported both party members and unsubscribed while recording continued. Both builds matched independent stored names, control state, HP and maximum HP. Queue saturation and publisher replacement have runtime fixture coverage.

Protected Sky2 delivered three consecutive NativeClock samples to ClockSettings before reload and three more afterward. The callback thread matched the independently observed framework owner. Unsubscribing stopped delivery while native updates continued. Other game processes have no live acceptance for this plugin export.

Horizon resolved both FieldTerrain Actors through separate root and child paths on two protected field updates. Checked poses, flags and containing indices matched independent reads. A same-class sibling ordinal and a disappearing path were exercised in fixtures. Six non-Sky SDKs declare these selectors.

All eight pinned SDKs declare `fdk.scene_paths_snapshot`. ObjectProbe matched all 25 Sky2 paths and all three Horizon paths against independent hierarchy and slot-count reads on two protected samples. In each game it discovered and reopened one Actor through the page and property APIs. Sky2 advanced 18 Presents across 233 foreground observations, and Horizon advanced 28 across 185. Both runs restored original storage and exited. The other six builds have SDK and offline coverage for this operation. [Discover Scene paths](scene-actor-spatial.md#discover-the-current-scene-paths)

ObjectProbe's `fdk.observe_scene_paths` callback matched independent hierarchy and slot-count reads on protected Sky2 and Horizon. Each subscription delivered one owned baseline and cancelled while owner updates continued. Sky2 advanced 18 Presents across 261 foreground observations, and Horizon advanced 27 across 199. Both restored original storage and exited. All eight installed SDKs declare the observer. Changing identifiers, invalid reads and absence were tested in generated fixtures. [Observe Scene paths](scene-actor-spatial.md#discover-the-current-scene-paths)

Both Nordics SDKs expose `fdk.scene_actor_health_at_path` for the exact enemy Actor type and owned status. Original getter and HUD replay covered current and base maximum HP, including display clamping. Generated fixtures check mismatched names, wrong classes, invalid status and a replaced status pointer. Neither protected Adamas save contained a `CEnemyActor`. Each installed probe checked wrong-class refusal on two updates. Nordics advanced 27 Presents across 165 foreground observations, and Proud Nordics advanced 28 across 189. Both restored storage and exited. Positive live enemy health remains unverified. [Read an enemy slot](scene-actor-spatial.md#list-the-direct-slots-in-a-scene)

Both Nordics SDKs expose optional `actor_group_count` on copied Scene trees. Two protected Lua samples per build matched independent empty Adamas group directories and direct Actor counts. Each run advanced 27 Presents, restored storage and exited. Nordics recorded 158 foreground observations and Proud Nordics recorded 169. The typed selection also reports `actor_group_member_counts`. Separate protected samples matched empty lists and exact direct counts on both builds. Populated groups have generated fixture coverage. [Read the Scene tree](scene-inventory.md)

The shared `party_resources` stream matched both party members on each Nordics build across two protected subscriptions per ID. Cancellation stopped delivery while owner updates advanced. Both games advanced 27 Presents, exited and restored storage. Nordics recorded 163 foreground observations, and Proud Nordics recorded 182. Generated fixtures cover control changes, unavailability, interrupted reads and same-path load boundaries. [Subscribe to an explicit party member](combat-observations.md#observe-either-nordics-party-members-hp)

On both Nordics builds, CombatObservation separately recorded IDs 1 and 2, then replayed and verified all four protected captures. Each original HP pair and control flag matched the compact export and the selected sealed journal. Both runs advanced 27 Presents and restored storage. The installed standalone host also verified a 111-record generated journal and its 96-row compact tail. [Record a fixed party member](combat-observations.md#record-and-export-a-sampled-session)

Both Sky SDKs declare selected VM command completions. Each original executable supplies a separately verified dispatch location and the same complete 95-byte routine. Protected Sky2 VMProbe matched 33 command 1:46 completions with the existing entry and post streams. Those calls included `AniWait` with observed result 1. Removal stopped the selected callback while the broad hook observed three further matches. Sky2 advanced 20 Presents over 193 foreground observations, exited and restored storage. Sky1 has offline and SDK coverage. [Observe VM completion](engine-api.md#inspect-vm-command-arguments)

Both Sky SDKs declare a bounded selected command completion history. Protected Sky2 VMProbe retained three of 30 command 1:46 completions, reported 27 evictions and paged the retained data in order. Copied arguments stayed independent of caller edits. The native stream continued after the history stopped. Sky2 advanced 21 Presents over 192 foreground observations, exited and restored storage. Sky1 has offline and SDK coverage. [Read VM completion history](engine-api.md#inspect-vm-command-arguments)

Horizon VM completion remains research. Original-code replay verified the selected dispatch and argument layout offline. Fresh protected trials confirmed both command registrations and restoration of the experimental hook. They observed zero selected completions with the observer active. The Horizon SDK does not declare this hook.

All eight SDKs include authored-script declaration inspection in the shared Lua runtime. The installed standalone host and protected Horizon CompiledMath returned identical copies of seven function and parameter declarations. Protected Sky2 matched the same program and still ran the Sum and NestedWait jobs to results 28 and 42. Horizon advanced 28 Presents over 123 foreground observations. Sky2 advanced 20 Presents over 213 observations. Both games restored storage and exited. [Browse compiled declarations](lua-api.md#restricted-script-execution)

The pinned Horizon SDK includes the selected field Actor's integer `hp` and `max_hp` in exact Scene slot queries. Protected ObjectProbe copied 967/967 and the exact pose words from the selected slot. A different Actor of the same class still provided its pose and refused HP. The observer delivered an owned baseline and cancelled. Horizon advanced 27 Presents over 126 foreground observations, restored saves and preferences and exited. [Inspect an Actor by its direct Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

Protected Horizon PlayerNudge refused stale XYZ, then moved X from `-64.74099731445312` to `-64.73099517822266` and restored all three coordinates exactly. Independent settled snapshots matched Actor and controller positions. The quaternion and controller yaw stayed bit-identical through both updates. The run advanced 27 Presents over 127 foreground observations, restored original storage and exited. [Submit a selected Actor position](engine-api.md#submit-a-position-for-the-selected-horizon-field-actor)

ObjectProbe resolved the selected character at direct slot 3451 on Horizon, 29 on Nordics and 30 on Proud Nordics. Its public slot property query matched the independently read pose words, stored name and path in each protected field. All three advanced 27 Presents, with 123, 149 and 170 foreground observations respectively. Each exited and restored saves and preferences. Both Daybreak builds declare the slot locator and have offline coverage. [Locate the selected character's Scene slot](scene-actor-spatial.md#find-the-scene-containing-the-selected-character)

Protected Horizon FieldBookmarks saved the current position and compared it after a 0.010002-unit X move. The native slot edit refused a neighboring same-class Actor, a changed stored name and stale coordinates. Returning to the bookmark restored all three position words, preserved the Actor quaternion and controller yaw, and left the bookmark bytes intact. The game advanced 27 Presents across 128 foreground observations, exited and restored saves and preferences. [Player bookmarks](scene-actor-spatial.md#save-a-player-position-bookmark)

Horizon PlayerNudge copied and compared the selected controller yaw and Actor quaternion. It refused a neighboring slot, stale orientation and a tilted replacement. A protected turn changed yaw by approximately 0.01 radians. Restoring the copied pair restored all five words exactly. The Actor and controller positions, quaternion storage mode and stored Euler values stayed unchanged. Horizon advanced 27 Presents across 132 foreground observations, exited and restored saves and preferences. [Turn the selected Actor](engine-api.md#turn-the-selected-horizon-field-actor)

Horizon exposes a copied turn-battle flag and a cancellable observation timer. Offline replay ran four original getter/dispatch cases and the original initializer, start and end writes. CurrentSceneObserver matched an inactive flag and 967/967 selected-character health against independent reads on a fresh protected Horizon field. It delivered one baseline and cancelled as owner updates continued. The game advanced 28 Presents across 178 foreground observations, exited and restored original storage. The pinned Horizon SDK declares the operation. Positive live transitions remain unverified. [Observe Horizon's turn-battle flag](combat-observations.md#observe-horizons-turn-battle-flag)

The installed TurnBattleJournal and SelectedHealthJournal sealed six ordered rows from one protected Horizon session. The inactive flag and 967/967 health matched independent reads. The full and LiveIntegrationTools packages produced byte-identical recordings and timelines. The test advanced 28 Presents across 157 foreground observations, exited and restored original storage. Generated fixtures cover an active sample, interruption, verified absence and a fresh baseline. [Record Horizon turn battle and health](combat-observations.md#observe-horizons-turn-battle-flag)

On Sky2, ObjectProbe independently matched a unique Actor among 4,133 supported references. Seven Actors shared its entity ID and 349 shared its name. Two fresh comparisons matched the combined selection, address, pose and reference status. Both Sky SDKs declare the selector; Sky1 has offline coverage.

Guarded Scene locations matched the original hierarchy for the Sky2 player, six field monsters and two ObjectActors on two updates. The ObjectActors occupied direct slots 93 and 11 in sibling Scenes 1 and 2. Original-code tests verify each Sky layout. Repeated membership and result caps have fixture coverage. Both Sky SDKs declare the method, with fresh live acceptance on Sky2. [Actor Scene locations](engine-api.md#current-roots-and-scene-actors)

ObjectProbe reopened both Sky2 sibling ObjectActors by exact path and slot. Two protected samples matched the independent class, name bytes, entity ID and float32 position. Wrong names and classes, missing slots and missing siblings returned nil. Fixture coverage includes a replaced slot and a binary name. Both Sky SDKs declare the lookup. [Scene slot lookup](engine-api.md#current-roots-and-scene-actors)

The Sky2 SDK's field monster setup method matched six live Actor references in Krone Trail to the original table and owning areas on two updates. Five references shared row 57 and one used row 61. All six shared the stored name `chara` and entity ID 0. The survey returned an empty array for the authored area with no active member. The field remained outside battle and original storage was restored. [Field monster setup](engine-api.md#inspect-a-field-monsters-authored-setup)

Sky2 battle activity matched an independent inactive Manager and empty roster on two protected updates. BattleActivityJournal logged one initial sample and stopped on request. Original-code replay covers each Sky build's activity, flag and owner contracts. The Sky1 adapter and journal have original-code, generated and SDK coverage. An archived Sky2 Details trace provided 15 raw snapshots across five intervals, including an active flag before roster population. Fresh positive encounters and attribution still need separate acceptance. [Battle activity](combat-observations.md#observe-battle-activity)

The installed combat recorder replayed the three protected BattleActivityJournal rows and projected 15 verified activity samples from 2,310 archived Details observations. Both timeline outputs were deterministic, and a comparison against the default archive timeline found every original row unchanged after removing the optional activity field. Overlapping roster and activity streams have generated coverage for order, attachment and loss handling. [Replay battle activity](combat-observations.md#observe-battle-activity)

Installed resource-summary replayed six sealed inputs twice. The Sky2 player recording yielded one CP gained and one lost; both Nordics party journals contained baselines only. A 50-row Details trace separated watched writes from 19 setter entries; a 1,047-row trace left 437 requests unmeasured. The Sky1 setter input was generated.

QuartzNotebook captured Sky2 character 0 twice from the selected browser on mp2000. The two new files matched independent reads of all seven occupied slots, their levels and all seven stock counts. The renderer displayed zero changed slots after each capture. A reserved name, a duplicate save and another mod taking the panel preserved existing files. Equipment, saves and preferences were unchanged. Ctrl+F5 dispatch and modifier checks used the public fixture. Both Release suites passed 196/196.

Native plugins can inspect host bindings at startup and on the owner thread through stop. The ABI 1 extension reports absent, string, dynamic typed or fixed typed operations, copying ordered argument and result types. NativeClock selected the available Sky2 getter before and after reload, independently matching Framework owner 17416 in both instances. Legacy startup, fixed empty signatures, isolated mod bindings and foreign-thread refusal passed standalone coverage. Two earlier pre-attach audio timeouts restored storage and left no target process. The accepted run advanced 18 Presents with 240 foreground samples and restored storage. Both Release suites passed 196/196.

The Sky SDK exposes script:registered_functions(owner, group, offset, limit) and ScriptRegistrations displays a selected owner's declarations. Two protected Sky2 samples compared first, middle, final and empty pages for two of ten mon5027_c11 registrations against independently read loaded program bytes and the pinned archive. Both registrations reported 118 functions. AniBtlHitEffect required four of 13 arguments. Both Sky SDKs generated. The first build exceeded the compiler's literal size limit and was retained. The corrected public and private-enabled Release suites each passed 196/196. The live run advanced 18 Presents with 269 foreground observations, restored saves and preferences and left no target process. Sky1 has SDK and offline coverage for this operation.

Both Sky SDKs declare `script:registered_variables(owner, group, offset, limit)`. Installed ScriptRegistrations matched 16 pages and the displayed values for two registrations of `mon5027_c11` on the pinned Sky2 build. The protected run restored the hooks and storage. Sky1 has offline coverage for the page. [Script inspection](lua-api.md#restricted-script-execution)

The installed full Sky and six non-Sky copied-value SDKs now include one shared Lua runtime declaration for 21 functions and three fields. Exports from all eight pinned originals matched the shared definition. The EngineDiagnostics component supplied the six non-Sky bundles by itself. The installed standalone host compiled the SDK stubs and exercised lifecycle, timers, binding lookup, owned data, snapshots and ordered events through HelloFDK, ClockSettings and PartyHealthView. The public and private-enabled Release suites each passed 196/196. The DLL still matches the last accepted Sky2 build.

A new Lua entry point browses direct Actors by a root-to-owner Scene path within the same checked traversal. Both numeric and path bookmarks retain direct slots and exact-class continuation. In Horizon, both Terrain owners matched independent fields on two updates; filtered LightProbe paging advanced through direct slots 1, 344 and 479. Nordics matched MapObject slots 2, 3 and 19. Missing paths returned empty pages. Exact poses, names, flags and Scene counts matched independent reads. Six copied SDKs generated. Public and private-enabled Release passed 196/196. Both live runs restored storage and exited. Horizon recorded 28 Presents and 156 foreground observations; Nordics recorded 27 and 167.

Sky SDKs now expose function pages and parameter/default copies for a mod's compiled program bytes. The inspect operations use the same authored-header checks as execution and leave the script manager alone. Independent parsing of the installed CompiledMath file matched all seven declarations on Sky2. Selecting Sum and NestedWait by index produced verified private jobs with results 28 and 42 in 11 and 9 slices. Completion delivered once and both examples discarded the retained results. The first build exposed an internal helper name ambiguity and was retained; the corrected public and private-enabled Release suites each passed 196/196. Both Sky SDKs generated. Sky2 advanced 18 Presents with 242 foreground observations, exited and restored storage.

Scene pages now accept a base class and include its pinned descendants without losing concrete classes or direct-slot continuation. Both Nordics builds matched independently recovered original-image ancestry and live memory on two protected snapshots. The exact-class control remained empty and both numeric and path selectors agreed. All six copied SDKs generated. Public and private-enabled Release passed 196/196. Both games restored storage and exited. Nordics advanced 27 Presents with 163 foreground observations, and Proud Nordics advanced 27 with 196. Three Horizon trials stopped on startup audio timeouts and restored storage. The first Nordics verification used an incorrect tab delimiter and was retained with its cleanup evidence.

The shared Lua SDK can write bounded deterministic JSON with strict Unicode, exact signed integers, explicit empty arrays and nulls. The standalone fixtures checked sorted keys, float signed zero, hostile values, depth and the exact output size limit. Both earlier failures were retained: a disabled writer and a Lua error caught across a C++ exception frame. Both corrected Release suites passed 196/196. Eight installed SDKs declared the writer and the standalone host exercised it. Two live Sky2 QuartzNotebook captures produced byte-identical files and matched the independently read seven equipped slots, levels and stock counts. The protected run advanced 21 Presents with 211 foreground observations, restored storage and exited.

The shared Lua SDK can observe latest snapshots on the owner thread, delivering initial absence, changed revision, withdrawal and provider replacement as copied rows. Fixture checks cover equal revision and equal bytes after reload, failed reload, empty payload, withdrawal, unload and cancellation. Protected Sky2 ClockSettings started after NativeClock had published and received frame 1 first. Subsequent samples were frames 20 and 25 before reload and 10 and 15 afterward. Native and Lua records matched the independently observed Framework owner. Cancelling stopped notifications while the publisher continued. Eight SDKs generated and both Release suites passed 196/196. Sky2 advanced 20 Presents with 225 foreground observations, restored storage and exited.

On protected Sky2, the native snapshot observer delivered ClockSettings interval 10 from an existing publication, interval 3 after a new revision and the default 60 on withdrawal. After reload, the same sequence used a new provider instance. All six callbacks matched the independently observed Framework owner. The plugin ABI fixture also covers empty values, failed provider replacement, self-cancellation, failed callbacks and expiry before stop.

QuartzNotebook can validate and transfer exact observation and preset bytes through its owned Data directory. An installed Sky2 mod imported the archived CLI plan over a mod snapshot and compared its two changes with character 1. It copied a fresh character 0 capture byte-for-byte, preserving all seven equipped slots and stock counts. Re-import after reload refused the existing name, and all file hashes stayed identical. A wrong-character comparison and malformed import refused. Both Release suites passed 196/196. Sky2 advanced 21 Presents with 203 foreground observations, exited and restored original storage.
