# Feature support and limitations

The comparison follows the workflow categories in the official
[UE4SS feature list](https://github.com/UE4SS-RE/RE-UE4SS). It describes FDKss
implementation boundaries, not an upstream compatibility claim. Full parity is
not yet implemented. Shared engine discovery/adaptation is a core requirement;
all eight pinned games now demonstrate the shared core lifecycle platform.
Richer engine capabilities remain bounded to their accepted per-game packs.

| Workflow | Implemented FDKss capability | Remaining limitation |
| --- | --- | --- |
| Lua scripting | Lua 5.4, isolated mod states, [single-mod reload](lua-api.md#reload-one-running-mod), timers, keybindings, binding discovery and persistent create-only per-mod data files with filename discovery. [Shared Lua editor declarations](copied-api-sdk.md) accompany all eight SDK bundles. | Startup side effects can survive a failed reload. General gameplay script execution and unrestricted native calls are not implemented. |
| Console diagnostics | The [Windows client](tools.md#console-transfer-timeouts) identifies which transfer timed out or failed while waiting. The inspector uses the same client. | A canceled transfer cannot establish whether the game executed a command. |
| Inspector slot selection | [Find an exported record](tools.md#inspect-a-saved-actor-slot) by number, name bytes or class. Check the current Actor and Scene classes and XYZ on [all eight pinned builds](../parity/milestones/M03-typed-inspection-and-watches.md#rc34-package-checks). | Manual read of one slot at a time. Recapture after departure. A matching locator can have a different occupant. |
| Inspector mod panels | Show [copied status and boolean settings](lua-api.md#publish-status-and-settings) from one mod per [Windows inspector window](tools.md#inspect-a-mod-panel). | Requires a running provider on a pinned build with owner updates. In-game rendering and arbitrary widgets are outside this API. |
| Version diagnostics | Compare [`fdk.version`](lua-api.md#runtime-version) with `FDKSS_SDK_VERSION` and the package README. | Use binding discovery and the plugin ABI for compatibility checks. |
| Standalone host | [Start, reload and unload individual mods](installation.md#run-the-standalone-host) interactively or from a command file. Check the remaining mods on the next tick. | Unload clients before their providers. Engine bindings require a game attachment. |
| Mod order | [Declared requirements](lua-api.md#require-another-mod), provider-first startup and updates, reverse shutdown, missing-provider and cycle diagnostics | Use exact folder names. Versions and published service values require separate checks. |
| Mod storage | [Revisioned global settings](lua-api.md#revisioned-mod-settings) and [separate journals](lua-api.md#keep-one-journal-per-save) for explicit game profiles and save labels | Authors identify the save and reconcile game rollbacks. A journal cannot make a gameplay change and a file write atomic. |
| C++ mods | Versioned C ABI, native/hybrid mods and shadow-copy reload | Engine calls remain limited to registered, verified operations |
| Object search | [Guarded Sky Actor searches](engine-api.md#current-roots-and-scene-actors), copied Scene trees, class/name filters, RTTI inheritance, guarded Sky player selection and same-Scene proximity queries on the six non-Sky profiles | An observed lifetime change can interrupt Sky searches until the next update. Unobserved reuse remains possible. Copy-local indices expire with the snapshot. |
| Inspect exported Actor slots | [Inspect one locator or compare up to 64 current occupants](actor-export-query.md#export-and-filter-direct-actor-slots) in the recorded process and Scene | The CLI checks each row separately. A failed Scene check invalidates the group. Slot order can change within one load. |
| Property inspection/editing | Sky scripts can compare and edit Framework time scale, player XYZ and character HP/EP/CP. PropertyTuner accepts a held character reference and PlayerNudge uses receiver-bound XYZ placement. [Property API](engine-api.md#property-declarations) | Receiver-bound position edits require the currently selected player. Multi-property transactions and full lifetime coverage remain open. |
| Observe a selected Actor | A Sky mod can ask a held Actor for its property schema, copy fields and subscribe to changes. Covered characters expose HP, EP and CP with their maxima. Each sample copies the requested resource values together. PropertyTuner also observes position changes. [Actor properties](engine-api.md#property-declarations) | A Scene reference can expire. Reading several property groups samples them separately. |
| Native hooks/calls | Application/VM hooks, selected getters/placement/scalars, quaternion-vector rotation across all eight pinned builds, and HP/EP/CP pre/post observation | The rotation call has live acceptance on Sky2, Horizon and both Nordics builds. Sky1, Kyoto and Daybreak I/II have original-code and offline SDK coverage. General gameplay and animation calls remain open. |
| Battle data | Bounded copied roster, level and HP/EP/CP with maxima in both Sky builds | Names, teams, persistent combatant identity, action attribution and outcomes are not provided by this API |
| Combat observations | Shared Lua subscriptions expose [sampled battle windows and selected-character resources](combat-observations.md). CombatObservation exports compact recordings and complete stopped journals. The [offline scope summary](combat-observations.md#summarize-resource-scopes-after-a-session) checks resource movements across the session. Installed baselines matched idle activity and resources on Sky2 and Horizon and selected party ID and HP on both Nordics builds. | Activity sources on six profiles and resource sources on eight. Active window sequences have fixture coverage. Source, recipient, damage, healing and outcomes require further evidence. |
| Application state | The six non-Sky builds copy native state IDs and observed Scene loads. [Scene and Actor observers](scene-loads.md#scene-observer-baselines) start a fresh comparison after an observed completion. Original Nordics has save-load and main-menu observations. | Each game has its own state identifiers. Gameplay readiness and Actor lifetime remain unverified. |
| Presentation dimensions | Kyoto copies its [application presentation rectangle](application-viewport.md), with independent startup/reload comparisons | Before renderer scaling; dynamic resize/device-loss and other game adapters remain unverified; no drawing API |
| Stored scene identifier | Shared Lua [scene identity and observer](current-scene.md) return the Sky map ID or the stored path/name from the six non-Sky builds. Non-Sky also provides [optional recovery across gaps and loads](current-scene.md#resume-after-a-refused-read), status and inspector views | Non-atomic stored field; writes can precede load failure, deletion can precede pointer clearing; no retained reference or gameplay predicate |
| Stored Actor records | Both Nordics builds provide [copied name bytes, hashes and raw flags](scene-actors.md), SDK/status and independent comparisons | No retained handles, persistent identity or active/gameplay semantics; text status retains console output bound |
| Stored Actor metadata | All six non-Sky profiles provide [copied string slots, optional hashes and raw flags](scene-actor-metadata.md), paginated exports and independent comparisons | String roles/encoding remain unassigned; no fabricated hash, retained handle or gameplay predicate |
| Stored Actor spatial components | The six non-Sky profiles provide [copied translation and XYZW quaternion](scene-actor-spatial.md), paginated exports and independent float-bit comparisons | Stored non-atomic values; coordinate frame, units and attachment effects remain unassigned; no retained handle or active predicate |
| Controlled character | Both Nordics builds, Horizon and both Daybreak games expose the [selected character's copied name and pose](scene-actor-spatial.md#read-the-controlled-character) and its [exact Scene slot](scene-actor-spatial.md#find-the-scene-containing-the-selected-character). Nordics also exposes the name hash and [current and effective maximum party character health](scene-actor-spatial.md#read-current-health) | Each build verifies current Scene membership. Nordics checks the exclusive control flag. Horizon and both Daybreak games follow independently verified field-map controllers. The slot locator has protected live acceptance on both Nordics builds and Horizon. Both Daybreak builds have offline coverage. |
| Scene class inventory | Both Nordics builds, Daybreak I/II, Horizon and Kyoto provide bounded [stored class/count copies](scene-inventory.md) with independent comparisons and status output | Includes inactive pools; no instance identity, retained handle or gameplay predicate; other profiles unsupported |
| Scene Actor group counts | The copied Scene tree on both Nordics builds can include [stored group directory and typed member slot counts](scene-inventory.md) | Counts follow the original stored vectors. Populated member groups have generated fixture coverage. |
| Boss Actor presence | The two Nordics builds expose a copied [boss Actor predicate](scene-inventory.md#sample-nordics-boss-actor-presence) across direct, grouped and child Scene entries | Positive cases replay the original predicate with generated storage. Natural encounter transitions remain open. |
| Party HP observation | The shared combat API follows either [Nordics party member](combat-observations.md#observe-either-nordics-party-members-hp) through changes in player control | Each subscription has its own Scene and member baseline |
| Actor selector inspection | Kyoto copies the [Actor selector and optional status key](scene-actor-spatial.md#copy-kyoto-actor-selectors-and-status-keys) from an exact direct Scene slot | Original-code and fixture coverage. Copied values can repeat across Actors. |
| Character pose by selector | On Kyoto, [copy or watch a pose and selector together](scene-actor-spatial.md#watch-a-kyoto-character-by-selector). A watch can skip mismatches or start a fresh comparison when the selector changes. | A protected crossing changed both sampled selectors. Repeated values and changes between samples can hide replacements. |
| Character lookup by selector | On Kyoto, [find the current slot and pose](scene-actor-spatial.md#find-a-kyoto-character-after-its-slot-moves) for a unique selector in one Scene. | Two selectors moved to earlier slots on a protected crossing. Duplicate selectors withhold the pose in generated tests. |
| Watch a character across slot changes | On Kyoto, [search by selector on each poll](scene-actor-spatial.md#watch-a-kyoto-selector-across-slot-changes). A changed slot or count starts a new comparison. | Only a unique match supplies a pose. Repeated selectors can hide replacements. |
| Read a slot on later updates | On all eight pinned builds, [bind a pose reader](scene-actor-spatial.md#bind-a-slot-pose-for-later-reads) to a Scene path, direct slot, class, name and slot count. | A failed check permanently stops the reader. Matching values can hide a replacement between calls. |
| SDK generation | Verified Sky layout prefixes/annotations/signatures; pinned eight-game metadata-only RTTI/vtable exports and [accepted non-Sky copied-API bundles](copied-api-sdk.md) | Unknown signatures stay candidates; non-Sky native declarations remain empty; RTTI does not recover arbitrary field reflection |
| Inventory and Quartz | Both Sky planners check per-slot compatibility, temporary clears and observed stock. The copied-save exporter reads named loadouts and spare counts for all 84 Sky1 or 128 Sky2 Quartz. [Inspection guide](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/sky-loadouts.md#read-a-sky1-loadout-from-a-copied-save) | Sky2 has live field captures. Sky1 save inspection has offline original-code coverage. Live equipment exchange, refresh effects and restoration remain open. |
| Content/script authoring | File overlays, FPAC extraction, JSON bytecode assembly and restricted loaded-function calls | Engine-owned object creation, general Actor-context action/wait jobs and the original source-language compiler are not implemented |
| Scene/model export | Scene transforms, MDL v4 geometry, supported skinning/isolated clips and packed colors | Complete scene reconstruction, native playback/blending, GPU deformation and shader/material fidelity remain incomplete |
| Offline peer assets | Verified copied P3A/FPAC packages, seven table profiles/editing and external v1/v2/v4 model/motion/material workflows | Native loading/rendering/collision and unknown table semantics remain unverified; explicit raw coverage retained |
| Game adaptation | All eight pinned builds support the mod lifecycle and [Scene slot pose copies](scene-actor-spatial.md#copy-a-scene-slot-pose-across-games). Both Sky builds also provide guarded Actor references. | Check the [slot schema](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot) for available properties. Copied values cannot establish continuous Actor identity. |
| Framework timing | Daybreak I/II, Horizon and Kyoto provide separately pinned [owned clamped/scaled/smoothed steps, scale and ring words](framework-timing.md), status/inspector/SDK and independent startup/reload comparisons | Non-atomic; ring index/population are not counters or FPS; no writable clock control or other profile inferred |
| Application timing | Both Nordics builds provide [copied counter/step/reported FPS](application-timing.md), status and repeatable independent matrix comparisons | Non-atomic; counter wraps, FPS can be historical; no wall-clock or gameplay-clock guarantee |
| Core diagnostics | RuntimeDiagnostics mod and copied runtime-status CLI across eight games, plus standalone host fallback | Engine delta is not wall-clock FPS; core readiness is not save-menu/gameplay readiness |
| Compatibility | Selected gameplay, transition, reload and cleanup checks | Complete controller/IME/device-loss and all-required-state acceptance remains incomplete |

Pure asynchronous calls can select a loaded Sky script by registration owner and group. Private timer waits also run as mod-owned jobs. These operations do not supply a
verified Actor-bound gameplay job. Both Sky adapters expose loaded function
parameter words, trailing defaults and by-reference flags by index through
the Lua SDK. [Script inspection](lua-api.md#restricted-script-execution)

Sky scripts can watch a declared variable on a specific registration when
several loaded programs share the same name. The ScriptRegistrations example
logs a value, a missing selection or an interruption.
Mods can also subscribe to sampled changes across all owners of a script.
The callback groups registration slots by owner and group and reports
additions, removals and changed slot or reference counts. A missing manager
interrupts the comparison. Scoped variable writes remain unavailable because
the ordinary registry lock does not cover a second descriptor teardown path.

An Actor constructor notification does not create an engine-owned object.
Diagnostic addresses and catalog signatures do not approve
invocation. Non-atomic copied data does not establish persistent object identity.


Both pinned Nordics builds additionally provide [copied scene-load completions](scene-loads.md).
These owned path/result observations retain no Scene/Actor reference and do not
approve arbitrary native loading or generic gameplay readiness.
Pinned Daybreak I/II, Kyoto and Horizon also support copied field-manager scene completions. Daybreak I
adds [title-phase observations](title-phase.md); other games have no title-phase API.

Filtered Actor details can report the containing Scene of each match and the complete Scene tree in one guarded copy. Horizon passed a protected field comparison. [Lua selection and index semantics](scene-actor-spatial.md#finding-the-scene-that-contains-a-match)

Both Nordics builds support recording selected-character HP through the
NordicsHealthJournal Lua mod and replaying the exact values offline.
[Recording guide](scene-actor-spatial.md#watch-the-selected-characters-health)

The NordicsParty example looks up each materialized party member by game
ID and shows current HP, effective maximum HP and who has control. Mods can also subscribe by ID to track a member as control changes.
[Party lookup](scene-actor-spatial.md#read-current-health)

Sky2 mods can export resource setter requests and observed results to the
Details timeline. The replay preserves lost sequence intervals and unknown
attribution. [Combat observation formats](combat-observations.md)

Sky1 and Sky2 players can build named Quartz presets from captured slots
and compare inventory needs without opening the game.
[Preset editing](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/sky-loadouts.md#compose-a-quartz-preset)

Sky mods can subscribe to changes of the complete copied battle roster and
record ordered resource snapshots for replay.
[Battle journal](combat-observations.md#record-changes-to-the-battle-roster)

On the pinned Sky2 build an optional timeline view labels four independently
corroborated party status words. Setter labels require unique roster membership
at the time of the call.

Sky2 player and setter recordings can also enter the Details recorder as
protocol 2 partial observation windows. The capture pipe, encounter store and
six meter projections accepted a replay of two sampled CP changes and an empty
field window. Original-code fixtures separately exercised missing setter
sequences and failed post-call reads. [Recording commands](combat-observations.md)

The live Sky2 player bridge sends changes to the same Details recorder while
the game runs. Each selected player scope has its own observation window.
Lost samples interrupt the comparison. [Live setup](https://github.com/rebelshadowrm/FDKss/blob/v0.6.0-rc.1/docs/reference/combat-observations.md#stream-player-samples-into-details)

Sky mods can compare the entire current XYZ position before sending one
placement to the original game routine. The PlayerNudge example checks its
selection before undoing a move. [Conditional placement](lua-api.md#move-the-current-sky-player-conditionally)

Sky property discovery can include the structured XYZ position. Mod authors
can copy and observe the complete triple. On the current player they can
compare and submit a replacement triple with one call. [Property guide](engine-api.md)

A Sky mod retaining a Scene Actor can submit its XYZ placement only while that reference still resolves to the current player. PlayerNudge uses the native receiver check for move and undo.

Sky2 preset planning can show a shortest rearrangement that temporarily empties
a changed slot, subject to the observed inventory and duplicate groups.
[Quartz planning](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/sky-loadouts.md#compose-a-quartz-preset)

For a Sky2 character capture, the Quartz planner lists named choices for each
slot with the game's compatibility result and the observed spare count. A
preset preview also checks each install against its proposed intermediate
equipment. [Quartz options](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/sky-loadouts.md#compose-a-quartz-preset)

Sky1 also supports named slot options and preset compatibility checks using
its six-slot rules and the first chapter's return codes.
[Sky loadout planning](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/sky-loadouts.md#compose-a-quartz-preset)

Sky2 resource windows retain their game, executable SHA-256, adapter and
session through Details history and replay. The local receiver also records
the transport origin. [Combat observations](combat-observations.md)

The six non-Sky SDKs support on-demand searches for nearby Actors around a
unique stored name. Results rank matching references in the anchor's own
Scene and retain the copied metadata and pose. [Nearby Actors](scene-actor-spatial.md#find-nearby-actors-in-the-same-scene)

Mods can measure two named landmarks in one traversal. Only matching names
require transform copies. Unique landmarks in the same Scene return a
directed displacement, distance and squared distance.

On either Sky build, `actor:method_schema()` lists the methods available on
the selected Actor. A mod can use each method's argument count, return count
and mutation flag to decide which calls to make. The PropertyTuner example
uses this to inspect an Actor's type and copy its full transform.

Sky mods can subscribe to changes in one character's ordered raw condition
records. The observer reports empty and unavailable storage separately and
stops when it can no longer read the guarded character.
[Condition observations](engine-api.md#watch-one-characters-condition-records)

FieldBookmarks uses the shared player location query to save a Scene label
and three stored coordinates, then compare them with a later observation on
the same build and label. To stop a comparison after a detected change of
player or Scene, [bind the player selection](scene-actor-spatial.md#track-one-player-selection)
when you start measuring. [Player bookmarks](scene-actor-spatial.md#save-a-player-position-bookmark)

In either Sky game, [track selected inventory rows](engine-api.md#compare-party-stock-for-one-player-selection)
while the same field player stays selected. InventoryExport compares up to
64 items with the original sample. It includes changes to acquisition marks
even when counts return to their starting values.

FieldBookmarks can return the current Sky or Horizon player to a saved position in the same Scene after checking the selected slot and current coordinates. [Player bookmarks](scene-actor-spatial.md#save-a-player-position-bookmark)

PlayerNudge can turn the selected Horizon field Actor through a conditional
yaw and quaternion edit while preserving its position. Mods can retain a copy
of the original pair for exact restoration. [Turn the selected Actor](engine-api.md#turn-the-selected-horizon-field-actor)

Mods can subscribe to changes in the player's presence within a sphere in a
named Scene. FieldBookmarks uses saved positions as trigger centers.
[Watch a saved area](scene-actor-spatial.md#watch-a-saved-area)

ConditionJournal records changes to one selected Sky character's condition
array for offline replay. The timeline also reads ordered condition records
from archived Sky2 Details probe captures. [Recording commands](combat-observations.md#record-one-characters-conditions)

Sky2 research timelines can include the action stages, target candidates,
item evidence and coverage gaps from a matching Sora2-Details ledger.
[Replay a Details action research ledger](https://github.com/rebelshadowrm/FDKss/blob/v0.6.0-rc.1/docs/reference/combat-observations.md#replay-a-details-action-research-ledger)

Sky mods can watch spare stock for selected item IDs and receive copied counts
when inventory changes. QuartzNotebook prints the changed items.
Mods can also enumerate all nonzero stock. QuartzNotebook searches the
result by loaded item name or numeric ID.
[Inventory observation](engine-api.md#watch-selected-inventory-counts)

Sky mods can discover available native hook phases and subscribe through
callbacks whose return values are discarded. [Hook discovery and observation](engine-api.md#discover-and-observe-native-hooks)

VMProbe can inspect a command's copied arguments in logical call order.
Numeric values are decoded, and opaque words remain available.
Mods can subscribe to one implemented group and command ID. The runtime
filters unrelated calls before invoking the Lua callback.
Command-group objects list implemented IDs, including sparse slots, in one copy.
[Inspect VM arguments](engine-api.md#inspect-vm-command-arguments)

Sky Actor snapshots and property observers can request `rotation_xyzw` for a
copied quaternion in component order x, y, z, w. ActorAxes uses the property
to calculate the selected player's three local axes.

Sky mods can watch the equipped items and slot levels of a character.
QuartzNotebook prints the initial equipment and the slots that changed.
[Quartz loadout observation](engine-api.md#watch-a-characters-quartz-loadout)

Mods on both Nordics builds, both Daybreak builds and Horizon can inspect
the Scene containing the selected player and its ancestors in one copy.
[Selected character Scene path](scene-actor-spatial.md#find-the-scene-containing-the-selected-character)

Mods can now rank exact-class Actors by distance from the selected player
inside the same Scene. No name lookup is needed to identify the player.
[Find nearby Actors](scene-actor-spatial.md#find-actors-near-the-selected-player)

Sky mods can read loaded item stack sizes and equipment return limits by ID.
QuartzNotebook shows them next to spare stock.
[Item definitions](engine-api.md#inspect-item-stack-limits)

QuartzNotebook can display the loaded name beside each equipped Quartz.
Mods can request the same names with an item-definition query.
[Read loaded item names](engine-api.md#inspect-item-stack-limits)

Sky mods can read each character's Orbment lines and slot element restrictions.
QuartzNotebook displays these alongside equipped Quartz with `quartz_report(0, true)`.
[Read Orbment slot rules](engine-api.md#watch-a-characters-quartz-loadout)

Compare a single named Sky preset with a saved observation. The preview shows
the shortest modeled route that passes stock, return-capacity and install
checks, or identifies slot restrictions that prevent it.
[Compare Quartz presets](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/sky-loadouts.md#compose-a-quartz-preset)

Sky Lua mods can look up a Quartz's duplicate group and scope in the loaded
catalog. QuartzNotebook uses the catalog to list held items that pass a
slot's level and duplicate checks.
[Inspect spare Quartz](engine-api.md#watch-a-characters-quartz-loadout)

Mods on the six non-Sky builds can discover the Actor classes stored directly
in each Scene. CurrentSceneObserver lists the classes and counts for a
selected Scene index. [Scene class inventory](scene-inventory.md)

Native mods can subscribe to exact event names at startup. NativeClock asks
for the pre and post update observations, and the host installs a fresh
selection on reload. [Native event subscriptions](native-mods.md#subscribe-to-selected-events)

Mod authors can open a sealed Sky2 probe recording in the Details meter.
The exporter preserves encounter IDs and uses the pinned peer projector.
[Replay archived battles](https://github.com/rebelshadowrm/FDKss/blob/v0.6.0-rc.1/docs/reference/combat-observations.md#open-projected-battles-in-details)

Sky resource-history readers can page independently through copied setters.
On Sky2, ResourceJournal can stream those pages to a local Details recorder.
[Live resource capture](combat-observations.md)

QuartzNotebook can include character and element restrictions when listing
held Quartz for a slot. Mods can read each selected Quartz's element and
ordered character list from its loaded definition. [Inspect Quartz choices](engine-api.md#watch-a-characters-quartz-loadout)

Mods on the six non-Sky builds can browse a Scene by direct Actor slot.
Inventories, ungrouped trees and pages inspect up to 8,192 stored references
across the tree and up to 4,096 in each Scene. Full Actor copies still
require at most 4,096 across the tree.
CurrentSceneObserver displays a page of classes and positions and returns
the next slot. [Browse a Scene](scene-inventory.md)

Lua mods can decode bounded UTF-8 JSON, including exact signed integers and
explicit nulls. QuartzNotebook reads its own observations and CLI-generated
presets and compares them with a selected character.
[Compare named loadouts](engine-api.md#watch-a-characters-quartz-loadout)

NordicsParty can record both party members in one session. The offline
timeline keeps a separate health history for each member and preserves who
was under player control at each observation. [Record party health](combat-observations.md)

Native mods and engine adapters can declare fixed scalar signatures. Lua
mods can discover the parameter and return types before invoking the binding.
[Declare a signature](native-mods.md#declare-a-typed-bindings-signature)

Lua mods can publish versioned byte strings for other loaded mods to read.
PartyHealthView uses this interface to display the latest HP observed by
NordicsParty. [Share a snapshot](lua-api.md#share-the-latest-value-with-another-mod)

QuartzNotebook can compare an entire named preset with the selected
character's equipment and spare stock, including repeated items and missing
copies. [Preview preset stock](engine-api.md#watch-a-characters-quartz-loadout)

Sky mods can display their own text in the existing read-only game overlay.
QuartzNotebook uses it for a named preset's slot changes and stock shortfalls.
[Display a mod panel](lua-api.md#display-mod-text-in-the-sky-overlay)

Scene browsers can page directly through one exact Actor class in a selected
Scene. Matching Actors retain their direct slots. The continuation skips to
the next match. [Browse Actors by class](scene-inventory.md)

Sky Lua mods can subscribe to their own script-job completions and cancellations.
The packaged CompiledMath example uses the event to consume its result and
release it. [Script jobs](lua-api.md)

Sky Lua mods can suspend their own asset replacements, restore them and ask
which enabled mod supplies a logical asset. Changes take effect on subsequent
opens. [Asset selection](lua-api.md#choose-when-your-sky-mod-supplies-assets)

QuartzNotebook can explain whether each proposed Quartz passes the install
checks against the character's current slots. Both Sky SDKs expose the same
read-only query. [Check a preset](engine-api.md#check-a-proposed-quartz-installation)

Analysts can combine overlapping resource, roster and condition journals
from a saved runtime log in emission order, with raw rows and explicit
loss intervals. [Session timelines](combat-observations.md#replay-a-saved-session)

NordicsParty can show a stored position for either member by game ID. The
SDK copies the containing Scene, translation and quaternion alongside health.
[Read a party member](scene-actor-spatial.md)

Lua mods can subscribe while running and replace or remove handlers from
inside an event. CompiledMath registers and releases a result handler for
each sum submitted from its console. [Lua events](lua-api.md)

A Sky mod can check a held Actor selection with `actor:reference_status()`.
LifetimeProbe can select the current player and report changes in that
reference on later updates. [Actor references](engine-api.md)

Guarded Sky Actor references can report all containing Scene paths and direct
slot occurrences, including repeated membership. [Scene locations](engine-api.md#current-roots-and-scene-actors)

ObjectProbe can reopen an Actor from its Scene path and direct slot, with an
exact class and optional stored name. [Scene slot lookup](engine-api.md#current-roots-and-scene-actors)

Sky2's FieldMonsterSurvey uses guarded Scene Actor references to show the
current positions and authored settings of monsters in an area.
[Field monster setup](engine-api.md#inspect-a-field-monsters-authored-setup)

Sky mods can observe the battle activity flag, stored flags and roster count
with explicit gaps. BattleActivityJournal writes these observations to the log,
where the combat recorder can seal and replay them alongside roster samples.
[Battle activity](combat-observations.md#observe-battle-activity)

A native-only mod can publish versioned bytes directly for Lua mods and embedding applications. NativeClock exports an update-count sample with its callback thread ID. [Native snapshot publishers](native-mods.md#publish-a-snapshot-for-other-mods)

QuartzNotebook lists the spare Quartz in a selected slot's inventory view with names, counts and reasons for each projected installation result. [Browse spare Quartz](engine-api.md#browse-spare-quartz-for-one-slot)

ScriptRegistrations can inspect function arguments on one registration of a multiply loaded Sky program. [Select a script registration](lua-api.md)

ScriptRegistrations can preview a bounded pure function from a specific Sky registration even when multiple owners load the same program. [Selected program calculations](lua-api.md)

ScriptRegistrations can run and cancel a bounded pure VM job from a selected registration. QuartzNotebook can open a display-only panel for current equipment and saved comparisons. [Sky mod examples](engine-api.md)

CombatObservation can display observed activity, sampled resource movement and optional copied setter totals in the read-only Sky overlay. Recording continues when the panel closes. [Combat recorder](combat-observations.md#record-and-export-a-sampled-session)

VMProbe can observe one implemented Sky VM command through completion, with copied entry arguments and the result slot observed before result filters. [Observe VM completion](engine-api.md#inspect-vm-command-arguments)

Lua mods can keep a bounded history of one selected Sky VM command. Readers page through owned entries by sequence and receive the count of evicted entries. Stopping a history preserves its retained entries until the mod unloads. [Read VM completion history](engine-api.md#inspect-vm-command-arguments)

Any FDKss host can copy function and parameter declarations from an authored compiled script. CompiledMath browses the same program in the standalone host and in the game. [Browse compiled declarations](lua-api.md#restricted-script-execution)

Horizon Scene slot queries discover read-only integer HP and maximum HP for the selected field Actor. Mods can copy both values with the Actor pose and observe later samples through the same property interface. [Inspect an Actor by its direct Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

On the pinned Horizon build, PlayerNudge can compare and submit XYZ for the selected field Actor through the original controller, translation and refresh routines. The adapter supports the verified idle refresh and empty child-model branch. [Submit a selected Actor position](engine-api.md#submit-a-position-for-the-selected-horizon-field-actor)

A compiled plugin can copy another mod's versioned snapshot during its callbacks. The ClockSettings Lua example changes NativeClock's publication interval and restores the default on withdrawal. [Native snapshot readers](native-mods.md#read-another-mods-snapshot)

Details can replay sealed player-resource journals from Sky1, Sky2 and Horizon, and Sky setter journals. The window preserves the exact game/build and sampled changes. [Resource replay](https://github.com/rebelshadowrm/FDKss/blob/v0.6.0-rc.1/docs/reference/combat-observations.md#replay-sampled-resource-changes-in-sora2-details)

A Lua mod can keep an exact name and class query, discover its read-only properties, and copy selected values from the unique current match. CurrentSceneObserver uses it to inspect landmarks. [Named Actor properties](scene-actor-spatial.md#inspect-a-named-actors-properties)

FieldBookmarks measures from the selected player to a unique named waypoint in the same Scene. The lookup can find a landmark beyond the nearest 64 Actors of its class. [Named waypoints](scene-actor-spatial.md#locate-a-named-waypoint-from-the-player)

CurrentSceneObserver can watch selected properties of a named Actor. The owner-thread timer delivers an initial sample, changes, and a fresh baseline across map transitions. [Scene Actor queries](scene-actor-spatial.md)

Sky mods can withhold individual files from their replacement layer while continuing to supply their other assets. [Per-file asset selection](lua-api.md#choose-when-your-sky-mod-supplies-assets)

QuartzNotebook can follow the whole field inventory and report newly held, depleted and changed item counts. [Watch field inventory](engine-api.md#follow-field-inventory-changes)

Running Lua mods can send versioned binary messages to one another. PartyHealthView follows the NordicsParty journal through a subscription. [Mod messages](lua-api.md#send-ordered-messages-between-mods)

A compiled plugin can send versioned binary events to Lua and native subscribers. ClockSettings consumes NativeClock updates through this interface. [Native event senders](native-mods.md#send-messages-to-other-mods)

Named Actor queries can list their containing Scenes and use root-to-owner class paths to distinguish identical names across Scenes. [Select by Scene path](scene-actor-spatial.md#disambiguate-named-actors-by-their-containing-scenes)

Sky mods can combine exact stored name, Actor class and entity ID in one selection. A unique match returns a guarded reference for ordinary Actor methods and property access. [Sky Actor selectors](engine-api.md#current-roots-and-scene-actors)

The resource-summary command totals observed increases and decreases from one sealed recording, retaining unknown effects, baseline-only samples and explicit loss. [Resource reports](combat-observations.md#summarize-observed-resource-gains-and-losses)

Ctrl+F5 in QuartzNotebook captures current equipment under a fresh name and opens the saved comparison. [Save from the browser](engine-api.md#browse-saved-quartz-comparisons-in-game)

Native plugins can look up an optional host operation and its declared argument and result types before choosing to invoke it. [Discover host bindings](native-mods.md#discover-host-bindings-during-native-startup)

ScriptRegistrations can page through functions and their arity on a selected owner when several registrations share a script name. [Script inspection](lua-api.md)

ScriptRegistrations can read up to eight declared values from one checked registration copy. The page preserves each declaration index, metadata, raw VM word and decoded value. [Script inspection](lua-api.md#restricted-script-execution)

CompiledMath can browse authored program declarations and select a private VM job by index. [Compiled script inspection](lua-api.md#restricted-script-execution)

Scene Actor paging can include a pinned base type and its descendants, with each concrete class and original slot preserved. [Scene inventory](scene-inventory.md)

The shared Lua runtime encodes compact deterministic JSON, including explicitly empty arrays, for mod-owned files and inter-mod data. [Lua calls and values](lua-api.md#calls-and-values)

[Revisioned settings](lua-api.md#revisioned-mod-settings) use create-only
files. Each write counts all entries in the mod's Data directory, including
hidden staging files. Busy and full errors leave earlier revisions in place.
Mods still need a policy for conflicting edits and save identity.

Mods can observe the latest copied publication, including a value sent before the consumer started. [Lua snapshots](lua-api.md#share-the-latest-value-with-another-mod)

QuartzNotebook can transfer loadout bytes between mods and installed tools while keeping named files create-only. [Transfer Quartz loadouts](engine-api.md#transfer-quartz-loadouts-between-mods-and-tools)

CurrentSceneObserver can inspect properties at a direct Actor slot in a Scene path, with optional exact-name checking for duplicate or unnamed Actors. [Actor slot queries](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

ObjectProbe uses a shared Lua call to copy an Actor's position and quaternion from an exact Scene path and slot. Protected tests matched both adapters against independent reads on Sky2 and Horizon. [Copy a Scene slot pose](scene-actor-spatial.md#copy-a-scene-slot-pose-across-games)

ObjectProbe can follow a Scene slot on owner updates, report a missing match and cancel the subscription. Pass the owning Scene's slot count to interrupt the watch on a sampled mismatch. The next stable match starts a new comparison. [Observe a Scene slot pose](scene-actor-spatial.md#observe-a-scene-slot-pose)

The same Scene-slot property query now inspects guarded Sky Actors. ObjectProbe reads the selected Actor's schema, copies named fields and observes changes. [Inspect a Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

ObjectProbe can list bounded pages of direct Actor slots from a Scene path and reopen a locator through the property query. [List Scene slots](scene-actor-spatial.md#list-the-direct-slots-in-a-scene)

ObjectProbe can discover the current Scene paths and physical slot counts, then browse Actors without a preselected path or Actor name. [Discover Scene paths](scene-actor-spatial.md#discover-the-current-scene-paths)

ObjectProbe can subscribe to the portable hierarchy and slot counts. Each Scene identifier change or interrupted read gives the next stable callback a fresh baseline. [Observe Scene paths](scene-actor-spatial.md#discover-the-current-scene-paths)

The Nordics SDKs expose an exact Scene-slot read of owned enemy status, including current and stored base maximum HP. Both original HUD paths have offline replay coverage. [Read an enemy slot](scene-actor-spatial.md#list-the-direct-slots-in-a-scene)

PropertyTuner can prepare one HP, EP or CP edit from an exact guarded Scene slot. Commit rechecks the selected Actor and expected value. [Prepare a Scene-slot resource edit](engine-api.md#prepare-a-scene-slot-resource-edit)

PropertyTuner uses the same one-shot workflow to submit a conditional XYZ move for the selected Sky player. [Prepare a Scene-slot edit](engine-api.md#prepare-a-scene-slot-resource-edit)

CurrentSceneObserver can watch current and maximum health on Horizon through the same Lua calls used by the Nordics health adapter. Horizon preserves the original integer values. [Read current health](scene-actor-spatial.md#read-current-health)

Horizon uses the same `fdk.player_resources()` result as Sky for its selected field character. The copy includes exact stored HP, EP and CP pairs. CurrentSceneObserver displays them in `player_resource_report()`. [Read current health and resources](scene-actor-spatial.md#read-current-health)

Horizon can record those pairs through PlayerResourceJournal and the shared `fdk.observe_player_resources()` call. The recording includes fresh scopes and interruptions for deterministic replay. [Sample the selected player's resources](combat-observations.md#sample-the-selected-players-resources)

Both Daybreak builds expose the same resource API and recorder using independently verified status rows. Original-code replay and generated fixtures verify all three stored pairs. The live comparisons remain open. [Read current health and resources](scene-actor-spatial.md#read-current-health)

On Horizon and the two Daybreak builds, a selected Scene-slot property query can copy a character's pose and all six integer resources in one checked traversal. The schema marks them read-only and excludes other Actors. [Inspect an Actor by its direct Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

On both pinned Nordics builds, the same exact Scene-slot query copies the selected party character's float32 HP, effective maximum and pose. ObjectProbe uses the shared property schema to inspect these values. [Inspect an Actor by its direct Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

Horizon exposes a conditional CP assignment for the selected field character while turn battle is inactive. It uses the original setter's stored maximum and checks the selected row again after submission. [Conditional player resource edit](engine-api.md)

An exact Scene locator can guard a conditional resource edit on Sky and Horizon. The operation checks the slot, class and stored name before submitting the change. Horizon accepts CP for the selected field Actor. [Conditional player resource edit](engine-api.md)

PropertyTuner can discover and submit conditional edits through the same named Scene-slot query it uses to read values. [Inspect an Actor by its direct Scene slot](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

SelectedHealthJournal writes owned health samples for deterministic replay through the shared combat recorder. A protected Horizon recording preserved the original integer words and left combat attribution unknown. [Record selected-character health](combat-observations.md#record-selected-character-health)

Daybreak I, Daybreak II and Horizon mods can copy or observe the Battle Manager's turn-battle flag. CurrentSceneObserver follows the flag alongside selected health. [Observe the turn-battle flag](combat-observations.md#observe-the-turn-battle-flag)

TurnBattleJournal records flags by build for deterministic replay. The Horizon trial also recorded selected health. The timeline preserves journal order and gaps, with attribution left unknown. [Record turn battle](combat-observations.md#observe-the-turn-battle-flag)

Both Daybreak SDKs declare the same health read, observer and exact-slot HP properties for the selected Actor. Each build has original-code and fixture coverage for its own direct savedata row lookup and integer values. Daybreak I also checks the save lock. [Read current health](scene-actor-spatial.md#read-current-health)

Native mods can subscribe to the latest copied value from a Lua or native provider. NativeClock uses the subscription to receive its interval from ClockSettings. [Native snapshot subscriptions](native-mods.md#observe-another-mods-latest-snapshot)

Named Actor matches now include direct slots and Scene paths. A mod can inspect separate copies of Actors that share a name. [Actor slot queries](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)

QuartzNotebook can inspect spare counts and the stored acquisition mark together. [Inventory records](engine-api.md#read-inventory-counts-and-acquisition-marks)

CurrentSceneObserver can find Actor locators within a radius of supplied coordinates and rank them by stored distance. [Actor radius query](scene-actor-spatial.md#find-actors-in-a-stored-coordinate-radius)

The Sky2 offline toolkit can join monster settings to named Scene placements, retaining unresolved or ambiguous links and the original table fields. [Encounter placements](offline-assets.md#inspect-sky2-encounter-placements)

The [event index](offline-assets.md#find-event-functions-in-copied-scripts) finds scenario functions by ID or name in copied assets from all eight games. In Kyoto it can also find rows that share a raw array value.

The [local call search](offline-assets.md#find-local-calls-in-a-copied-program) finds candidate call offsets and immediate arguments inside a compiled program. Search by caller, callee or argument and compare results using the program hash.

The [event call search](offline-assets.md#find-events-that-call-a-local-function) finds every selected event row whose function contains a candidate call to the requested target. It lists other callers separately, including helpers in the same program.

Both searches can [show typed arguments](offline-assets.md#inspect-typed-arguments) in source order and match a signed integer, a packed float or both in the same call. The default JSON stays at version 1.
