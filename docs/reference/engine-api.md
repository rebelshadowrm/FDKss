# Objects, battle copies and resource observers

The pinned Sky builds provide the guarded Actor references, battle copies
and native hooks described below. For a mod that runs across games, check
`game.capabilities` and use `fdk.binding_kind` for the specific operation.

All eight builds support [Scene slot pose copies](scene-actor-spatial.md#copy-a-scene-slot-pose-across-games).
When a later update needs another sample, a [bound reader](scene-actor-spatial.md#bind-a-slot-pose-for-later-reads)
checks the selection again. It stops permanently on the first failed check.
Use the [slot's property schema](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)
to discover the fields available for that Actor.

Both Nordics builds, both Daybreak games, Horizon and Kyoto expose a
[copied Scene inventory](scene-inventory.md), [stored Actor metadata](scene-actor-metadata.md)
and [spatial components](scene-actor-spatial.md). The inventory can include
inactive pools. Copies do not give mods a retained Actor reference.
Both Nordics builds also expose [name and flag copies](scene-actors.md).

The QuartzNotebook examples in this guide use the consumer mod distributed
with FDK Saved Quartz Loadouts. [QuartzNotebook](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/tree/main/Mods/QuartzNotebook)

## Current roots and scene Actors

`fdk.engine.player`, `fdk.engine.scene` and other supported roots resolve the
current engine object on access. Root references follow replacements; they do not
keep the original object alive. Known properties return nil when a root is absent;
unknown roots/properties raise errors. Individual property reads are not atomic.

```lua
local player = fdk.engine.player
if player.class then
    print(player.position_x, player.position_y, player.position_z)
end
for _, actor in ipairs(fdk.find_objects()) do
    print(actor.class)
end
```

`fdk.find_objects(class_substring, name_substring)` searches the scene Actor
collection with optional literal, case-sensitive filters. `fdk.find_object` returns
the first match or nil. The optional third argument `true` enables exact decorated
RTTI inheritance matching. Scene references additionally use membership,
generation and class checks and may expire. Selected destruction hooks do not
prove every nonvirtual or same-address reuse route. Address strings are diagnostic
values, not callable pointers. Writes are limited to verified properties.

On Sky 1 and Sky 2, a search uses the Scene collection for one owner
update. If the adapter observes an Actor construction or destruction
after the update begins, it refuses further enumeration until the next
update. The same rule applies to a reset of the lifetime registry and
to direct-slot selection. Even an unrelated Actor can interrupt a search.
The adapter checks a page before returning its cursor and references.
An error on any page invalidates the search. Discard earlier pages and
restart from the beginning on a later update. Avoid retrying in a loop
inside the same callback.

```lua
-- Run inside an update callback. Keep the complete result only on success.
local ok, actors = pcall(fdk.find_objects, "Actor")
if not ok then
    print("Scene search stopped", actors)
    return
end
print("Current matches", #actors)
```

`fdk.current_player_actor()` selects the guarded Scene Actor corresponding
to the current Sky player. A missing player, missing Scene or player outside
the supported Scene collection yields nil. The call checks the current Scene
and player again before returning. A change observed during selection raises
an error.

Keep the returned Actor to inspect the original selection on a later update.
Use `actor:reference_status()` before displaying a held Scene selection. It
returns `current` if the adapter still resolves the reference, `expired` if the
Scene epoch or observed lifetime stamp changed, and `not_member` if the current
covered collection excludes the Actor. A different observed vtable yields
`type_changed`. An unreadable collection, vtable or unverified member type
yields `unavailable`. A change elsewhere in the collection can also yield
`unavailable` for the rest of this update. Check the held Actor again on
a later update. An expired reference stays expired even if a new Actor
uses the same address. Sky2 filters its collection by supported Actor type, so a
type change can also remove a member. Each operation validates its receiver
again. An observed lifetime change during the Scene collection or vtable
check reports `expired` before the next receiver read. A successful status
check grants no ownership across calls.

`actor:scene_locations(limit?)` copies the current direct slots occupied by a
guarded Sky Actor. Each row has `direct_slot` and a root-to-owner `path` with
`class_name` and `ordinal` segments. Slot and sibling numbers start at one.
Repeated references in the same or different Scenes produce distinct rows.
The copy uses breadth-first Scene order and direct slot order within a Scene.
`count` includes all observed occurrences. The default limit is 16, and the
supported range is 1 through 64. `truncated` indicates additional occurrences.
The result has `atomic=false`. An expired Actor or changed hierarchy raises
an error. Each copied path describes a location during the observation.

`fdk.scene_actor_at_path(path, direct_slot, expected_class, expected_name?)`
reopens a guarded Actor at a copied Sky location. The slot must hold an Actor
covered by the build's guarded collection with that exact class. Pass up to
31 stored name bytes to require an exact name match, including an empty name.
A missing path, empty slot or mismatched Actor returns nil. The lookup checks
the current slot again before returning. A replacement with matching class and
name can qualify. ObjectProbe uses `inspect_scene_slot` to copy the reopened
Actor's metadata and position.

`actor:is_current_player()` resolves that Scene reference again and compares
it with the current player. A different player gives false and an expired
reference raises an error. PlayerNudge checks its held Actor before attempting
undo. Each placement call still makes its own comparison of current XYZ.

When a mod has a numeric entity ID, use `fdk.find_actor_by_entity_id(id, exact_class?)`
to search the current Sky Scene's supported Actors. A unique match returns the guarded
Actor reference in `actor`. An ambiguous or missing selection gives the exact match
count and a nil `actor`. An absent Scene returns nil. The ID is an unsigned
32-bit field and can repeat across Actors and Scene changes.

```lua
local selected = fdk.find_actor_by_entity_id(entity_id)
if selected and selected.state == 'unique' then
    local values = selected.actor:copy_properties({'class', 'name'}).values
    print(values.class, values.name)
end
```

Use `fdk.find_unique_actor({name="FieldTerrain", entity_id=id, class_name=class})`
to combine exact selection fields on Sky. Supply at least one field. Stored
names may contain up to 31 bytes. The search counts every supported match.
A unique result contains a guarded `actor`; missing or ambiguous results contain
the match count. A missing Scene returns nil. The ObjectProbe example exposes
`inspect_matching_actor(selector)` to copy the unique Actor's class, name,
entity ID and position together. Keep the Actor only under its normal
reference validity checks.

Use `fdk.copy_scene_objects(limit, class_filter, name_filter, include_derived)`
on the pinned Sky adapters to search the same collection and keep the result as
ordinary Lua data. Each record contains only `class_name` and `name`. The limit
defaults to 64 and accepts integers from 1 through 256. `truncated` indicates
that the search observed a further match beyond the requested limit.

```lua
local snapshot = fdk.copy_scene_objects(32, nil, 'door')
for _, entry in ipairs(snapshot.records) do
    print(entry.class_name, entry.name)
end
```

The call uses the existing owner-thread search and guarded property readers.
An unavailable collection or expired reference raises an error. A successful
search with no matches returns an empty array. The copied values remain valid
as Lua data after scene changes. Order and names describe the sampled collection,
and carry no persistent instance identity or atomic snapshot guarantee.

### Inspect a field monster's authored setup

On pinned Sky2, `actor:field_monster_setup()` copies `map_id`, `area_name`,
`actor_template` and the zero-based `table_index` from a guarded Scene Actor.
The adapter checks the Actor, current area membership and the loaded
`MonsterSettingParam` row on the verified update thread. The method returns
nil when the Actor has no recognized association and raises an error for an
expired reference or an observed validation failure. Check
`fdk.binding_kind('engine.actor_field_monster_setup')` for availability.

The result has `atomic=false`. Several Actors can share the same area and
settings row, so the row index identifies configuration within the current
map's table. FieldMonsterSurvey copies each matching Actor's stored position
and can restrict the result to a named area. Its console entry point is
`field_monster_survey('BT_AREA_2040_05')`. Pass `true` as the second argument
to include each Actor's Scene locations.
The [offline placement report](offline-assets.md#inspect-sky2-encounter-placements)
provides the corresponding authored configurations and area positions.

### Property declarations

`fdk.property_schema(root)` returns the pinned Sky adapter's explicit property
declarations as copied Lua data. A declaration gives the property `name`,
its Lua `type`, whether the adapter declares it `writable`, and whether
the current attachment offers a verified `conditional_write` operation.
The call works independently of whether the current object for that root
exists. For Actor fields inherited by a verified player or scene Actor,
query the separate `actor` declaration set. Canonical `script_group:0`
through `script_group:27` expose their read-only metadata fields.

```lua
for _, field in ipairs(fdk.property_schema('player')) do
    print(field.name, field.type, field.writable)
end
```

Setters still enforce receiver, thread and value constraints when invoked.
The declaration list covers the compiled property schema, with no live values
or dynamic method discovery.
The external inspector reads these declarations from the running Sky stage.
Older stages use the packaged property definitions.

Pass `true` as the second argument to `fdk.property_schema` to discover
structured properties as well. On the Sky Actor and player roots, `position`
has type `vector3` and lists its three component names in XYZ order.
`actor:copy_properties({'position'})` returns an owned array at
`snapshot.values.position`. Property observers deliver independent arrays for
both samples. The receiver is checked around the component reads. The copy
can span engine changes.

A Sky Actor with four declared numeric rotation components also offers
`rotation_xyzw` with type `quaternion`. Request it alongside `position` to
copy an orientation and translation from one guarded receiver. The result
preserves the stored magnitude and component order. A component requested
both individually and as part of a quaternion is read once per sample.

For the player, `conditional_write` on this field advertises the coupled
placement operation. Pass the observed array and a replacement array to
`fdk.set_property_if_current('player', 'position', expected, replacement)`.
The result contains `submitted` and the XYZ value observed by the native
comparison. Read the position again to establish its state after the engine
updates. The Actor field is read-only.

When a mod retains a Scene Actor between updates, use
`actor:set_player_position_if_current(expected, replacement)`. Within one
owner-thread call, the Sky adapter resolves that Scene reference, checks it
against the current player, then compares the coordinates and submits the
placement. An expired reference or a different selected player raises an
error before placement. A coordinate mismatch on the selected player returns
`submitted=false` with the observed position. PlayerNudge uses this method for
both movement and undo. The existing reference generation and Scene checks
still bound which lifetime changes can be detected.

`fdk.set_property_if_current(root, name, expected, replacement)` dispatches
an edit to the indicated property's guarded setter on the current root.
Scalar operations cover Framework time scale, individual player coordinates
and player HP/EP/CP on both Sky adapters. Unsupported properties raise an error.
The scalar result gives `applied`, `previous`, `value` and `atomic=false`. A
stale expected value returns the current value and leaves the field alone.
Resource edits also return the maximum and the clamped readback. Placement
returns the submitted float32 coordinate. The simulation can move the player
again. Each call resolves the current root, including calls made after a
Scene change.

The optional PropertyTuner mod lists current values for guarded properties.
For example, in its console, `return editable_values('player').cp` displays
current CP. If it reads 200, `return tune_property('player','cp',200,199).applied`
attempts a one-point change. In the same field with the same player,
`return tune_property('player','cp',199,200).applied` attempts to restore it.

A held Sky Scene character exposes the same method syntax as a named root.
`actor:set_property_if_current('cp', expected, replacement)` compares and
edits the selected character's CP on the update owner. HP and EP are also
supported. The adapter re-resolves the Scene reference while validating the
status receiver before the original setter and again for readback. Expired
references, unsupported Actor types and missing status storage raise errors.
A current-value mismatch returns the observed value with `applied=false`.
Passing `'position'` to this method requires the selected Actor to be the
current player. PropertyTuner accepts either a root name or a Scene reference.

Call `actor:property_schema(true)` to discover fields on that particular
Scene Actor. Both Sky adapters resolve its guarded reference and check the
exact character vtable before adding character declarations to the inherited
Actor fields. For a character, a single `copy_properties` selection can
include `cp`, `max_cp`, `name` and `position`. The same selection works
with `observe_properties`. The declaration's `conditional_write` describes
the method on that receiver. The position operation is available only while
the Actor is selected as the current player. A declaration does not guarantee
that status storage is available at the time of a read or edit.
Selected resource fields in one character sample come from one validated
status copy. The surrounding Actor fields have separate reads.

### Prepare a Scene-slot resource edit

`fdk.prepare_scene_actor_resource_edit(locator, resource, expected, replacement)`
prepares one conditional HP, EP or CP edit on a guarded Sky character. Get a
locator from `scene_actor_slot_query(...):matching_slots()`. It must contain
the exact Scene path, direct slot, class and first stored name. Pass an empty
name when the Actor's stored name is empty. A missing match returns `nil`.

Preparation copies the locator and checks conditional write support. It makes
no gameplay edit. Call `plan.commit()` to check that the original Actor still
occupies the slot, compare the current value and submit the verified setter.
The result's `state` is `applied`, `value_changed`, `selection_changed` or
`spent`. Setter results also include `previous`, `value` and `maximum`.
`atomic` is always `false`.

`plan.cancel()` returns `true` when it discards a pending edit. Every commit
attempt consumes the plan, including a refusal or native error. Inspect the
actual resource state before preparing another edit after an error.
PropertyTuner provides `prepare_slot_resource_edit` for this workflow.

`fdk.prepare_scene_actor_position_edit(locator, expected, replacement)` uses
the same lifecycle for the selected current player's verified position
setter. Both vectors are copied as XYZ input values. Commit reopens the slot
and requires the Actor to have player control. A matching request returns
`state='submitted'` with `previous` and `atomic=false`. Read the new position
after an owner update to check the result. PropertyTuner provides
`prepare_slot_position_edit`.

### Submit a position for the selected Horizon field Actor

Call `fdk.set_player_position_if_current(expected, replacement)` with two XYZ
arrays. The pinned Horizon adapter resolves the current controlled Actor in
the field on the verified Framework owner. It requires idle refresh state,
matching controller and Actor positions, no optional linked object and an
empty model-node list for each child model. It uses the original position and
refresh routines while preserving the Actor quaternion and controller yaw.

`submitted=false` returns the observed `previous` position when the comparison
differs. A submission updates the engine position copies and schedules a
refresh. Read again after an owner update to observe the settled position.

Use `fdk.set_scene_actor_position_if_current(locator, expected, replacement)`
to additionally require the exact currently selected Scene slot. Obtain the
locator with `fdk.controlled_character_slot()`. The native operation checks the
path, slot, class and stored name against the selected Actor in the same owner
dispatch as the coordinate comparison and submission. It returns
`state='selection_changed'` for a different locator, `state='value_changed'`
for stale coordinates or `state='submitted'` after the original routines run.
FieldBookmarks uses this operation for returning to a saved location on Horizon.

### Turn the selected Horizon field Actor

`fdk.controlled_character_orientation_snapshot()` copies the controller yaw in
radians and the Actor's `rotation_xyzw` together. Use the copied pair as
`expected` in `fdk.set_scene_actor_orientation_if_current(locator, expected, replacement)`.
Each pair contains `yaw` and `rotation_xyzw`. The write checks the exact slot
and all five stored float32 words on the owner. The two original setters
update the yaw and quaternion, then request a refresh with XYZ unchanged.

The pinned adapter accepts the upright quaternion storage mode, consistent
pairs within one full turn of zero, and the same idle field and child-model
conditions as position edits. Keep the original copied pair for a return to
the exact original orientation. Recalculate neither its yaw nor its quaternion
from the other. PlayerNudge's `turn_selected_field_player(radians)` uses the
public operation and returns its previous pair on submission.
Inspect the current selection and pose before another call after an
unconfirmed submission. The result has `atomic=false`. PlayerNudge's
`nudge_selected_field_player(dx, dz)` uses this path.

### Copy and observe named-root properties

`fdk.copy_object_properties(root, names)` copies 1 to 16 distinct declared
properties from a named Sky root. `player` also accepts its Actor properties.
The call validates the selection before reading the current receiver.

```lua
local sample = fdk.copy_object_properties('player', {'hp', 'max_hp', 'position_x'})
if sample then print(sample.values.hp, sample.values.max_hp, sample.values.position_x) end
```

The result contains `root`, `values` keyed by name and `atomic=false`.
An absent root reported by the property reader returns nil. A failed read,
type mismatch or observed receiver change raises an error. The read checks
the receiver address and class around the selected fields. An address is
only used for those checks. The result contains copied values and carries
no lifetime or atomic observation guarantee.

`fdk.observe_object_properties(root, names, seconds, callback)` freezes the
declared selection and samples it at the requested interval from 0.01 to 60
seconds. The callback receives independently owned current and previous
snapshots and an `initial` flag. It runs for the initial sample and when a
selected value changes or the root appears or disappears. Cancel it with
`fdk.cancel_timer(token)`. A failed read or callback cancels the sampler and
logs the error. Reload and mod shutdown stop its timers.

A Sky object returned by `fdk.find_object`, `fdk.find_objects` or
`fdk.object` also supports `object:copy_properties(names)`. Scene Actor
references select the common Actor schema and return `root="actor"`.
The native getter revalidates the reference on each property read. Expiry or
a changed receiver fails the copy. A successful snapshot contains owned values
and can be kept after the reference expires.

`actor:observe_properties(names, seconds, callback)` watches that selected Sky
Scene Actor across updates. Each sample resolves the held reference again.
The callback receives copied current and previous snapshots and an initial flag.
An expired reference or a failed read stops the timer and logs the reason.
To watch a player's X position from PropertyTuner, run
`watch = watch_actor_field(assert(fdk.current_player_actor()), 'position_x')`.
Stop with `return fdk.cancel_timer(watch)`. Use a new selection for another Actor.

```lua
local actor = fdk.find_object(nil, "chara")
if actor then
    local snapshot = actor:copy_properties({"name", "class", "entity_id"})
    print(snapshot.values.name, snapshot.values.entity_id)
end
```

### Actor method declarations

`fdk.actor_method_schema()` copies the pinned Sky adapter's declarations for
`actor:call(name, ...)`. Each row gives the method name, receiver family,
argument count, result type and count, and whether invoking it writes engine
state. The catalog takes no arguments and works without a current Actor.
The actual calls still check the receiver, update thread and original code.

`actor:method_schema()` filters those declarations for a guarded Scene
Actor. Virtual methods require a matching receiver slot or a recognized
getter hook. Placement requires the covered character table and complete
placement body or its verified owned trampoline. Discovery calls no methods.
A stale Actor raises an error. `fdk.engine.player:method_schema()` returns
nil if the current player cannot be selected in the Scene.

In PropertyTuner, `inspect_actor_methods(actor)` lists the declarations and
calls the read-only, zero-argument methods. The returned values preserve the
declared result counts, including all 16 transform components.

```lua
for _, method in ipairs(fdk.actor_method_schema()) do
    if not method.mutates then
        print(method.name, method.result_type, method.result_count)
    end
end
```

The type getters each return one copied scalar. `get_transform` returns 16
numbers. `set_native_state_byte` takes one integral value in 0 through 255.
`set_placement` takes `x`, `y`, `z` and `yaw_radians`. Both setters return one
nil result and require a verified character receiver.

`fdk.set_player_coordinate_if_current(axis, expected, replacement)` resolves
the current character player on the verified update thread of either pinned
Sky build. Use `"x"`, `"y"` or `"z"` for the axis. Pass the exact stored
coordinate as `expected`, such as a value read from
`fdk.engine.player.position_x`. The replacement must be finite and
within ±1,000,000. The operation validates the complete native placement
body or its owned trampoline and passes the copied other axes and upright
yaw to the original routine.

The result is a Lua table with `applied`, `previous`, `value` and
`atomic = false`. On a mismatch, no setter runs and both numeric fields
contain the observed float32 value. On success, `value` is the requested
replacement rounded to float32. Read the current coordinate again to
verify the effect. The comparison is scoped to the player resolved at the
time of the call. A mod that performs a later restoration must check its
own scene and player assumptions again.

## Battle snapshots

```lua
local snapshot = fdk.battle_snapshot()
if snapshot then
    for _, row in ipairs(snapshot.records) do
        print(row.index, row.level, row.hp, row.max_hp, row.ep, row.cp)
    end
end
```

The API reads the battle manager roster, separately from scene Actors. It returns
nil when the manager is absent, or a copied table with `count`, `records` and
`atomic=false`. An existing empty roster has count zero. At most 70 records are
returned. Fields are `index`, `status_word`, `level`, `hp`, `max_hp`, `ep`, `max_ep`,
`cp`, `max_cp`. Indices are zero-based and copy-local; the status word is opaque.
Names, teams, persistent identity and battle outcome are not supplied.

Held copies survive transitions as ordinary Lua data; edits affect only the copy.
Manager/entry/status contracts and resource ranges are checked, then chains are
rechecked before emission. Requests run on the established update thread. These
checks detect observed changes, not atomicity or same-address ABA reuse. No battle
handles, receivers or writes are exposed. The typed `engine.battle_snapshot`
binding returns count and 32-byte records of eight little-endian uint32 fields,
excluding the derived index. Invalid reads discard the whole candidate.

## HP/EP/CP pre/post observation

```lua
local token = fdk.hook('status.resource_change', 'post',
    function(address, word, level, resource, operation, request,
             before, maximum, after, after_maximum, error)
        if not error then print(resource, operation, before, after) end
    end)
-- Remove with fdk.unhook(token).
```

The pre phase receives the first eight arguments shown above. Selected original
set/add paths for HP, EP and CP preserve arguments and the original return value;
callback return values do not replace them. Post values are actual copied
readback, or nil/nil/error on a failed copy. Address and word are diagnostic,
not persistent identity or action attribution. Signed addition follows original
32-bit wrap/clamp behavior.

Foreign-thread, nested, explicit native-API and unselected/invalid-contract calls
bypass observation while preserving the original call. This deliberately bounded
observer does not capture every writer or constitute a complete combat log.
Reload/unload removes owned registrations. Explicit resource edits do not deliver
these observer callbacks; not every game-side effect is automatically reversible.

`fdk.set_player_resource_if_current(name, expected, replacement)` compares a
named current-player HP, EP or CP value on the verified Sky update thread.
Use lowercase `"hp"`, `"ep"` or `"cp"`. Pass the exact current integer and a
signed 32-bit replacement. The API rechecks the current player's status chain
and both original code contracts. A mismatch returns the current value and
skips the original setter. A match calls the original setter and verifies the
clamped result and surrounding status fields.

The returned table contains `applied`, `previous`, `value`, `maximum` and
`atomic = false`. The clamp uses 0 and the observed maximum. The comparison
applies to the current player resolved during that call. Use the calling mod's
own state checks before a later edit or restoration.

The pinned Horizon adapter supports `"cp"` through the same conditional
call and result. It requires the verified Framework owner, an inactive
turn-battle flag and a stable selected field Actor with a checked savedata
row. The original CP assignment clamps to the row's current maximum.
After assignment, FDKss checks the owner, row, HP, EP and CP pairs again.
If confirmation fails after submission, check the live state before retrying.

`fdk.set_scene_actor_resource_if_current(locator, name, expected, replacement)`
uses the exact Scene path, direct slot, concrete class and first stored name
from a locator. On Horizon, use `fdk.controlled_character_slot()` and the
`"cp"` property. On Sky, obtain a locator through `actor:scene_locations()`
or a Scene-slot query. The Sky path uses the current guarded Actor's resource
operation. A successful edit returns `state="applied"`. A match with a different
resource value returns `state="value_changed"`. A missing or changed locator
returns `state="selection_changed"` with no resource values. The results have
`atomic=false`. A locator describes the selected slot at the time of the call.
PropertyTuner exposes the same call as `tune_slot_resource`.

PropertyTuner's `editable_values(query)` and
`tune_property(query, name, expected, replacement)` also accept an exact
named Scene-slot query. Inspect the query's schema to discover its conditional
operations. Sky and Horizon use the same property method for resource and
position edits, with the properties available for the current selection.

`engine.framework_timing` is a no-argument owned-copy binding on the pinned
Daybreak I/II, Horizon and Kyoto builds. Its four float32 numbers and two integers expose stored
Framework steps/scale/history, with active owner/build/body/source guards. No
receiver is passed or returned. See [Framework timing](framework-timing.md);
this supplies no writable clock control, FPS or retained lifetime.

## Conditional Sky time-scale edit

`fdk.set_time_scale_if_current(expected, replacement)` runs on the verified
Framework update thread of the pinned Sky builds. Pass the stored scale as
`expected` and a finite replacement in `0.25..2`. The exact comparison uses
the stored float32 promoted to a Lua number. Comparing against the decimal
literal `.3` can differ from comparing against the stored float32 for that value.

The result is an owned table with `applied`, `previous`, `value` and
`atomic = false`. A mismatch returns the observed value in both `previous`
and `value` and leaves the field untouched. A completed edit returns the
written float32 in `value`. The existing detach logic restores the original
scale when the same Framework still contains the last FDKss value.

The optional [TimeScaleDemo](../../examples/Mods/TimeScaleDemo/Scripts/main.lua)
uses this call for a brief slowdown. It remembers the applied value and
compares it before restoring on completion or early stop. If a later write
has changed the value, cleanup leaves that value in place.

## Watch one character's condition records

On either pinned Sky build, select a character from the Scene and call
`actor:observe_conditions(seconds, callback, on_failure)`. The first callback
receives the current sample, nil and `true`. Later callbacks receive the new
and previous samples and `false` when any of the ordered record bytes change.
The interval is 0.01 to 60 seconds. Changes between samples can go unobserved.

```lua
local actor = assert(fdk.current_player_actor())
local token = actor:observe_conditions(0.1, function(current, previous, initial)
    if current then
        print(#current, initial)
        for i, row in ipairs(current) do print(i, row.raw_key) end
    end
end, function(reason) print(reason) end)
-- When observation is finished:
-- fdk.cancel_timer(token)
```

Each row owns a 72-byte string and its first unsigned 32-bit word, `raw_key`.
Sky2 also exposes `remaining_counter`, the signed 32-bit value read by its
condition decrement loop. The loop checks flags before updating this word.
A zero can still appear in a record awaiting removal. Gameplay turns and
expiration require additional evidence.
Duplicate keys, ordering and changes elsewhere in a row are preserved.
A present, empty vector yields an empty table. Missing status storage yields
nil. A failed read or expired Actor stops the timer and calls the optional
failure handler. Calling the method on `fdk.engine.player` selects the
current Actor once. PropertyTuner's `watch_actor_conditions(actor)` returns
the cancellation token and prints changed rows. The meaning of an individual
condition and its cause require separate game evidence.

## Read inventory counts and acquisition marks

Use `fdk.inventory_records(ids)` to copy the counts and acquisition marks
of up to 64 distinct item IDs. Rows are keyed by ID. Ordinary rows carry a
boolean `acquisition_mark` even when the count is zero. ID 0 and the special
IDs 310 through 318 carry the count only. A stable absent inventory manager
returns nil.

```lua
local record = fdk.inventory_records({3700})
local item = record and record.items[3700]
if item then print(item.count, item.acquisition_mark) end
```

The original inventory credit can set the mark and both pinned originals
read it when selecting rows for an item list. A restored count may therefore
leave a different acquisition mark. The copy describes the stored bit and
count for the same sampled inventory. This API also checks availability of
the exact original reader. In QuartzNotebook, `inspect_quartz(character, true)`
includes the mark beside each equipped item's observed count.

### Compare party stock for one player selection

On either pinned Sky build, call `fdk.bind_player_inventory(ids)` in the
field. Pass a dense array of 1 to 64 distinct integer IDs from 0 to 4999.
The call returns a reader and a starting sample. Call the reader without
arguments to compare with that same starting point.

```lua
local read, first = fdk.bind_player_inventory({310, 319, 3700})
if not read then return nil, first end
print(first.map_id, first.items[319].count)

fdk.delay(5, function()
    local now, reason = read()
    if not now then print(reason) return end
    local item = now.items[319]
    print(item.initial_count, item.count, item.count_delta)
    print(item.initial_acquisition_mark, item.acquisition_mark)
end)
```

Each sample has `map_id`, `atomic = false` and a fresh `items` table keyed by
ID. `count_delta` is the current count minus the starting count. It can be
negative. On the first sample it is zero. Both mark fields are absent for
ID 0 and IDs 310 through 318. A stored `false` means the bit is clear.
Editing the ID array or a returned row leaves the reader's baseline intact.

The runtime checks the map, the guarded player Actor and the selection
around every copy. The initial call or any later read can return
`nil, reason`. After the first failure the reader keeps returning that
reason. Bind again to start a new comparison.

| Reason | What the reader observed |
|---|---|
| `scene_unavailable`, `scene_changed` | The field map was unavailable or failed the map comparison. |
| `player_unavailable` | No current player was available at binding. |
| `reference_changed`, `selection_changed` | The held Actor failed its reference check or was no longer the selected player. |
| `inventory_unavailable` | The inventory manager was unavailable. |
| `read_failed` | An underlying read raised an error or returned invalid data. |

Unsupported builds and invalid arguments raise Lua errors. The reader
copies party stock and retains no inventory manager pointer. Changes can
occur between checks, including switches away and back. A difference
cannot identify who received or used an item. To follow changes across
maps with a fresh baseline, [watch field inventory](#follow-field-inventory-changes).

## Watch selected inventory counts

Use `fdk.inventory_items()` to discover held items on either pinned Sky build.
It returns nonzero spare stock in ascending ID order as `items` rows with
`item_id` and `count`. Empty inventory returns an empty array, and absent
storage returns nil. The adapter compares two bounded reads. The result has
`atomic=false`.

In QuartzNotebook, run `return find_held_items("balm")` to search the first
64 held items by loaded name. The second result is the next starting ID when
more items remain. Pass it to `find_held_items` to continue. An empty string
lists the page, and a decimal item ID selects an exact ID.

On either supported Sky build, `fdk.observe_inventory_counts(ids, seconds,
callback, on_failure)` follows one to 64 distinct item IDs. The initial callback
and later changes receive current and previous count tables keyed by item ID,
plus an initial flag. An unavailable manager yields nil. A failed read cancels
the timer and calls the optional failure handler. Counts can change between
samples, and an observed difference does not establish what caused it.

In the QuartzNotebook console, `token = watch_quartz_stock({3701, 4100})`
prints each selected stock count on the first sample and changes thereafter.
Use `fdk.cancel_timer(token)` to stop watching.

### Export copied inventory

Enable the installed `InventoryExport` example on either pinned Sky build.
Run these commands in its mod console.

```lua
return export_inventory_stock('spare-stock.json')
return export_inventory_records('selected-items.json', {319, 310, 3700})
```

Each command writes a new JSON file in `Mods/InventoryExport/Data` and
returns `true` if it created the file. An existing filename returns
`false` and preserves the existing contents. Use a new filename for
another capture.

The `fdkss.sky-inventory` version 1 document includes the executable hash,
the capture kind, `atomic: false`, and a dense `items` array. Stock rows
contain `[item_id, count]` for positive counts in ascending ID order.
Selected record rows preserve the requested order and append a Boolean
acquisition mark when the game stores one. For example, `[319, 0, false]`
has a clear mark and `[310, 12]` has an unavailable mark. The export
contains copied values and can be read after the live session exits.

To export only differences, start a comparison in the InventoryExport
console. Keep the returned function in that mod for subsequent commands.

```lua
save_changes, first = bind_inventory_export({3700, 319, 310})
if not save_changes then return nil, first end
return first.map_id
```

Later, run `return save_changes('after-shop.json')`. A new file returns
`true`. An existing name returns `false`. A stopped reader returns
`nil, reason` without writing. Each export uses the original baseline.

The `fdkss.sky-inventory-changes` version 1 document includes
`build_sha256`, `kind: "changes"`, `map_id`, `atomic: false`, all
`selected` IDs in ascending order and only the changed rows in `items`,
also in ascending order. An unchanged selection gives `items: []`.
Each row begins with `[id, initial_count, count]`. Where marks exist,
the row ends with the initial and current Boolean marks. For example,
`[319, 2, 2, false, true]` records a mark change alone. A row such as
`[310, 12, 9]` records three fewer units of an item without a mark.

### Follow field inventory changes

Call `fdk.observe_inventory_changes(seconds, callback, on_interruption)` to
discover changes across all held item IDs. Each sample includes the map ID,
the number of distinct held IDs and rows in ascending item ID order. The
initial sample lists all held counts in `after`. Subsequent samples include
`before`, `after` and signed `delta` for changed IDs. Zero indicates an item
entered or left the inventory. Polling measures net differences between samples.

A change of Scene or map begins a new baseline. Unavailable or inconsistent
reads call the optional interruption handler once until a stable read resumes.
In QuartzNotebook, run `token = watch_inventory()` to log the baseline count
and up to 20 changed IDs per sample. Stop with `fdk.cancel_timer(token)`.

## Discover and observe native hooks

Call `fdk.hook_schema()` to list available hook phases in the current runtime.
Pass a hook name to narrow the result. Each row contains `name`, `phase` and
`accepts_replacement`. An unavailable hook produces an empty list. A phase
that accepts replacements still checks its own supported value types and
ranges. For example, the VM post phase accepts eligible numeric results.

During mod initialization, use `fdk.observe_hook` to receive the same arguments
as `fdk.hook` while discarding everything the callback returns. This lets a
logging callback run on a filterable phase without replacing a native value.
The returned token works with `fdk.unhook`.

```lua
local phases = fdk.hook_schema("application.update")
if #phases > 0 then
    local frames = 0
    fdk.observe_hook("application.update", "post", function(application, dt, result)
        frames = frames + 1
    end)
end
```

### Inspect VM command arguments

On Sky, the pre phase of `script.command.capture` supplies group, command ID,
program name, function name, reported argument count and a copied stack byte
string. The callback runs before numeric argument filters. Pass the count and
bytes to `fdk.decode_command_arguments(count, raw)`. A complete sample lists
up to 32 arguments in logical call order. Its first argument has index zero.

Each argument carries its original unsigned `word` and two-bit `tag`. Signed
30-bit integers and finite float32 values have a numeric `value`. Nonfinite
floats and opaque tags keep the raw word. A verified zero count produces a
complete empty list. An unreadable or oversized stack yields `unavailable`
with the count if readable. In VMProbe, `latest_vm_command()` returns the
latest copied command and decoded sample.

During mod initialization, use `fdk.observe_script_command(group, command,
callback)` to watch one implemented slot. The runtime checks the current Sky
catalog at registration and filters both integers before entering the Lua
callback. The callback receives a fresh table with `group`, `command`,
`program`, `function_name` and a decoded `arguments` sample. Its return value
is ignored. Remove the subscription with `fdk.unhook(token)`. Missing slots,
an unavailable catalog and unsupported builds raise registration errors.

Use `fdk.command_group(group):command_ids()` to choose a slot. It returns a
fresh array of implemented IDs in ascending order, including zero when that
slot exists. Empty groups return an empty array. In the VMProbe console,
`return table.concat(implemented_vm_commands(1), ',')` prints the available
IDs in group 1.

```lua
local token = fdk.observe_script_command(1, 46, function(event)
    fdk.log(event.program .. "/" .. event.function_name)
end)
```

Use `fdk.observe_script_command_completion(group, command, callback)` to receive
one owned record after the same observed call returns. `arguments` carries
the entry capture taken before argument filters. `result_word` carries the
unsigned VM slot word read after the original and before result filters.
`result` contains the decoded integer, finite float or copied string when
available. The original command can leave the result slot unchanged. An
unreadable slot yields no result word. Nested and foreign-thread calls bypass
these observations.

Completion runs after the existing post handlers. The observer's return value
is ignored. `fdk.unhook(token)` removes the subscription. VMProbe shows the
latest selected completion through `selected_vm_command_completion()`.

`fdk.script_command_completion_history(group, command, capacity)` retains up to
1,024 completions for one slot. Call `read(after_sequence, limit)` with
`after_sequence=0` on the first read, then resume at the returned `sequence`.
`latest` is the newest delivered sequence. `missed` counts rows evicted before
the requested page. Each entry includes its one-based `sequence` and
`observed_unix` in wall-clock seconds. Returned arguments and other fields are
owned copies. `stop()` ends the subscription and keeps the history readable
until reload or mod shutdown. The history counts delivered completions.

```lua
local history = fdk.script_command_completion_history(1, 46, 128)
local cursor = 0
fdk.every(0.5, function()
    local batch = history.read(cursor, 16)
    for _, row in ipairs(batch.entries) do print(row.program, row.function_name, row.result_word) end
    cursor = batch.sequence
end)
```

## Check a proposed Quartz installation

`fdk.quartz_install_checks(character, desired_ids)` takes six desired item
IDs on Sky1 or seven on Sky2. Its `checks` array contains each zero-based slot,
item ID, projected native return code and reason. Each row uses the character's
**currently equipped** neighboring slots. The result includes that equipment
copy. A changed equipment read during the preview raises an error.

A zero code passes the checked character, element, level and duplicate rules
for that slot. Numeric refusal codes vary by game. Use the reason to display a
restriction. Removals and unresolved inputs have a nil code. Spare inventory,
the order of changes and the result of an actual equip operation are separate
questions. QuartzNotebook can include both stock and the per-slot reasons in
the comparison with `quartz_compare_report(character, name, true, true)`.

## Watch a character's Quartz loadout

In QuartzNotebook, use `return quartz_compare_report(0, "Field A")` to
compare character 0's current equipment with a named file in the mod's Data
directory. `compare_quartz_loadout(character, name)` returns the changed
slots for scripts. An observation also compares slot levels. A planned
preset compares only item IDs. Both require the same character and pinned
game build.

Run `return quartz_compare_report(0, "Field A", true)` to include stock.
For each desired item, the report credits every copy already on that character
and compares the remaining demand with spare inventory. Moving a copy between
slots creates no extra demand. Unknown stock stays unknown. A complete set
of items can still face character, slot, duplicate or return-capacity rules.

Other mods can call `fdk.quartz_stock_requirements(character, desired)` with
all six Sky1 or seven Sky2 slot IDs, using zero for empty slots. The result
contains the current equipment copy and sorted item rows with the same
quantity fields as the offline loadout preview. The reader checks the
equipment again after reading stock and rejects a changed configuration.

`fdk.quartz_catalog()` returns the loaded Quartz rules indexed by item ID.
Each rule has a `duplicate_group` and a `duplicate_scope` of `"character"`,
`"line"` or `"none"`. The incoming item's scope determines which other
slots to compare. Sky2 also provides `minimum_slot_level`. Sky1 uses the
selected slot's level and bypass flag. A missing Orbment table returns nil.

In QuartzNotebook, the following lists spare Quartz that pass the level and
duplicate checks for character 0, slot 1. The item IDs are in ascending order.
The example excludes the currently equipped item. Entries with missing
duplicate evidence appear in `unresolved`. Character and element restrictions
require separate checks before equipping.

Pass `true` as the third argument to `spare_quartz_for_slot` to check
character and element restrictions as well. This reads the loaded item
definitions for the held candidates. A missing definition moves an otherwise
viable choice to `unresolved`.

`fdk.quartz_item_definitions(ids)` accepts up to 64 distinct item IDs. Its
`items` map contains the stored element and ordered character IDs for each
Quartz. The first ID 65535 means any character. Sky1 stores one ID and Sky2
stores a list. IDs without a Quartz definition appear in `missing_ids`.
A missing item table yields nil. These reads and the spare-item query make
no inventory or equipment changes.

```lua
local choices = spare_quartz_for_slot(0, 1)
for _, item in ipairs(choices.matching) do
    print(item.item_id, item.count)
end
```

`fdk.orbment_slot_definitions(character)` reads the loaded rules for the
character in original lookup order. Each row has a zero-based `index`, the
stored `line_id` byte and an `element_restriction` byte. Zero permits any
element. Sky1 also exposes `level_bypass`, which permits a zero-level slot to
pass that game's level check. The rules describe the Orbment configuration
independently of which Quartz the character has equipped.

A missing table returns nil. A loaded table with no matching definitions
returns an empty `slots` array. In QuartzNotebook, `return quartz_report(0,
true)` prints the known rules alongside character 0's equipped items.

`fdk.observe_quartz_slots(character, seconds, callback, on_failure)` delivers
the initial configuration and subsequent changes to equipped items or slot
levels. The callback receives independent current and previous snapshots and
an initial-sample flag. An absent character has `present=false` and an empty
slot list. A missing manager yields nil. A validation error cancels the
subscription and calls the optional failure handler.

In the QuartzNotebook console, run `token = watch_quartz_loadout(0)` to
print the initial slot list and subsequent changed slots. Run
`return fdk.cancel_timer(token)` to stop. A polling interval can miss changes
between samples.

## Inspect item stack limits

On both Sky builds, `fdk.item_definitions({4100, 310})` reads the selected
rows in the loaded item table. The result contains `items` keyed by ID and
`missing_ids` in request order. Each row has its stored `stack_size` and the
`return_limit` used by the native equipment removal check. That check uses
99,999 for IDs 310 through 317 and the stored stack size for other items.
A missing table owner yields nil. A changing or malformed table raises an
error. A return limit alone does not establish equip eligibility.

Run `return quartz_stock_room({4100, 310})` in QuartzNotebook to display
the current spare stock alongside both limits.

Pass `true` as the second argument to `fdk.item_definitions(ids, true)` to
include each row's stored name bytes. A null name is nil and an empty name
is an empty string. The named query checks the two original pointer
relocations and the span between adjacent strings. An unverified string
layout raises an error. The numeric-only query remains available.
QuartzNotebook includes the loaded names beside equipped slots in
`quartz_report(character)`.

### Browse spare Quartz for one slot

`fdk.quartz_slot_options(character, index, first_id?)` checks up to 64 held
Quartz in ascending item-ID order against one zero-based slot. Each option
gives the observed spare count, available name, projected install code and
reason. Missing rule inputs leave the code nil. A matching installed item
is included if a spare exists. An available empty page has zero options.
Use `next_item_id` to request the next page. Each call rereads the selected
inventory and equipment and can fail if either changes. Pages from different
calls can describe different inventories.

In QuartzNotebook, `return quartz_slot_report(1, 0)` lists options for the
first slot of character 1. The query performs no equipment or inventory edits.

### Transfer Quartz loadouts between mods and tools

`import_quartz_loadout(name, bytes)` accepts observation or planned-preset
JSON for the current pinned Sky build. It checks the version, character ID
and slot declarations, then creates a file in QuartzNotebook's Data directory.
It returns false if the chosen name already exists. The import retains the
supplied bytes, including the CLI's original planned-preset provenance.

`export_quartz_loadout(name)` validates and returns those same bytes. A
script can pass them to a mod snapshot or copy them to an offline tool.
Reopen the browser to list files imported after it opened. Comparing
checks the selected character and current equipment as usual.

### Browse saved Quartz comparisons in game

In the QuartzNotebook console, `return start_quartz_browser(1)` opens the
current equipment for character 1. Ctrl+F5 saves that character's current
equipment to a new file in the mod's Data directory and opens its comparison.
This also works while viewing a proposed preset. The default name uses the
first free number, such as `Character 1 - 1`. Use
`return save_quartz_browser_loadout("Field setup")` to supply a name. Existing
files are preserved. A failed capture leaves the current page selected.
Ctrl+F7 moves to the next saved comparison,
Ctrl+F6 goes back, and Ctrl+F8 closes the browser. The comparison shows slot
changes, spare inventory and installation checks. An incompatible saved file
shows its error on its own page, and navigation remains available.

The same actions are available through `quartz_browser_page(1)`,
`quartz_browser_page(-1)` and `stop_quartz_browser()`. Opening the browser
again refreshes the filename list. Hotkeys are observed only while the browser
owns the panel. The game keeps receiving its normal keyboard input.
