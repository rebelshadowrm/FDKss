# Combat observations and recordings

## Subscribe to sampled battle windows

`fdk.combat_observation_capabilities()` reports the sources registered for the
current attachment. `activity` is `battle_activity` for the supported Sky
builds, `turn_battle` for Daybreak I, Daybreak II and Horizon, and `wave_battle`
for Kyoto. It is absent on attachments without an activity source, including
the standalone host. A registered source can still be unavailable in the
current game state.

```lua
local token = fdk.observe_combat('activity', 0.10, function(row)
    print(fdk.encode_json(row))
end)
-- At the end of the observation, call fdk.cancel_timer(token) if token exists.
```

An unsupported stream returns `nil, 'unsupported'`. Supply an interval from
0.01 to 60 seconds. The callback runs on the owner update and receives an owned
record with `kind='activity'`, its source `basis` and a one-based `sequence`
local to this subscription. `state` is `active`, `inactive`, `unavailable`, or
`interrupted`. Sky samples include `roster_count` and active Sky samples also
include `raw_flags`. Daybreak I, Daybreak II and Horizon observe turn battle only.
Kyoto observes the selected dispatch state of its WaveBattle manager.

A sampled inactive-to-active transition opens an `observed_start` window. An
active baseline opens an `initially_active` window when there was no immediately
preceding inactive sample. Changes while active retain the same `window_id`.
An inactive sample closes it with `observed_end`. An unavailable or interrupted
read closes it with `lost`. An active sample after that gets a new window ID.
Cancellation ends delivery and leaves any open window incomplete. Polling can
miss transitions between reads. Window IDs describe this subscription and may
repeat after reload. The activity records carry no battle outcome or action
attribution.

On the pinned Kyoto build, `fdk.wave_battle_snapshot()` returns an owned
`{active=boolean, atomic=false}` table when the manager has a stable dispatched
state. `fdk.observe_wave_battle(seconds, callback, on_interruption)` reports
changes with the same copied snapshot contract as the turn-battle observer.
The source follows the original applied state, so a queued start or exit is
reflected after the manager dispatches it. It describes the WaveBattle phase.
Other battle modes and fresh protected Kyoto transitions remain unverified.

## Observe selected-character resources

Use the `resources` stream with the same subscription and cancellation API.

```lua
local token = fdk.observe_combat('resources', 0.10, function(row)
    local hp = row.values and row.values.hp
    if hp and hp.delta ~= nil then print('Observed HP change', hp.delta) end
end)
```

| Profile | Source | Copied values |
| --- | --- | --- |
| Sky 1st, Sky 2nd, Daybreak I, Daybreak II and Horizon | `player_resources` | Integer HP, EP and CP pairs |
| Ys X and Proud Nordics | `controlled_party_member` | Float32 HP pair and game party ID |
| Kyoto | `player_health` | Integer HP pair |
| Standalone host | `unsupported` | No resource stream |

The `resources` capability identifies the source registered in the current
attachment. A present row includes `subject='selected_character'`, a local
`scope`, and `values` with a `current` and `maximum` for each supported resource.
`delta` is current minus the preceding sample in the same scope. A first sample
or a new scope omits `delta`. Positive and negative values are net stored
changes between reads. Missing selections, scene transitions and interrupted
reads break the comparison. Other rows carry only stream metadata and `state`.
On Nordics, a changed party ID, party row or copied Scene/selection descriptor
starts a new scope. Reuse of a selection entirely between samples can go unseen.
Kyoto copies the current and maximum HP from the field player's selected
Actor. `fdk.player_resources()` returns `hp` and `max_hp` on that profile.
Its observer starts a new scope on a detected selection or Scene-load change.
The original read and selection paths and installed generated recordings have
been checked. A protected live Kyoto baseline remains open.

`party_id` identifies the observed subject on Nordics. The API leaves action,
source, recipient, damage, healing and encounter attribution unknown. Activity
and resources are independently sampled and have independent sequences.

## Observe either Nordics party member's HP

On the pinned Nordics builds, the runtime reports `party_resources='party_member'`
when the subscription is available. Pass party ID `1` or `2` as the fourth argument.
Each subscription follows that member through a change of player control.

```lua
if fdk.combat_observation_capabilities().party_resources then
    local token = fdk.observe_combat('party_resources', 0.10, function(row)
        if row.state == 'present' then
            print(row.party_id, row.values.hp.current, row.values.hp.maximum, row.controlled)
        end
    end, 2)
    -- Call fdk.cancel_timer(token) when this subscription is no longer needed.
end
```

Each row carries its `party_id` and subscription-local sequence. Present rows
include `subject='party_member'`, `controlled`, `scope` and the copied HP pair.
An absent member delivers `unavailable`. An inconsistent read delivers
`interrupted`. Recovery, member-row changes and observed Scene loads start a
new scope with an HP baseline. A load completion starts a new scope even when
the stored path is unchanged. The two subscriptions are sampled separately.
Changes in HP describe the observed values between reads. Use separate IDs to
monitor both members and cancel each timer independently.

In protected Adamas fields, both subscriptions matched independent current
and maximum HP reads on each Nordics build. The controlled member was ID 1
at 157/157 HP, and ID 2 was at 73/73 HP. The fixtures cover control and
same-path reload transitions.

## Record and export a sampled session

Enable the [CombatObservation example](../../examples/Mods/CombatObservation/Scripts/main.lua)
by adding `enabled.txt` under its installed `bin/Mods/CombatObservation` folder.
From its Lua console, call `start_combat_log()` and then
`combat_window_meter()` to see the current or most recent observed activity
window. Use `combat_resource_meter()` for totals across the current resource
scope. After
`stop_combat_log()`, call `export_combat_log('field.json')` to write the capture
in that mod's `Data` folder. Existing files are preserved. Starting again after
a stop replaces the in-memory capture. Export before reloading the mod.

The example subscribes to whichever streams are available. The meter totals
net increases and decreases per resource from same-scope comparisons. It
resets when the scope changes or the selection disappears. A baseline reports
zero comparisons and omits gain and loss totals. The export contains the latest
96 rows in observed delivery order, `dropped_records` for the number evicted,
source capabilities and the exact attached build hash when available. `order`
is the combined delivery sequence, while each record keeps its own stream
`sequence`. A stopped capture may end inside an activity window. The export is
deterministic for the same captured data and contains no raw pointers.

The window meter tracks the latest selected-character scope inside that window.
Its first resource sample establishes a baseline. Selection changes and
unavailable resource samples reset that baseline. Closing observations freeze
the last scope with `observed_end` or `lost`. A stop while active freezes it
with `capture_stopped`. The meter reports `unsupported` when the game lacks
an activity stream. It totals sampled resource movement in delivery order and
does not identify damage sources or healing causes.

On Sky, start with `start_combat_log(false, true)` to include copied setter
effects in the window meter. `setter_effects` groups the window's deliveries by
resource and counts copied changes, unchanged values, unavailable readbacks
and callback-local target states. Gain and loss totals appear after the first
valid readback. Keep these totals separate from the sampled resource totals
because both streams can describe the same resource change.

On the pinned Sky builds, call `show_combat_meter()` from the example's Lua
console to open its read-only overlay. The panel shows the current or most
recent observed activity window and its latest resource scope. Before the
first window, it shows the selected-character scope. Sampled gains and losses
appear after a comparison. An opt-in setter capture adds its copied totals in
a separate section. The panel updates when the displayed values change and
keeps the stopped capture visible. Use `hide_combat_meter()` to close it. You
can close the panel or select another mod's panel while recording continues.
Attachments without the Sky overlay return `false, 'unsupported'`.

On Nordics or Proud Nordics, `start_combat_log(false, false, 2)` records HP for
party ID 2 across changes in player control. Supply `1` for the other member.
Use `start_combat_log(true, false, 2)` to also write a complete journal. The
meter shows the fixed ID, current HP and control state while the member is
present. An unavailable or interrupted sample resets the meter's HP baseline.

Fixed-member captures use version 3. The source header declares
`resources='party_member'` and the requested `party_id`. Every resource row
keeps that ID. Present rows include `subject='party_member'`, `controlled` and
the HP pair. The compact replay, sealed journal and scope summary commands
accept this format and verify that each row matches the requested member.
Protected sessions on both Nordics builds exported and independently verified
separate captures for IDs 1 and 2. Both compact and sealed replay matched the
original HP reads. A generated 111-row session checked the 96-row compact tail
and complete journal across a same-path reload and a missing-member interval.

Use `start_combat_log(true, false, 'both')` on either Nordics build to record
both fixed members in one journal and compact export. The meter reports
`state='party_members'` and a `members` array in party ID order. Each member
has its own HP baseline, scope, comparison totals and control state. An
unavailable member resets only that member's baseline.

Paired captures use version 4 with `resources='party_member'` and
`party_ids=[1,2]` in `sources`. Each row retains its member's ID and sequence.
`order` is the combined delivery order. The replay and scope summary verify
the two sequences independently and report stream counts for `resources:1`
and `resources:2`. The scope summary also accounts for compact evictions per
member. The two observers sample independently on the owner update.
Two protected captures on each pinned Nordics build matched independent
current HP, maximum HP and control-state reads for both members. Each
capture's compact and sealed replay retained both baseline rows. Changes
during a control switch, a same-path reload and a missing-member interval
were verified with generated data.

The installed example has a protected Horizon field baseline. Two captures
matched independently read HP, EP and CP pairs and the inactive turn-battle
flag across advancing owner updates. The trial verified cancellation and save
and preference restoration. Natural battle transitions and attributed actions
remain open on Horizon. The protected Sky2 trial also matched inactive battle
activity, an empty roster and all three selected-character resource pairs.
Its original slots, code ranges and imports matched after detach. On both
Nordics builds, two protected captures matched
the independently read selected party ID and exact HP words. Those builds
returned `unsupported` for the activity stream. All four trials produced
byte-identical replays from their repeated exports.

## Replay a CombatObservation export

```powershell
python tools/combat_observations.py log-replay field.json field-replay.jsonl
```

The command validates the source capabilities, retained order, stream sequences,
window boundaries and resource deltas where both samples are still present. It
creates a JSON Lines file with an input SHA-256 and a window summary in the first
line, followed by the retained records. A window with an evicted opening has
`opening='evicted'` and no open order. A window still active at the end of the
capture has `closing='capture_stopped'`. The replay preserves the build hash as
recorded metadata. A structurally valid recording establishes neither a fresh
game observation nor an attributed encounter outcome.

## Record a longer session in FDKss.log

Call `start_combat_log(true)` to mirror every delivered observation to
`FDKss.log` until `stop_combat_log()` or normal mod shutdown. The regular
`export_combat_log()` file still keeps the latest 96 rows. Replay the complete
journal by its one-based start number in that log file.

```powershell
python tools/combat_observations.py journal-replay FDKss.log fight.jsonl --journal-number 1
```

The command streams the records in delivery order and seals the output with
their count and SHA-256. It checks the stop row and rejects sequence gaps or
a change of attachment before publishing the replay. An activity window still
open at the stop is identified in the footer. Keep the game log private and
retain it until the replay is written.

Run `python tools/combat_observations.py verify-journal fight.jsonl` to verify
a saved journal replay. It checks the complete seal, counts each stream and
reports the open window if present. The build hash remains recorded metadata.

## Summarize resource scopes after a session

```powershell
python tools/combat_observations.py observation-summary fight.jsonl fight-scopes.jsonl
python tools/combat_observations.py observation-summary field.json field-scopes.jsonl --compact
```

The summary writes one row for each recorded selected-character or fixed-member scope. Each
row includes its first and last delivery order, party ID when available, and
the first and last resource values and maxima. The increase and decrease
totals sum verified comparisons within that scope. A one-sample scope has
zero comparisons and null totals. When eviction removed the sample preceding
the first retained delta, `preceding_sample_missing` is true and the summary
omits that delta from the totals.

The final coverage row includes the source digest, stream counts, unavailable
resource samples by state, and any open activity window. For compact exports
it also reports the number of evicted records. Scope IDs belong to the
individual session. These are observed resource movements with no action or
encounter attribution. The tool verifies the input before publishing a new
summary and preserves existing files.

## Summarize resource comparisons within observed activity windows

```powershell
python tools/combat_observations.py observation-window-summary fight.jsonl fight-windows.jsonl
python tools/combat_observations.py observation-window-summary field.json field-windows.jsonl --compact
```

The report groups consecutive selected-character samples by activity window and
resource scope. Each window's `resource_scope` rows precede its `activity_window`
row. A comparison contributes only when both retained samples belong to the
same scope and follow a retained active sample in the same window. The first
sample of a scope in a window reports `preceding_comparison_excluded` if it
carries a delta whose earlier sample was outside the window or evicted.

Each window row records the first and last retained active sample, the opening
and closing observations, and gaps in resource delivery. A compact window with
only a retained closing row has zero active samples and no resource scope rows.
An unfinished window has `closing='capture_stopped'`. The final coverage row
records the input digest and available streams. A recording without activity
observations produces zero windows. Setter observations remain in the input
stream counts. These totals describe sampled delivery order. The exact time of
an encounter transition and the cause of a resource change remain unknown.

Include `--setter-effects` to total the copied Sky setter stream in a
version 2 window report.

```powershell
python tools/combat_observations.py observation-window-summary fight.jsonl fight-effects.jsonl --setter-effects
```

Each window's `setter_effects` totals HP, EP and CP deliveries by resource.
Only copied deltas contribute to the increase and decrease totals. Unchanged
readbacks, unavailable readbacks and callback-local target lookup states have
their own counts. A resource with zero copied readbacks has null change totals.
The coverage row's `setter_effects_without_retained_activity` includes deliveries
before a retained active sample or after a window closes or is lost. This also
covers compact exports that evicted the active samples. Setter totals and
sampled comparisons can overlap. Rosters describe individual callbacks, so
persistent combatant identity, action identity and damage or healing cause
remain unknown.

The version 2 coverage row includes `stream_retention` for every declared
stream. `retained` counts its rows in the input. `evicted` counts earlier
deliveries when the retained sequences and total eviction count determine
that number. It is null when multiple streams have no retained rows and
share unknown evictions. A sealed full journal reports zero evictions.
Compact exports with contradictory stream sequences are rejected.

## Observe native resource setters on Sky

On a pinned Sky attachment with an active setter hook,
`fdk.combat_observation_capabilities().resource_changes` reports
`'status.resource_change'`. Subscribe to owned post-call records with
`fdk.on_combat_resource_change` and remove the subscription with `fdk.off`.

```lua
local token = fdk.on_combat_resource_change(function(row)
    if row.state == 'copied' and row.target.state == 'unique' then
        print(row.sequence, row.resource, row.delta, row.target.index)
    end
end)
-- When done, call fdk.off(token) if a token was returned.
```

An unavailable hook returns `nil, 'unsupported'`. A `resource_change` record
contains the resource, `set` or `add` operation, requested amount, and copied
`before` and `maximum` values. Successful readback adds `after`,
`after_maximum` and `delta`. A failed readback reports `state='unavailable'`
and its `copy_error` when supplied. Every delivery has a subscription-local
sequence. The callback runs on the engine update owner during the hook and
should keep its work bounded.

`target.state` describes the roster lookup made during that callback.
`unique` includes a zero-based `index`, `roster_count` and `matches`.
`unlisted` and `ambiguous` include counts only. `absent` and `unavailable`
also carry the state alone. Keep the record as a copied observation. The
slot can refer to a different receiver on a later callback. Source, action,
damage classification and encounter identity require further evidence.
Hook bypasses include foreign-thread, nested and explicit SDK native calls.

When `resource_target_status` reports `'roster_status_word'`, pass `true` as
the second argument to `fdk.on_combat_resource_change`. A successful unique
match also copies the unsigned 32-bit `target.status_word`. The hook checks
that the status header is stable across the setter, and the roster lookup
checks the receiver and copied status during the post callback. Other target
states omit the word. The raw word's meaning depends on game-specific
evidence. An individual receiver's identity can change across callbacks.

```lua
local capabilities = fdk.combat_observation_capabilities()
if capabilities.resource_target_status then
    local token = fdk.on_combat_resource_change(function(row)
        if row.target.status_word ~= nil then
            print(row.sequence, row.target.index, row.target.status_word)
        end
    end, true)
    if token then fdk.on('stop', function() fdk.off(token) end) end
end
```

A protected Sky2 idle trial verified two subscriptions on advancing updates,
zero delivered setter events during the observed intervals and cancellation.
The sampled activity and resource values agreed with independent reads before
and after both intervals. Generated setter deliveries exercise unique, absent,
ambiguous and unavailable roster results and cover the opt-in status word.
An attributed live battle remains open.

### Record setter observations with sampled streams

Use `start_combat_log(false, true)` for a compact capture with setter rows or
`start_combat_log(true, true)` to also keep the complete stopped journal. The
second argument requests the setter source and returns
`false, 'resource changes unsupported'` when the hook is unavailable. Stop and
export through the same recorder commands. The exported version 2 adds
`sources.resource_change`. Its setter rows share delivery order with sampled
activity and selected resources and retain their own sequence numbers.
`log-replay`, `journal-replay` and `verify-journal` validate the new rows.
`observation-summary` counts them in coverage and computes totals from the
sampled resource stream. Ordinary `start_combat_log()` calls keep version 1.

Use `start_combat_log(true, true, nil, true)` to also record the target status
word. Pass `false` as the first argument for a compact-only capture. This
opt-in capture uses version 5 and declares
`sources.resource_target_status='roster_status_word'`. The replay tools
preserve the word on unique targets and validate it in compact and sealed
captures. Existing capture commands still produce their prior formats.

### Read a setter target report

```powershell
python tools/combat_observations.py observation-target-report fight.jsonl fight-targets.jsonl
python tools/combat_observations.py observation-target-report field.json field-targets.jsonl --compact
```

The report takes a version 5 capture and writes one row per retained setter
delivery, in original order. It preserves the original setter and target
fields and adds `party_label`. For the pinned Sky2 build, four independently
corroborated status words can supply a party name and status table key. Other
words, builds and target states produce a null label. The label describes the
copied word in that callback. Source, action and persistent combatant identity
remain unknown.

The coverage row records the input digest, retained and evicted stream counts,
target states and number of labelled deliveries. A malformed capture or failed
seal prevents output publication.

### Setter history and journal

Enable the ResourceJournal example on a Sky build that exposes the
`status.resource_change` hook. The mod writes JSON rows to its own entries in
FDKss.log. Each row describes an owner-thread native HP, EP or CP setter call.
Post-copy failures keep the request and before values and leave both after
values null. Target identity, source, ability and encounter remain unknown.

Use the Lua SDK from mod initialization to consume the same stream:

```lua
local history = fdk.resource_change_history(128)
local cursor = 0
fdk.every(0.25, function()
    local batch = history.read(cursor)
    if batch.missed > 0 then print("Lost observations", batch.missed) end
    for _, event in ipairs(batch.entries) do
        print(event.sequence, event.resource, event.before, event.after)
    end
    cursor = batch.sequence
end)
fdk.on("stop", history.stop)
```

Choose a capacity from 1 through 1024. Each read returns owned copies. Its
cursor belongs to this recording and resets on reload. Sequence orders
callbacks. For a bounded page use `history.read(cursor, limit)` with a
limit of 0 through 1024. Resume with `batch.sequence`. The page's
`batch.latest` identifies the newest delivered event at read time. Callback
timestamps use wall-clock seconds. Missed counts measure ring eviction.
The native hook separately counts bypassed calls, including
foreign-thread and nested calls. The status header word has no verified
combatant identity.

Pass `true` as the second argument to `fdk.resource_change_history` to
look up the setter's receiver in the current battle roster. ResourceJournal
enables the lookup when the binding is available. A mod can also call
`fdk.resource_battle_membership()` directly during a successfully copied
post callback. It checks the reciprocal roster links and compares the receiver
address and copied status words within that callback. The lookup expires on
return. It can examine up to 70 entries per event.

The recording distinguishes `absent` (no roster), `unlisted` (no matching
entry), `unique`, `ambiguous`, and `unavailable` (the copy or validation
failed). Only a unique match supplies a zero-based `roster_index`. A later
event with the same index may concern a different character. Source, action,
target name, team and encounter outcome require separate evidence.

## Replay a saved session

To see concurrent journals together, select their one-based runs from the
same saved FDKss.log. For example, this command combines player-resource
samples, battle rosters and native setter observations.

```sh
python tools/combat_observations.py session-timeline FDKss.log field-timeline.jsonl --session field-01 --player-samples 1 --battle-roster 1 --journal-number 1
```

The version 1 `fdkss.combat-session-timeline` includes the log SHA-256,
exact build and selected runs. Each row carries its original log line,
journal ordinal, raw data and projected values. Setter loss intervals and
unavailable samples remain visible. Rows follow the order the mods wrote
them. Buffered observations can describe earlier engine events. Each journal
must finish, share the build and attachment interval, and overlap the other
selected runs. Overlap alone leaves combat attribution unknown.

```sh
python tools/combat_observations.py record FDKss.log field.jsonl --journal-number 1 --session field-01
python tools/combat_observations.py replay field.jsonl resource-rows.jsonl
```

Select a completed mod run by its one-based start marker. The converter
checks the build, sequence continuity, explicit loss intervals, post-copy
values and matching stop record. Each version 1 recording contains a session
header, sequenced raw JSON objects, and a count and digest footer. A missing
footer or broken sequence fails replay. Each command writes a new file.

For an existing Sky2 Details research probe JSONL, omit `--journal-number`.
Replay produces the original observation objects in source order for the
existing Details projector. Use the original trace filename where the
projector derives encounter identity from it. Importing existing evidence
preserves its original attribution and coverage.

<a id="observe-horizons-turn-battle-flag"></a>

### Observe the turn-battle flag

On a pinned Daybreak I, Daybreak II or Horizon build, check `fdk.binding_kind('engine.turn_battle')`
for `typed`. `fdk.turn_battle_snapshot()` copies the flag used by the original
turn-battle start, end and dispatch routines. A present snapshot has `active`
and `atomic=false`. A missing Battle Manager yields `nil`. A changing or
unverified read raises an error. Field combat can occur while `active` is false.
The two Daybreak layouts were tested separately using their original manager
initialization, start, end and mode selection instructions. Their profiles and
journal formats have fixture coverage. A protected idle comparison is accepted
on Horizon. Daybreak live comparisons and active transitions remain open.

```lua
local observer = fdk.observe_turn_battle(0.10, function(current, previous, initial)
    if current then print('Turn battle active', current.active, initial) end
end, function(reason)
    print('Turn battle sample interrupted', reason)
end)
fdk.on('stop', function() fdk.cancel_timer(observer) end)
```

The observer copies on owner updates and delivers an initial sample and later
changes. After an interrupted interval the next stable sample starts a fresh
baseline. Samples can miss transitions between updates. CurrentSceneObserver
can follow the flag alongside selected health. Attack attribution, encounter
identity and outcomes remain unknown.

Enable TurnBattleJournal alongside SelectedHealthJournal to record both streams.
Stop both journals before sealing the log. The recorder retains the turn-battle
flag, absence and interruption intervals in their own rows. The session timeline
merges the two runs in log order and leaves encounter and action attribution
unknown.

```sh
python tools/combat_observations.py record FDKss.log turn.jsonl --session horizon-field --turn-battle 1
python tools/combat_observations.py replay turn.jsonl turn-rows.jsonl
python tools/combat_observations.py session-timeline FDKss.log horizon-timeline.jsonl --session horizon-field --turn-battle 1 --selected-health 1
```

### Record selected-character health

Enable SelectedHealthJournal on the pinned Horizon, Nordics or Proud Nordics
build. It samples current and maximum HP through the Lua observer and writes
an ordered journal to FDKss.log. Call `stop_selected_health_journal()` or
unload the mod to finish a run. Use the one-based run number to record it.

```sh
python tools/combat_observations.py record FDKss.log health.jsonl --session field-01 --selected-health 1
python tools/combat_observations.py timeline health.jsonl health-timeline.jsonl
```

The recording retains the exact little-endian health words. Horizon uses
signed integer storage. The two Nordics builds use float32. Timeline rows
have `kind=selected_health_sample` with the decoded numbers and the original
words. Absent and interrupted samples retain their state with null values.
The first stable sample after an interruption begins a new comparison.
Source, target, action and encounter attribution remain unknown.
Daybreak I and II integer recordings have generated coverage and use the same
sealed format. Its live journal acceptance is pending.

### Open projected battles in Details

For an archived Sky2 probe session, `details-battles` runs the pinned
Sora2-Details battle projector against the sealed recording and writes a
Details replay file containing every projected encounter in trace order.

```powershell
python tools/combat_observations.py record original-probe.jsonl campaign.jsonl --session campaign
python tools/combat_observations.py details-battles campaign.jsonl campaign-replay.json --peer C:/path/to/Sora2-Details
```

Set `SORA2_DETAILS_RESEARCH_REPLAY` to the absolute path of the resulting
JSON before starting Details. Each encounter is the upstream projector's
complete document. New recordings preserve the original probe filename, which
Details uses to derive encounter IDs. For older recordings, supply that
filename with `--trace-name`. The command checks the complete recording and
six projector sources before projection. Its output lists encounter IDs,
event counts and file hashes. The projector uses its ordinary offline
battle boundaries, raw observations and partial-coverage rules. A recording
without a recognized battle yields an empty replay array.

### Offline meter reset regression

The opt-in regression runs labeled generated probe logs through the six pinned
Details bridge modules, FDKss replay ordering, and the actual Details
`EncounterReplay.Load` / `EncounterProjection.Rows` consumers. It copies three
current Details Core sources and its license into an isolated test workspace,
records their SHA-256 values, and builds them with .NET 9. It neither changes the
Details checkout nor starts its desktop app or any game/capture process.

```powershell
$env:FDKSS_DETAILS_ROOT = 'C:/path/to/Sora2-Details'
$env:FDKSS_DETAILS_METER_WORKSPACE = 'C:/new/offline-meter-check'
python tests/details_meter_reset_tests.py
```

The workspace must be new; omit it to use temporary test storage. Without an
explicit Details root, the CTest group skips this external-consumer integration.
The bridge pins must match `tools/peer_resources.json`. The current C# consumer
sources are copied without changes and identified by their recorded hashes;
their tests do not imply a future Details revision passed.

The initial three synthetic cases check explicit outcomes across all six meter modes:

- Consecutive fights reuse the same enemy name, status ID and pointer. Each
  BattleInit snapshot starts at zero. Final player damage is 18 then 28, enemy
  damage/player damage taken is 4 then 9, and healing is 3 then 2. Encounter IDs
  remain distinct; the second fight does not inherit the first fight's totals.
- One fight alternates Synthetic Wolf and Synthetic Moth targets. It stays one
  window with player damage 36 (19 Wolf, 17 Moth), incoming damage 12 and healing 5.
- Field-only attack/HP observations without battle boundaries produce no
  Command Battle replay or meter window under the ordinary bridge settings.

A fourth focused case interrupts capture with an unmatched attack candidate,
then opens another fight using the same receiver. The first window remains
Interrupted and incomplete; the second starts at zero. Only measured damage
is counted (11 then 7). The pending candidate amount 99 is excluded, while an
unattributed HP loss of 9 remains separate from damage. This regression covers
missing-end uncertainty; it does not turn interrupted captures into completed fights.

To run only this case against a new workspace without rerunning the initial cases:

```powershell
python tests/details_meter_reset_tests.py DetailsMeterResetTests.test_interrupted_capture_does_not_carry_pending_attack_into_next_fight
```

Archived checks can compare the same actual meter consumer with a preserved
effect-summary report by encounter ID and order. Such a match verifies agreement
with that prior projection, not complete gameplay totals. Preserve unknown
outcomes, capture issues, and any meter modes lacking an independent reference.
For another game's compact observation export, use its supported replay and
resource/window reports. An idle single baseline has no observed delta or battle
boundary. Do not relabel that export as a sealed Sky2 probe or a Command Battle.

These cases are generated fixtures, not archived gameplay or a proof of complete
live capture. They exercise meter data and replay boundaries; desktop selection,
the player's tactical switch, and game visuals remain separate. A future manual
gameplay check would use the ordinary in-game tactical switch on a throwaway
test save and retain a game-only screenshot of each resulting battle/meter state.
That manual check is **not run** by this regression.

### Summarize projected damage and healing from an archive

```powershell
python tools/combat_observations.py details-effects campaign.jsonl effects.jsonl --peer C:/path/to/Sora2-Details
```

This reference damage report runs the same pinned projector against a sealed
Sky2 recording. It emits a provenance header followed by one JSON line per
projected encounter. Each line contains the effect rows, per-actor damage
dealt and taken, healing received, and totals for unknown sources or targets.
Actor numbers are local to the encounter. The report replaces pointer-backed
peer IDs and retains optional actor labels for display.

An amount enters the report when the projected HP setter-entry row supplies
before, after, and a matching effective amount. Damage credits an actor when an
earlier action observation links the same source and target. Healing with an
unknown source is counted for its target. Unattributed HP loss stays separate
from damage. An optional resolved damage amount preserves the distinction
between the hit total and effective HP change. The report retains unmeasured
event counts and the producer's coverage and outcome fields. The verified
archived cases have partial coverage. The output has archive-replay scope and
leaves natural live action attribution open.

Pass `--actions` to write a version 2 report with an `actions` array for each
encounter. Every row gives the anchor's `action_sequence`, encounter-local
`source_id` and `target_id`, linked `effect_sequences` and summed
`effective_damage`. An action can link several measured HP changes. The rows
include only earlier anchors with the same source and target as their measured
effects. `unlinked_action_observations` counts valid anchors that contributed
no verified effects. The encounter's existing effect rows, actor totals and
completeness flag are preserved. The default still writes version 1.

## Read a shared resource timeline

```sh
python tools/combat_observations.py timeline field.jsonl field-timeline.jsonl
```

The version 1 timeline preserves each raw record, its source order, the session
and exact build. A `resource_write` row separates the request, before and after
values, observed delta and evidence kind. Original setter post events can have
an observed delta. A Details `HpSet` entry supplies the request and before
value. An `AgateHp` watchpoint supplies observed before and after values.
Unreadable probe values remain raw observations. Ring loss remains an explicit
gap. Source, target, action and encounter are null until separately established.
Callback-local roster indices stay with the individual observation. The export
validates the input footer before publishing and seals its own record count
and SHA-256 digest.

### Summarize observed resource gains and losses

Run `python tools/combat_observations.py resource-summary field.jsonl summary.json`
on a sealed Sky setter or selected-player journal, a Nordics party journal, or
a Sky2 Details probe recording. The result identifies the game, build, session,
adapter and verified recording footer. Each row totals observed increases and
decreases for its measurement source and resource. A sampled player subject is
a selection scope. A Nordics party subject is a game member ID. Setter totals
can include multiple unidentified receivers.

A baseline supplies no delta. Amounts are null when there is no comparable
pair, and zero when comparisons showed no movement in that direction.
Interruptions and reported ring losses remain visible. Setter-entry requests
without a post value count as unmeasured. Sample totals cover changes between
comparable observations. They provide no attacker, ability or encounter credit.

## Sample the selected player's resources

Enable the PlayerResourceJournal example to record the initial HP, EP and CP
values, their maxima, changes and interruptions on the two Sky adapters
and Horizon. Both Daybreak builds have original-code and fixture coverage for the
same resource copy and journal format.
The example uses `fdk.observe_player_resources(seconds, callback)`. The
callback receives the current copy, its previous delivered copy, and a
boolean for the first delivery. Cancel with `fdk.cancel_timer(token)`.
The observer starts a new numbered scope after an observed player or Scene
change, an unavailable sample or a failed read. Horizon and both Daybreak builds
check the current Scene name and observed load sequence around a copy of
the resource row and its selected Actor slot. Daybreak I checks the idle
save lock when reading its first matching status row. The scope resets when
the sampled selection changes.
Scope numbers describe continuity between observed samples. Changes that
occur and revert between samples can be missed.

```sh
python tools/combat_observations.py record FDKss.log player.jsonl --session field-test --player-samples 1
python tools/combat_observations.py timeline player.jsonl player-timeline.jsonl
```

Timeline rows use `player_resource_sample`. A changed resource gives the
two sampled endpoints. The action, individual writes, combatants and exact
time of a change remain unknown.

### Replay sampled resource changes in Sora2-Details

```sh
python tools/combat_observations.py details-replay player.jsonl field.partial.json
```

Both pinned Sky builds, both Daybreak builds and Horizon use the same
sampled-resource window format. Open the partial replay with a Details build
that supports encounter schema 3. The pinned reader test checks both Daybreak
fixtures across a missing read and a new player scope.
The timeline shows changes between successive samples in the same observed
scope, including changes to a maximum. A temporary resource edit and its
restoration produce separate rows. Missing reads and selection changes
break the comparison. The export references the original recording digest.
Resource rows have no action, damage or healing amount and contribute zero
to the damage meter. The recording window has an unknown encounter outcome.

On the two Nordics builds, the same `details-replay` command accepts sealed
two-member party HP journals. It compares each member with the prior sample
for that member within the same scene and stored party identity. A missing
sample clears that member's baseline. A scene change clears both baselines.
Details schema 3 takes integer HP and maximums. A change with a fractional
or out-of-range endpoint is counted in the replay's issues and kept at full
precision in the original journal and timeline export. The file relay keeps
the recorded party ID and leaves combat attribution unavailable.

For Kyoto, use the [timed HP replay check](structured-gameplay-qa.md#replay-timestamped-kyoto-hp-samples)
with the sealed CombatObservation journal and an independently recorded
timestamp receipt. A journal by itself can be audited for sample order.

### Replay Sky setter observations in Sora2-Details

Use the same `details-replay` command with a recording made with
`--journal-number`. Each retained setter call has its original journal sequence,
timestamp, resource, operation, signed request, before value and maximum.
The timeline shows the copied result when available and labels a failed post-write
read. The replay lists each dropped sequence interval. The shared “Unidentified
receiver” label conveys no relationship between calls. The sealed recording
retains callback-local roster evidence and its digest links the replay to it.

Current ResourceJournal start markers carry a timestamp, so a session with zero
writes can open as an empty window. For older recordings, the first timed setter
dates the window. An empty older recording has no time from which to date it.

To replay a sealed Sky setter or a supported player journal through a
fixture-enabled Details capture receiver, export its version 2 message stream.

```sh
python tools/combat_observations.py details-messages setters.jsonl messages.jsonl
```

The first line is a fixture hello carrying the executable hash from the recording. The remaining lines carry a labeled
observation window, the original setter sequences or sampled player changes,
and any reported gaps. An unavailable player sample interrupts the comparison.
The window ID matches the corresponding partial replay. Send the lines in file
order on one local connection to a Details receiver that supports protocol 2.

Resource-window replays and capture messages carry the game, executable
SHA-256, adapter and session in `observationIdentity`. The Details receiver
checks the executable against its hello and records the accepted pipe origin
with the stored window. A file export keeps the recording's identity without
assigning a transport origin.

The Horizon protected CP recording was replayed through the Details fixture
receiver and its persisted window matched the schema 3 file replay. Both CP
endpoints and the exact Horizon build were retained. All six damage-meter
projections were empty. Live pipe capture remains scoped to pinned Sky2.

## Stream player samples into Details

To stream player samples as they arrive, enable PlayerResourceJournal in the
pinned Sky2 stage and start a local protocol 2 Details capture receiver. Read
the PID, process creation FILETIME and staged DLL SHA-256 from the current
runtime identity. Run the bridge on the game machine.

```powershell
python tools/details_live_resources.py --pid $gamePid --creation-filetime $creationFiletime --stage-sha256 $dllSha256 --seconds 60
```

The default pipe is `sora2-details-capture-v1`. Use `--pipe` to select a
separate local receiver. The bridge joins at the last copied sample and dates
the window from that sample. Subsequent HP, EP and CP changes enter the
recorder under the sampled player's scope. A new scope starts another window.
The journal retains 64 samples. If a reader falls behind, Details records the
missing range and starts a fresh comparison. Reloading the mod or changing the
process or loaded module ends the connection. A bounded run closes its window
with unknown outcome. The receiver marks an open window interrupted on disconnect.

Enable ResourceJournal and pass `--source setter` to follow individual
owner-thread setter observations on Sky2. The stream begins at connection
time and pages through the next events, including requests with a failed
post-call copy. It retains 128 events and reports evictions by sequence.
The receiver uses an unidentified target and leaves source, action and
effective amount unknown. The bridge result separately records native hook
counters at connection and close, including calls bypassed during explicit
FDKss edits. A quiet field can produce a window with zero events.

## Record both Nordics party members

In the NordicsParty console, run `return start_party_health_journal()`.

With PartyHealthView enabled, run `return party_health_report()` in that
mod's console. It reads the latest per-member publications from NordicsParty
and displays both HP totals and the control marker. It makes no engine calls.
Stopping the journal withdraws both publications. The recording retains the
complete sequence of observed changes for replay.

To follow new samples as they arrive, run `token = watch_party_health()` in
PartyHealthView before starting the journal. Each message prints one member.
Use `fdk.off(token)` to stop the display while the journal continues recording.

The journal observes game IDs 1 and 2 independently, including a member
outside player control. Run `return stop_party_health_journal()` to close
the recording. Unloading the mod also closes an active recording.

```powershell
python tools/combat_observations.py record FDKss.log party.jsonl --session field --nordics-party 1
python tools/combat_observations.py timeline party.jsonl party-timeline.jsonl
```

Each present sample preserves the game ID, row, control state, stored name
and float32 health values. Unavailable samples retain the queried ID. The
timeline compares each member with its own previous sample and records the
signed HP and maximum-HP changes. An interruption, absence or a changed
Scene or member identity starts a new comparison. Samples can miss changes
between updates. Damage source, action and encounter attribution remain unknown.

## Record changes to the battle roster

On the two Sky builds, `fdk.observe_battle_roster(seconds, callback)` returns
a timer token. The callback receives the state and an owned roster snapshot.
States are `populated`, `empty`, `unavailable` and `read_failed`. Identical
consecutive samples coalesce. A failed read interrupts the comparison and the
next available sample is delivered even if its words match the earlier copy.
Use `fdk.cancel_timer(token)` to stop. Slots are positions within each copy.

Enable BattleRosterJournal to record the ordered status word, level, HP, EP,
CP and maxima for every sampled row. It records on changes at a 0.10-second
sampling interval. Events between samples can go unobserved.

```powershell
python tools/combat_observations.py record FDKss.log battle.jsonl --battle-roster 1 --session field-window
python tools/combat_observations.py timeline battle.jsonl roster-timeline.jsonl
```

The timeline distinguishes zero records from a missing manager or unreadable
snapshot. A roster appearing or emptying carries no verified encounter outcome.

On Sky2, add `--party-labels` to the timeline command to label roster entries
whose status word matches one of four corroborated English party names.
These entries are Estelle (0), Scherazard (2), Agate (5) and Tita (6).
A setter observation also requires unique roster membership in its own
successful post callback. Each label carries its status unit key. Unmatched
words have a null label. The raw rows, individual actor identity and action
attribution stay independent of the label. The header records the hashes of
the archived status snapshot, peer matches and both English tables.
[Original Details party lookup evidence](https://github.com/rebelshadowrm/Sora2-Details/blob/ce03a918b0ae81824087c7a5d7cfc95d48db5844/docs/SOURCE-NAMES-AND-CRITS.md)

## Observe battle activity

On both pinned Sky builds, `fdk.battle_activity_snapshot()` returns `active`, the current
`roster_count`, and `atomic=false`. While active, it also copies the stored
unsigned `raw_flags` word. A missing manager returns nil. An unreadable or
changing root fails the copy. Check `fdk.binding_kind('engine.battle_activity')`
before using the operation in a multi-game mod.

`fdk.observe_battle_activity(seconds, callback, on_interruption?)` delivers an
initial sample and subsequent changes to the callback as `current`, `previous`
and `initial`. After a failed read it calls the optional interruption handler
once and starts a fresh comparison at the next available sample. Cancel the
timer with `fdk.cancel_timer(token)`.

BattleActivityJournal records samples and gaps as versioned JSON in the FDKss
log. Call `stop_battle_activity_journal()` from the mod console to stop. Activity
can precede a populated roster, and the initializer can briefly toggle the flag
between samples. Mode, outcome and action attribution require separate evidence.

```powershell
python tools/combat_observations.py record FDKss.log activity.jsonl --battle-activity 1 --session krone
python tools/combat_observations.py replay activity.jsonl activity-replay.jsonl
python tools/combat_observations.py timeline activity.jsonl activity-timeline.jsonl
```

The timeline preserves the raw sample, including an unavailable manager, and
the reason for an interrupted read. The next successful sample starts a new
baseline. Add `--battle-activity 1` and `--battle-roster 1` to `session-timeline`
to combine overlapping runs from one attachment in log emission order.

For a recording of a Sky2 Details probe trace, add `--probe-battle-activity`
to `timeline`. Matching original writer events carry the same flag and
roster fields, with the original probe row and timestamp retained. This
projection checks the captured root, writer and byte transitions before
assigning the sampled values.

## Record one character's conditions

Enable ConditionJournal on a supported Sky build. In its Lua console call
`start_condition_journal()` to select the current player once, or pass a guarded
character Actor. Call `stop_condition_journal()` before exporting the run.
The mod samples at 0.10-second intervals and records observed changes. A failed
read ends the run. An unavailable collection and a confirmed empty collection
have distinct states. Duplicate keys retain their order and all 72 bytes.

```powershell
python tools/combat_observations.py record FDKss.log conditions.jsonl --character-conditions 1 --session field
python tools/combat_observations.py timeline conditions.jsonl conditions-timeline.jsonl
```

For an existing Sky2 Details action-stream recording, run the regular probe
import and select condition arrays when generating its timeline.

```powershell
python tools/combat_observations.py record action-stream.jsonl probe.jsonl --session battle
python tools/combat_observations.py timeline probe.jsonl battle-conditions.jsonl --condition-arrays
```

At the four recognized probe sites, the timeline checks the site address,
reported count, capture bounds, capture flags and byte length. Complete copies
include the ordered raw keys and bytes. Incomplete captures carry a null record
list. A removal return can still show the record pending removal. Gameplay
cause, source, target and action remain unknown from the array alone.

For a Sky2 probe or character-condition journal, add `--condition-counters`
to the timeline command to include the signed `remaining_counter` on each
complete record. The probe timeline includes the condition arrays automatically.
The removal recording sampled one key-27 counter at 5, 4, 2, 2, 1, 0 and 0.
The interval between 4 and 2 contains no observation of 3.

### Replay a Details action research ledger

When a Sky2 capture has a Sora2-Details action ledger, export its action
timeline alongside the original observations.

```powershell
python tools/combat_observations.py record action-stream.jsonl recording.jsonl --session battle
python tools/combat_observations.py timeline recording.jsonl timeline.jsonl --details-actions action-stream.jsonl ledger.json
```

The exporter verifies the source trace's committed length and SHA-256, then
matches every observation across the trace, ledger and FDKss recording. The
timeline header carries the ledger digest, capture coverage and lookup
provenance. Each row's `details.event` retains the peer observation and
action IDs. At an action's originating observation, `details.action_candidates`
preserves the peer's complete interpretation, including unknowns, item-table
candidates and any directly captured item ID. Consumers can follow the
stage and effect observation IDs to the raw evidence.
