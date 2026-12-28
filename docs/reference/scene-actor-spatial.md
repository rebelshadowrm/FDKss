# Copied stored Actor spatial components

All six pinned non-Sky profiles provide `scene_actor_spatial` and
`fdk.scene_actor_spatial_snapshot()`. This copies stored translation and an XYZW
quaternion from the bounded Scene tree. The operation returns owned values and
invokes no Actor getter, math routine or game method. Actor handle/property/VM
and arbitrary-call capabilities retain their separate boundaries.

```lua
local snapshot = fdk.scene_actor_spatial_snapshot()
if snapshot then
    for _, row in ipairs(snapshot.actors) do
        print(row.class_name, row.translation[1], row.translation[2], row.translation[3])
    end
end
```

The result has `actor_count`, `scene_count`, `actors` and `atomic=false`. Each row
contains `class_name`, `translation` (three float32 values) and `rotation_xyzw`
(four float32 values). Coordinate frame, units and attachment effects remain
unassigned. These are stored fields, without script-side offsets or attachment
resolution. Quaternions are not normalized or otherwise repaired; finite zero
and nonunit values remain raw values, without a geometric-validity promise.
The spatial and details snapshots preserve signed zero and finite float32
subnormals even when the update thread flushes subnormals. The paged exports
and exact-bit query filters preserve the same words. Regression tests exercise
this case with the standalone runtime's thread in flush-to-zero mode.

The Nordics, Daybreak II and Horizon profiles copy translation at Actor+0xf0/+0xf4/+0xf8
and quaternion at+0x120. Daybreak I uses+0x70/+0x74/+0x78 and+0x90 respectively;
the later offsets must not be transferred to it. Kyoto instead uses an embedded
Node at Actor+0x78, translation+0xf8/+0xfc/+0x100 and quaternion+0x128.
Its own getter, initializer and393-byte math routine establish that distinct layout.
Each has its own complete Actor constructor, two selected transform consumers and
quaternion/vector routine. For Nordics, Daybreak II, Horizon and Kyoto, separately anchored initializer and getter sequences
retain their explicit first-RET bounds; they are not registered function-family
or callable ABI proofs. Daybreak I initializes these fields inline; its executable
constructor-suffix fixture assumes normal return from two preceding string helpers.
It does not prove their exceptional paths or the full constructor ABI, and no
initializer/getter leaf sequence is invented for that profile.
Horizon additionally has five separately anchored getter/initializer sequences;
its original consumer-path checks stop before angle conversion and other callees.
Kyoto has two anchored sequences and25 original getter-table words. Its selected
consumer checks stop before angle/downstream calls; the second starts after an
unexecuted virtual call with a synthetic returned Actor and preserved output/stack
context. These selected paths do not prove whole callable transform APIs.
Original initialization establishes the component defaults;
the selected consumers read those fields and pass the copied quaternion to their
own vector routine. Private numerical checks compare that routine with
`q * vector_quaternion * conjugate(q)`, including nonunit scaling. This does not
approve a whole transform matrix, every writer or a live native call.

Full spatial copies use the [full record limits](scene-inventory.md) of
4,096 stored Actor references, 128 Scenes and depth 16. They require
exact build/type/collection pins, Framework owner,
application/Scene context and parent-first source rereads. Only12 translation
bytes and16 quaternion bytes are consumed; adjacent fields stay private.
Unknown builds/classes, nonfinite data, unreadable or observably changing sources
refuse. Checked absence is nil; an available empty Scene has an empty Actor list.

Held and nested tables are ordinary owned data. No source address or reference
survives the query. Readability, update ownership, joins and rereads do not prove
atomicity, receiver liveness, complete writer serialization or same-address ABA
exclusion. Counts include pools and imply no active/party/gameplay predicate.
Traversal order belongs to this copy and cannot identify Actors across queries
or join separately captured metadata and spatial rows.

`runtime_status.py --scene-actor-spatial` includes the copied result and paginated
transfer receipt. The independent reader is `scene_actor_spatial.py`. Shared
runner/matrix option `--with-scene-actor-spatial` / `with-scene-actor-spatial`
requires two advancing independent/API comparisons at startup and before/after
reload. Changing float bits reset the bounded sample condition; a stable mismatch
fails. Saved reports verify all six packets, exact field build, float bits,
transfer size/page counts, cache cleanup, owner/progress and case declaration.
Saved summaries emit counts and omit individual components.

```powershell
python tools/export_scene_actor_spatial.py --game ysx --pid 1234 --mod HelloFDK --output captures/spatial.json
```

The exporter takes one native snapshot and pages its already-owned serialization.
Its compact internal wire rows store seven little-endian float32 values as56
hex digits, preserving signed zero without decimal roundoff. Exported JSON exposes
numeric component arrays. The existing8192-byte pages,2MiB total, overall deadline,
exact process/build/mod identity and token-specific cleanup apply; see
[owned export lifecycle](scene-actors.md). A lost begin reply is not replayed;
cleanup reconciliation takes no new native snapshot. The ordinary console text
limit remains16KiB.

Use [saved export summaries](actor-export-summary.md) for bounded class and
distinct/duplicate component counts or duplicate-preserving value comparisons.
They preserve float bits and omit individual components; saved consistency does
not replace the fresh independent checks above or identify instances.

The typed `engine.scene_actor_spatial` binding returns Actor count, Scene count
and packed156-byte records. A record is128-byte NUL/zero-padded ASCII class text,
three translation floats and four XYZW quaternion floats. Absence is exactly one
nil; arguments are refused. Lua validates arity, counts, complete record length,
class text/padding and finite numbers.4096 records occupy638976 bytes, below the
existing1MiB typed-string bound. Other field profiles remain unsupported.

## Combined Actor details

`fdk.scene_actor_details_snapshot()` copies the stored strings, flags,
translation and quaternion for each Actor during one guarded Scene walk.
Repeated classes keep their own fields in each row. The result includes
`actor_count`, `scene_count`, `string_hashes`, `actors` and `atomic=false`.
Each row adds `translation` and `rotation_xyzw` to the
[metadata record](scene-actor-metadata.md).

```lua
if fdk.binding_kind('engine.scene_actor_details') == 'typed' then
    local snapshot = fdk.scene_actor_details_snapshot()
    for _, actor in ipairs(snapshot and snapshot.actors or {}) do
        print(actor.class_name, actor.strings[1].hex, table.unpack(actor.translation))
    end
end
```

The binding requires both exact stored-field profiles, their original code
pins, and verified owner and Scene context. Changed data refuses the whole
copy. Rows contain owned values in traversal order. Checked absence yields
nil, and an available empty Scene retains its string slot descriptors.
The typed maximum is 4096 rows at 240 bytes each, or 983040 bytes.
An optional class name selects exact matches before reading their stored
fields. The same guarded walk still checks the full Actor collection and all
class identities. A valid class name with no matches returns an available
copy with zero rows. Names use 1 to 127 printable ASCII bytes.
Use `fdk.scene_actor_details_snapshot(class_name, slot, stored_name)` to
match a stored string by its exact case-sensitive bytes. Pass nil for
`class_name` to search all pinned classes. Slots are one-based and vary by
profile. The search accepts up to 31 bytes including the empty string.
NUL bytes and unsupported slots fail. All matches are returned, including
Actors that share the same bytes. Each visited candidate's selected slot
participates in the drift checks, and the other fields are read only from
matching rows.

Use `fdk.scene_actor_details_snapshot(class_name, true)` to include the
selected class and its declared descendants. Use `(class_name, slot,
stored_name, true)` to apply both filters in the same guarded walk. Each
returned row keeps its original leaf class. The matched families come from
the [pinned ancestry catalog](scene-inventory.md). The details exporter
accepts `--include-derived` with `--class-name` and the optional stored-name
selection.

```lua
local terrain = fdk.scene_actor_details_snapshot('.?AVTerrainActor@fieldmap@ed9@@', 1, 'FieldTerrain')
```

### Browse a Scene by path

On the six copied Scene adapters, `fdk.scene_actor_page_by_path(path, first_slot,
limit, class_name)` resolves a root-to-owner path within the same copy as
the Actor page. Use a path from `query:containing_scenes()`. Each segment gives
an exact Scene class and its one-based ordinal among siblings of that class.
Pass the returned `next_slot` to continue in direct Actor slot order, including
with an exact Actor class filter.

Both index and path pages check up to 8,192 references across the tree,
with at most 4,096 direct slots in each Scene and 64 returned rows per
page. Use `fdk.scene_paths_snapshot()` to get a path when the tree exceeds
the full detail limit. A slot query rechecks the current occupant. The
same class and stored name can appear again after removal.

If the root is absent the call returns nil. A path that is missing in a
present tree yields an empty page without a Scene or a Scene index. Each
page resolves the path again. A path can select a replacement Scene after
the tree changes. The path and returned index do not confer ownership.
Each page refuses when the copied load journal advances during the query,
even if both stored Scene identifiers match.
On the pinned Kyoto Continue route, a page can still show the departing Actor
while loading is pending and then return an empty page before the field
settles. For work tied to a destination, corroborate the current Scene with
the [copied load observation](scene-loads.md#kyoto-field-manager-completions).
CurrentSceneObserver's `browse_scene_actors` accepts either a path or a
copied numeric index. Check `engine.scene_actor_page_by_path` with
`fdk.binding_kind` before supplying a path.

### Inspect a named Actor's properties

`fdk.scene_actor_query(slot, name, actor_class, scene_class)` saves an exact
stored-name selection. Both class filters are optional. Each property read
resolves the selection against one fresh copy of the Scene tree. This lets
a mod follow a name through a map change, including a different Actor which
later occupies the same role. Containing Scene indices belong to one result.

```lua
local door = fdk.scene_actor_query(1, "FieldDoor")
local declarations = door:property_schema()
local sample = door:copy_properties({"class", "position", "scene_class"})
if sample.state == "unique" then
    print(sample.values.class, sample.values.scene_class, table.unpack(sample.values.position))
end
```

The read-only fields are `class`, `position` (stored XYZ), `rotation_xyzw`,
`update_flags`, `scene_class` and `scene_index`. A missing root returns
`absent`. A present root returns `missing`, `unique` or `ambiguous` with
the number of matching stored references. Only a unique result carries
values. The two class filters compare exact decorated names. Multiple
same-class sibling Scenes can still produce an ambiguous match.

Use `query:observe_properties(names, seconds, callback, on_interruption, resume_on_read_failure)` to
sample the same selection on the owner thread. The callback receives the
current copy, the previous copy and an initial flag. It runs on the first
stable sample and when a selected value, match count or selection state
changes. A new Scene identifier or [observed load](scene-loads.md#scene-observer-baselines)
starts a fresh baseline. If either changes during a read, the optional
interruption handler runs once until sampling stabilizes. By default, a
reader error with a stable load sequence stops the copied query timer
and enters the mod log. To recover from failed copies during startup,
pass a handler and set the fifth argument to `true`. The handler takes no
arguments. The next stable copy has `initial=true` and `previous=nil`.
Callback errors still stop the timer. Sky keeps its guarded recovery
behavior. Callback values are owned copies. Polling can miss changes
between samples.

```lua
local token = door:observe_properties({"position", "update_flags"}, 0.1, function(current)
    if current.values then print(current.values.update_flags) end
end)
-- When the mod has finished watching the door:
fdk.cancel_timer(token)
```

### Inspect an Actor by its direct Scene slot

Use `fdk.scene_actor_slot_query(path, direct_slot, class_name, expected_name)`
with a Scene path and a one-based slot. The copied Scene adapters get those
slots from `fdk.scene_actor_page_by_path` and use the same property schema and
observer as a named query. The selected
slot must contain the expected concrete class. Supply exact bytes for the
first stored name to also check that field. An empty string selects an
unnamed Actor.

```lua
local page = fdk.scene_actor_page_by_path(path, 1, 8)
local row = page and page.actors[1]
if row then
    local actor = fdk.scene_actor_slot_query(path, row.slot, row.class_name)
    local sample = actor:copy_properties({"position", "update_flags"})
    if sample.values then print(table.unpack(sample.values.position)) end
end
```

Each query copies the current slot. An absent root gives `absent`. An
unresolved path, empty slot or changed class or name gives `missing`.
A match gives `unique`. A replacement with the same class and name can
satisfy the selection. Check `engine.scene_actor_page_by_path` with
`fdk.binding_kind` before creating a query. CurrentSceneObserver also
provides `inspect_actor_slot(path, slot, class_name, expected_name)`.
For saved locators, the [installed inspection client](actor-export-query.md#export-and-filter-direct-actor-slots)
also brackets the slot read with the stored Scene identifier.

On Horizon and both pinned Daybreak builds, the selected field Actor can
declare six read-only integer properties: `hp`, `max_hp`, `ep`, `max_ep`,
`cp` and `max_cp`. Check `property_schema()` on the exact slot before
selecting them. A copy can include all six values and the slot's pose in one
checked traversal of the controller, Scene slot and status row. A health-only
read continues to use the verified HP pair when the other pairs are unavailable.
ObjectProbe's `inspect_controlled_character_properties` accepts the same
property names.

On the pinned Kyoto build, the selected `.?AVActor@chara@tx2@@` slot declares
read-only integer `hp` and `max_hp`. The same traversal checks the selected
Actor's exact slot and reciprocal Battle Unit link. An unrelated slot of that
class retains pose properties while its selected HP is unavailable. The Kyoto
query has original-code and generated fixture coverage.

On both pinned Nordics builds, the selected `CPlayerActor` slot reports
read-only `hp` and `max_hp` as Lua numbers. The query verifies the exclusive
control flag, party status link and effective maximum in the same traversal
as the pose. Other PlayerActor slots report their pose while health is
unavailable. Enemy slots use `fdk.scene_actor_health_at_path()` to expose
their own stored base maximum.

A direct read raises an error when the slot still matches and a requested
property is unavailable. The observer can report an unavailable sample while
the slot has no verified status. Both Daybreak builds have offline and SDK
coverage.

On the pinned Sky builds, obtain a path and slot from a guarded Actor's
`scene_locations()` and use the same query. Check `engine.scene_actor_at_path`
with `fdk.binding_kind`. The query's `property_schema()` describes the current
Actor's verified read-only fields and `scene_class`. An empty slot gives an
empty schema. Use the schema to discover which names can be copied, including
structured `position` and `rotation_xyzw` where the Actor exposes them.

Sky `containing_scenes()` provides the exact path. Scene indices are available
through the copied Scene adapters. Sky verifies the selected guarded Actor again
after reading its properties. Its observer starts a fresh baseline after a
known Actor replacement, an interrupted read, or a changed Scene identifier.
ObjectProbe provides `inspect_scene_slot_properties`, which takes an optional
final property name array. Omitting the array returns the slot's schema.

On supported builds, an exact named slot query supplies
`query:set_property_if_current(name, expected, replacement)`. Check
`conditional_write` in `query:property_schema()`. Sky can declare character
HP, EP and CP, plus the selected player's position. Horizon can declare
CP and position for its selected field Actor. In a tree with more than
4,096 direct references, a selected Horizon slot can still report CP
through a page, but its schema disables the CP edit. The setter resolves the
slot again, checks the expected value and uses the same verified operation
as the explicit resource or position API.

Use `query:matching_slots()` to find every direct slot that matches a name
query. Each result carries the actual slot, concrete class, containing Scene
path and the exact first stored name bytes. The list follows Scene traversal
and direct-slot order. A name shared across Scenes gives `ambiguous` with
the individual locators available. An absent or missing selection has an
empty list. The copies describe the current tree and can be checked again
through the direct-slot query.

```lua
local matches = fdk.scene_actor_query(1, "FieldTerrain"):matching_slots()
for _, row in ipairs(matches.slots) do
    local actor = fdk.scene_actor_slot_query(row.path, row.direct_slot, row.class_name, row.first_name)
    local sample = actor:copy_properties({"position", "scene_index"})
    if sample.values then print(sample.values.scene_index, table.unpack(sample.values.position)) end
end
```

Check `engine.scene_actor_slot_matches` with `fdk.binding_kind` before
requesting locators from a named query. CurrentSceneObserver exposes the
same query through `landmark_slots`.

### Discover the current Scene paths

`fdk.scene_paths_snapshot()` lists the current Scene hierarchy in breadth-first
order. Each row contains an owned path, the number of direct Actor slots and,
for a child Scene, its `parent_index` within this snapshot. Paths use concrete
Scene class names and the ordinal among same-class siblings. The copy has
`atomic=false`. A checked absent root returns nil.

Use the returned paths to enumerate direct slots. ObjectProbe exposes this
call as `inspect_scene_paths()`.

Use `fdk.observe_scene_paths(seconds, callback, on_interruption)` to follow
the hierarchy and direct slot counts on owner updates. The interval is 0.01
to 60 seconds. The callback receives owned `current` and `previous` copies
and an `initial` flag. Present copies include `scene_kind` and `scene_value`.
Changing the hierarchy within one observed Scene includes the previous copy.
A changed identifier, [observed load](scene-loads.md#scene-observer-baselines),
appearance, absence or recovery from interruption starts a fresh
baseline with `previous=nil`. A verified absent root gives
`current=nil`. Cancel with `fdk.cancel_timer(token)`.

The optional interruption callback runs once per interrupted interval. Its
reason is `scene_changed` when the identifier or load sequence changes across a sample,
`scene_unavailable` when a tree has no checked identifier, or `read_failed`
when the copy fails. Polling can miss intermediate changes. Equal paths and
counts give no information about replacement Actors or Scene instances.

### List the direct slots in a Scene

`fdk.scene_actor_slots_by_path(path, first_slot, limit)` returns owned
locators usable with the shared slot query. The one-based slot range is 1
through 4096. Each page examines at most 64 physical slots. Follow `next_slot`
even if the current page has no locators. A missing Scene path returns nil.

`slot_count` describes the full vector. `examined_slots` counts the portion
examined during this call. `skipped_slots` counts empty or unverified slots
in that portion, and `truncated` marks a vector that extends beyond the
portable range. Copied Scene adapters also return their `scene_index`.
The page has `atomic=false`. Its locators and paths are owned copies.

```lua
local tree = fdk.scene_paths_snapshot()
local root = tree and tree.scenes[1]
local page = root and fdk.scene_actor_slots_by_path(root.path, 1, 16)
for _, row in ipairs(page and page.slots or {}) do
    local actor = fdk.scene_actor_slot_query(row.path, row.direct_slot, row.class_name, row.first_name)
    local sample = actor:copy_properties({"class"})
    if sample.values then print(row.direct_slot, sample.values.class) end
end
```

On the pinned Nordics builds, `fdk.scene_actor_health_at_path(path, slot,
expected_name)` reads a `CEnemyActor` in the given direct slot. Check
`fdk.binding_kind('engine.scene_actor_slot_health')` for `typed`. A present
result contains the stored float32 `current_hp`, `base_maximum_hp` and
`atomic=false`. `base_maximum_hp` is the base value before the original HUD
applies its modifiers. ObjectProbe exposes the query as `inspect_enemy_health`.
Provide the exact first stored name when using a locator from another sample.
An empty string selects an explicitly empty name. A missing Scene, wrong class,
unmatched name or absent owned status returns nil. An invalid or changing read
raises an error. The returned values have copy-local scope.

ObjectProbe provides `inspect_scene_slots` for the same page operation.

### Copy Kyoto Actor selectors and status keys

On the pinned Kyoto build, `fdk.scene_actor_keys_at_path(path, slot,
expected_name)` copies the original `actor_selector` from an exact
`.?AVActor@chara@tx2@@` in a direct slot. When the Actor has a Unit and that
Unit still links back to it, the query includes `status_key` if status storage
is present. Both fields are unsigned 32-bit integers. Check that
`fdk.binding_kind('engine.scene_actor_slot_keys')` returns `typed`.

```lua
local keys = fdk.scene_actor_keys_at_path(path, slot, expected_name)
if keys then print(keys.actor_selector, keys.status_key) end
```

Omit `expected_name` to select by path, slot and the exact Actor class. An
empty string selects an explicitly empty first name. Missing slots, wrong
classes and name mismatches return nil. An invalid or changing read raises
an error. The returned table has `atomic=false`.

The Actor resolver selects the first stored match in its admitted branches.
The separate status key can be shared through borrowed storage and can differ
from the Actor selector. Both values have copy-local diagnostic scope.
Original-code replay and generated fixtures check these cases.

### Copy a Scene slot pose across games

`fdk.copy_scene_actor_at_path(path, direct_slot, class_name, expected_name?)`
returns an owned locator with the first stored name bytes, XYZ position and
XYZW quaternion. It uses guarded Actor references on Sky and copied Scene
pages on the six other pinned builds. The portable slot range is 1 through
4096. A missing path or a slot that fails the class or optional name match
returns nil. A failed or changing read raises an error.

The result has `atomic=false`. On Sky the lookup checks the same guarded
reference again after reading its properties. A later call resolves the slot
again, so a replacement with the expected class and name can qualify.
ObjectProbe exposes the shared operation as `inspect_scene_pose`.

### Bind a slot pose for later reads

Use `fdk.bind_scene_actor_pose(path, direct_slot, class_name, expected_slot_count,
expected_name?)` when a later update must stop at the first sign that your
selection changed. Choose a row from a [slot page](#list-the-direct-slots-in-a-scene)
and pass the page's full `slot_count`. The number of rows on the page can be
much smaller.

```lua
-- At selection time, keep the reader and the initial copy.
local read, initial = fdk.bind_scene_actor_pose(
    row.path, row.direct_slot, row.class_name, page.slot_count, row.first_name)
if not read then
    print("Selection failed", initial)
    return
end

-- Call this from a later update in the same mod.
local function displacement_x()
    local pose, reason = read()
    if not pose then return nil, reason end
    return pose.position[1] - initial.position[1]
end
```

Each successful call returns a new [pose copy](#copy-a-scene-slot-pose-across-games).
Changing the input path or a returned table cannot change the reader's
selection. Omit the name to bind the first name bytes observed on the
initial read. An empty string requires an empty name. ObjectProbe exposes
the example as `bind_scene_pose(row, page.slot_count)`.

The reader takes no arguments and creates no timer. A failed check returns
`nil, reason`. All later calls return that same failure without another
lookup, even if the slot looks valid again. Select a fresh row and bind
again to resume. Use a [pose watch](#observe-a-scene-slot-pose) for periodic
samples that can start a new comparison after a gap.

| Reason | What the reader observed |
| --- | --- |
| `scene_unavailable` | The current Scene or the path's slot count was unavailable. |
| `scene_changed` | The Scene identifier changed during or between reads, or a new [loader completion](scene-loads.md#scene-observer-baselines) appeared on a build with load tracking. |
| `slot_count_changed` | The owning Scene's direct slot count differed from the supplied count. |
| `no_match` | The slot had no matching Actor with the required class and name. |
| `reference_changed` | On Sky, the guarded reference was missing or different when the reader tried to resolve it again. |
| `actor_selector_changed` | A Kyoto character in the same slot had a different selector, including a change to or from zero. |
| `read_failed` | A copy failed validation or the reader could not finish its checks. |

Invalid arguments and unavailable APIs raise errors. Use slots 1 through
4096. The full count must include the slot and can reach 16384 on Sky
or 4096 on the other builds. The exact Kyoto character class requires
its selector page. Its pose includes `actor_selector`.

These reads are non-atomic. The comparisons start at binding time, so a
change since the page was listed can go undetected. A replacement between
calls can also pass every check if it has the same observed values.
The reader exposes no native pointer and cannot establish Actor lifetime.

### Observe a Scene slot pose

`fdk.observe_scene_actor_at_path(path, direct_slot, class_name, expected_name,
seconds, callback, on_interruption?, expected_slot_count?)` reads the same
locator on owner updates.
Pass `nil` for `expected_name` to omit the name check. The interval is between
0.01 and 60 seconds. The callback receives `(current, previous, initial)` after
the first stable sample and whenever its values change. Cancel the returned
timer with `fdk.cancel_timer(token)`.

Each sample is `present`, `missing`, or `absent`. A present sample includes
`pose`. A missing sample has a current Scene identifier and a slot that did
not match. An absent sample has no current Scene identifier or slot pose.
Each sample and pose is an owned copy. A new Scene identifier, an
[observed load](scene-loads.md#scene-observer-baselines) or a known Sky
Actor replacement starts a fresh comparison with `previous=nil`.

A failed read, a changing Scene identifier or load sequence, or a pose
without a Scene identifier interrupts the comparison. The optional
interruption callback receives `read_failed`, `scene_changed` or
`scene_unavailable` once per consecutive gap. The next stable sample starts
a fresh comparison, even if the values match the last sample.

#### Check the owning Scene during a watch

Pass the owning page's `slot_count` as the last argument to skip samples
when the number of direct slots differs. Use the full count, including
empty and skipped slots. The integer must be at least `direct_slot` and
at most 4096 on the six copied adapters or 16384 on Sky. The watched
slot itself must still be within 1 through 4096.

```lua
local tree = fdk.scene_paths_snapshot()
local root = tree and tree.scenes[1]
local page = root and fdk.scene_actor_slots_by_path(root.path, 1, 16)
local actor = page and page.slots[1]
if not actor then return end  -- No verified locator on this page.
local token = fdk.observe_scene_actor_at_path(
    actor.path, actor.direct_slot, actor.class_name, actor.first_name, 0.1,
    function(current, previous, initial)
        if initial then print("Starting a comparison") end
        if current.pose then print(table.unpack(current.pose.position)) end
    end,
    function(reason) print("Watch interrupted", reason) end,
    page.slot_count)
-- Call fdk.cancel_timer(token) when the display closes.
```

The six copied adapters read the count from the same page as the pose.
Sky checks the first slot page before and after looking up the guarded
Actor, including when the name or class fails to match. A different count
interrupts the watch with `slot_count_changed`. An unavailable count or
Scene identifier gives `scene_unavailable`. Neither delivers a sample.
A stable count with a different class or name still gives `missing`.

The expected count stays fixed until you cancel the timer. If the count
returns to that value, the watch resumes with `initial=true` and
`previous=nil`. Pass `nil` for the interruption callback if you only
need this reset. Omit the count to keep the original behavior.
Equal counts can hide replacements and changes between samples.

Start with one watch and measure the cost on your target build. Each
subscription does its own work on the owner thread. Several frequent
reads can affect frame timing, particularly in a large Scene.

ObjectProbe accepts the same optional count after `seconds` in
`watch_scene_pose`. It returns the timer and a function that reads the
latest sample, interruption reason and number of delivered samples.

### Find a Kyoto character after its slot moves

Use `fdk.find_scene_actor_by_selector(path, actor_selector)` when you
know a character's selector but its direct slot may have changed.
Pass the [Scene path](#list-the-direct-slots-in-a-scene) and an unsigned
32-bit integer, including zero. The search covers only the direct
`.?AVActor@chara@tx2@@` entries of that Scene. Child Scenes have their
own slot lists.

```lua
local function locate_character(path, selector)
    if fdk.binding_kind("engine.scene_actor_by_selector") ~= "typed" then
        return nil, "unsupported"
    end
    local result = fdk.find_scene_actor_by_selector(path, selector)
    if not result then return nil, "scene_unavailable" end
    if result.state ~= "unique" then return nil, result.state end
    return result.pose, result.slot_count
end
```

A resolved Scene returns `count`, `state`, `scene_index`, `slot_count`
and `atomic = false`. The count covers all matches. The slot count
includes every direct Actor, across all classes.

| Matches | State | Pose |
| --- | --- | --- |
| 0 | `missing` | None |
| 1 | `unique` | Current direct slot, copied path, class, first name, selector, position and rotation |
| 2 or more | `ambiguous` | None |

A missing path or unavailable Scene returns `nil`. Invalid arguments
and failed consistency checks raise an error. The owner thread repeats
the selector reads for matching and nonmatching characters. It copies
the pose during the same traversal and skips the Unit and status links.

ObjectProbe exposes `find_scene_character(path, actor_selector)`.
Re-run the lookup after a change. A selector can be reused and even
a unique result cannot establish that the same Actor survived. For
an existing slot, the [pose watch](#watch-a-kyoto-character-by-selector)
can interrupt when another selector takes that slot.

### Watch a Kyoto selector across slot changes

`fdk.observe_scene_actor_by_selector(path, actor_selector, seconds,
callback, on_interruption?)` repeats the [lookup](#find-a-kyoto-character-after-its-slot-moves)
on the update owner. Use it when a character can move to a different
direct slot in the same Scene. Each poll searches all direct character
Actors in that Scene. For a known slot, the [fixed-slot watch](#watch-a-kyoto-character-by-selector)
can read a single page.

```lua
local function watch_character(path, selector)
    if type(fdk.observe_scene_actor_by_selector) ~= "function" or
       fdk.binding_kind("engine.scene_actor_by_selector") ~= "typed" then
        return nil, "unsupported"
    end
    return fdk.observe_scene_actor_by_selector(path, selector, 0.25,
        function(current, previous, initial)
            local pose = current.pose
            if not pose then
                print(current.state, current.count)
            elseif initial then
                print("Found at slot", pose.direct_slot, pose.position[1])
            else
                print("Change in X", pose.position[1] - previous.pose.position[1])
            end
        end,
        function(reason) print("Observation interrupted", reason) end)
end
```

Pass a copied Scene path, an unsigned 32-bit selector and an interval
from 0.01 through 60 seconds of update time. The watch requires the
Kyoto lookup, current Scene and Scene load bindings. Save the returned
token and call `fdk.cancel_timer(token)` when finished. The watch copies the
path at registration. Each callback gets independent tables with the
lookup fields, `scene_kind` and `scene_value`. Only `unique` has a pose.

- The first sample has `initial = true` and `previous = nil`. The same
  applies after an interruption or an observed change of Scene, load
  sequence, Scene index, direct slot count, match state, slot or first name.
- Within one comparison, a changed position, rotation or match count
  delivers both samples. Unchanged polls stay quiet. Two ambiguous
  samples can have different counts. Neither supplies a pose.
- A missing selector in a resolved Scene delivers `missing`. An unavailable
  Scene or path interrupts with `scene_unavailable`. A failed read reports
  `read_failed`. A Scene or load change during a read reports
  `scene_changed`. The optional handler runs once per gap.

ObjectProbe's `watch_scene_character(path, actor_selector, seconds)`
returns the token and a polling function. Call the function for the
latest result, interruption reason and delivery count. A gap clears
the latest result. Samples are non-atomic. Selectors can repeat, and
replacement between polls can go undetected.

### Watch a Kyoto character by selector

Use this when a cutscene can replace a character in the same Scene slot.
On the pinned Kyoto build, `fdk.copy_scene_actor_pose_with_selector(path,
direct_slot, expected_name?, expected_selector?)` reads one slot and
returns the [slot pose](#copy-a-scene-slot-pose-across-games) plus
`actor_selector`. It accepts only the exact `.?AVActor@chara@tx2@@` class.
The selector and transform come from the same checked page. This read
does not follow the Unit or look up a status key.

The slot range is 1 through 4096. Use `nil` to skip the first-name check
or `""` to require an empty first name. A selector is an unsigned 32-bit
integer, including zero. A missing path or slot, wrong class, or mismatch
on either supplied value returns `nil`. An invalid or unstable read raises
an error.

This example follows the selector first seen at a slot. Pass the path
and direct slot from a [slot listing](#list-the-direct-slots-in-a-scene).

```lua
local function watch_character(path, slot, name)
    if fdk.binding_kind("engine.scene_actor_selector_page") ~= "typed" then return end
    local first = fdk.copy_scene_actor_pose_with_selector(path, slot, name)
    if not first then return end
    return fdk.observe_scene_actor_pose_with_selector(
        path, slot, name, 0.5,
        function(current, previous, initial)
            local pose = current.pose
            if not pose then print(current.state) return end
            print(initial and "Start" or "Change", pose.actor_selector, pose.position[1])
        end,
        function(reason) print("Watch interrupted", reason) end,
        nil, first.actor_selector)
end
-- Keep the returned token and call fdk.cancel_timer(token) when done.
```

The watch takes the usual [pose callback](#observe-a-scene-slot-pose).
Its last three arguments are the optional interruption callback, expected
slot count and expected selector. A count mismatch takes precedence over
a selector mismatch. With a matching count, a wrong class or first name
gives `missing`. A different selector on an otherwise matching character
withholds the sample and reports `actor_selector_changed` once per gap.
The next match starts with `initial=true` and `previous=nil`.

Omit the expected selector to follow the slot. A change between two
sampled selectors starts a new comparison even when the poses are equal.
Two Actors can share a selector, and changes can occur between samples.
Each result is a non-atomic copy. A match cannot establish Actor lifetime.

ObjectProbe exposes `inspect_scene_pose_with_selector` with the same read
arguments. Its `watch_scene_pose_with_selector(path, slot, name, seconds,
expected_slot_count?, expected_selector?)` returns a timer token and a
function that reports the latest sample, interruption reason and sample count.

### Find Actors in a stored-coordinate radius

`fdk.scene_actor_region(center, radius, limit, class_name, path, include_derived)`
discovers Actors around an explicit XYZ point. The nonnegative radius
includes its boundary. Up to 64 locators are returned nearest first, with
equal distances in Scene traversal order. Each locator adds `position` and
`distance_squared`. The `count` reports all matches before the limit.

```lua
local nearby = fdk.scene_actor_region({0, 0, 0}, 10, 8)
if nearby then
    for _, row in ipairs(nearby.actors) do
        print(row.class_name, row.direct_slot, row.distance_squared)
    end
end
```

Pass an exact class or pass `include_derived=true` with a pinned base class
to include its descendants. A path restricts the result to its containing
Scene. An absent root returns nil. An unmatched path yields an empty result
and a nil Scene index. Distances use each Actor's stored coordinates.
Choose a Scene path for comparisons within one Scene. CurrentSceneObserver
provides `actor_region(x, y, z, radius, limit, class_name, path, include_derived)`.

### Watch a named transform

`fdk.scene_actor_transform_snapshot(slot, name, class_name)` selects exact
stored bytes and accepts an optional exact class. It returns `nil` for an
absent Scene. A present Scene returns `state` and `count`. The states are
`missing` for zero references, `unique` for one and `ambiguous` for multiple.
Only a unique result carries the leaf `actor_class`, `translation` and
`rotation_xyzw` arrays.

```lua
local token = fdk.observe_scene_actor_transform(1, 'mp_s0001', 0.25,
    function(current, previous, initial)
        if current and current.state == 'unique' then
            print(table.unpack(current.translation))
        end
    end, '.?AVTerrainActor@field@ysX@@')
-- Stop the owned timer when it is no longer needed.
fdk.cancel_timer(token)
```

The timer checks the stored Scene identifier and [observed load](scene-loads.md#scene-observer-baselines)
around each sample and skips samples where either changes. Each new load
starts a fresh comparison. The timer delivers the first stable result, then changes
in selection state, Scene information, class or stored float32 bits. The
callback receives independent copies. Each sample resolves its name again and
reports matching stored references. The results provide no persistent Actor
identity or world-space coordinate contract.

To resume after a failed transform read, pass an interruption function
after the optional class name. Use `nil` for the class to match any class.
The function receives `scene_changed` or `read_failed` once per gap. A
recovered sample has `initial=true` and `previous=nil`.

The protected Proud Nordics trial compared the unique `mp_s0001` transform
with an independent memory read. Horizon's `FieldTerrain` selection returned
two references, so each observation reported ambiguity. Both trials verified a
missing selector and cancelled both callbacks. A protected Proud Nordics trial
also matched changing poses for the named `CARNAC_YOUNG_MAN3` reference against
independent reads and verified that delivery stopped after cancellation.
Scene drift and subnormal handling have deterministic tests.

The combined path has offline validation across six pinned profiles. The
protected Adamas trials exported 49 records in original Nordics and 50 in
Proud Nordics. The independent reads agreed with the Lua copy for the
declared Terrain record in each trial, including exact float32 bits. The
loaded field also included moving records.
[Protected game tests](isolated-game-tests.md#verify-a-candidate-native-build)
The protected Daybreak II trial waited for the recorded 2,730-Actor
Montmart Bistro inventory, then independently checked the single Terrain
record and verified an empty result for an absent class. A subsequent
protected Daybreak II trial independently matched `FieldTerrain` in slot 1
and the empty string in slot 2. Looking for `fieldTerrain` in slot 1
returned zero rows.
Daybreak I at Montmart Bistro and Horizon at VAR-halla Sector each
independently matched two Terrain rows for both stored-string selections.
The protected runners waited for 1,970 and 3,721 Actor references,
respectively, before checking the combined copy and the cancellable class
observer.

`export_scene_actor_details.py` transfers one combined copy through the same
bounded pages and cache cleanup as the single-family exporters. Use an exact
process with an already loaded mod. The independent reader in
`scene_actor_details.py` can compare the export with memory reads before and
after the query. It compares float32 bits, preserves row order, and reports
an observed transition if the bracketing sources differ. A stored-name
selection checks the exact slot on eligible rows and reads the remaining fields
only for matches.

```powershell
python tools/export_scene_actor_details.py --game kyoto --pid 1234 --mod HelloFDK --output captures/details.json
python tools/export_scene_actor_details.py --game daybreak2 --pid 1234 --class-name '.?AVTerrainActor@fieldmap@ed9@@' --slot 1 --stored-name 4669656c645465727261696e --output captures/terrain.json
```

## Read the controlled character

On both pinned Nordics builds, `fdk.controlled_character_snapshot()` copies
the selected PlayerActor's stored name, unsigned name hash, translation and XYZW
quaternion. It checks that the Game root agrees with the Application-owned
reference, that the selected Actor belongs to the current Scene inventory, and
that it is the only PlayerActor in that inventory with its control flag set.
The query runs on the verified update owner and checks the original selector,
root, and flag bodies. It returns `nil` for verified absence and raises an error
if the observed references, control flags or copied fields are inconsistent.

On the pinned Horizon and both Daybreak builds, the same query reads the primary Actor selected
by the field-map Player controller. It checks the Manager, the controller's
runtime type and original getter slots, and the Actor's membership in the
current Scene tree. These three builds store the name bytes without a hash, so
`stored_name_hash` is nil. Multiple character Actors can share those bytes.

```lua
if fdk.binding_kind('engine.controlled_character') == 'typed' then
    local player = fdk.controlled_character_snapshot()
    if player then
        print(player.stored_name, table.unpack(player.translation))
    end
end
```

The table also has `scene_count` and `atomic=false`. It owns the copied values
and keeps no Actor reference. The same stored spatial semantics apply as for the
Scene inventory copy.

In both protected Adamas fields, three Lua reads of the selected ADOL reference
matched independent memory copies of the stored name, hash and all seven
spatial components. Each field continued to update between samples. Character
selection changes and absence are exercised in offline fixtures.

In Horizon's protected VAR-halla field, three Lua reads matched independent
copies of the name and all seven spatial components. The primary Actor was
one of 86 character Actors in the three-Scene inventory.

Each Daybreak adapter verifies its own controller self-reference and both
original getter slots. Offline replay covered selection, replacement, clearing
and the original consumer reading the selected Actor's position. Protected
live SDK verification is pending a quiet startup route.

### Save a player position bookmark

`fdk.player_location_snapshot()` returns `scene_kind`, `scene_value`,
three stored `position` coordinates and `atomic=false`. The Sky builds use
the current player's structured position property. The two Nordics builds,
Horizon and both Daybreak games use their selected-character pose adapters.
Kyoto has no player location adapter. Each call selects the current player.
An absent Scene identifier or player yields nil. The query raises an error
if the identifier changes during the copy. On the five controller builds with a
[Scene loader](scene-loads.md#scene-observer-baselines), a completion
during the copy also raises an error, even when the label stays the same.

Enable FieldBookmarks and run these commands in its console.

```lua
return save_field_bookmark("Inn entrance")
return table.concat(field_bookmarks(), ", ")
local sample = compare_field_bookmark("Inn entrance")
return sample.coordinate_distance, table.unpack(sample.delta)
```

Each file records the exact build, Scene identifier and three coordinates.
Saved names survive mod reload. Comparison requires the same build and
Scene label. The delta points from the current stored coordinates to the
bookmark. Its length uses the game's stored units. Scene instances,
attachment frames and physical travel distance can differ even if the
stored label matches.

On Sky and Horizon, `return_to_field_bookmark("Inn entrance")` submits a conditional
move for the guarded current player. FieldBookmarks checks the saved build
and Scene, resolves the player through its Scene slot, and compares the
current coordinates before submitting. A result of `state='submitted'`
means the original placement operation was called. Compare the bookmark
again after an owner update to see the resulting position. The game's ground
placement can adjust the resulting height.

### Track one player selection

Use `fdk.bind_player_location()` to measure movement across updates while
the original selection still passes its checks. It returns a zero-argument
reader and an initial [location copy](#save-a-player-position-bookmark).
On a supported build, a failed first check returns `nil, reason`.
Calling this function on Kyoto raises an error because the player
adapter is unavailable.

```lua
local read, start = fdk.bind_player_location()
if not read then
    print("Cannot select a player", start)
    return
end

-- Call from a later update in the same mod.
local function displacement()
    local current, reason = read()
    if not current then return nil, reason end
    local a, b = start.position, current.position
    return {b[1] - a[1], b[2] - a[2], b[3] - a[3]}
end
```

The reader creates no timer. Each successful call returns a fresh table.
Editing a copy leaves the selection unchanged. After a failed check, every
later call returns the same `nil, reason` without reading the game again.
Bind again to start a new measurement.

| Reason | What stopped the read |
| --- | --- |
| `scene_unavailable` | No current Scene identifier was available. |
| `scene_changed` | The identifier changed, or the loader reported a new completion during or between reads. |
| `player_unavailable` | The adapter could not select a player. |
| `selection_changed` | The selected locator changed, or the guarded Sky Actor was no longer the current player. |
| `slot_count_changed` | The selected Actor's Scene had a different number of direct slots on Nordics, Daybreak or Horizon. |
| `reference_changed` | The guarded Sky Actor reference was no longer current. |
| `read_failed` | A required read failed or returned invalid data. |

Both Nordics games, both Daybreak games and Horizon copy the selection
and pose in one checked traversal. The reader compares the Scene path,
direct slot, class, first stored name and direct slot count. It also checks
the loader sequence, including failed loads. Sky checks the map ID and
the guarded Actor's status and selection around each position copy.
These observations are non-atomic. A switch and return between calls or
a replacement with identical observed values can escape detection.

In FieldBookmarks, `local compare, first = bind_field_bookmark("Inn entrance")`
binds the player when you start comparing. Call `compare()` for another
comparison with `saved`, `current`, `delta` and `coordinate_distance`.
The reader uses the saved point it loaded at binding and returns the same
failure reasons as the player reader. The bookmark still requires a valid
file for this build and Scene. Binding never moves the player.

### Rotate a vector using copied values

On all eight pinned builds, `fdk.rotate_vector(rotation_xyzw, vector)`
calls the game's quaternion-vector routine on private copies of its two inputs.
It returns a new three-component vector. For a quaternion `q` and direction
`v`, it computes the vector part of `q * (v, 0) * conjugate(q)`. A zero
quaternion yields zero and a nonunit quaternion scales the result. Translation
does not enter this calculation.

Kyoto uses its own 393-byte function. Its original-code tests verify private input
and output extents, returned destination, preserved registers and 40 numerical
cases. Kyoto has offline call coverage. ActorAxes also accepts a copied rotation
directly through `rotation_axes(actor.rotation_xyzw)`.

```lua
if fdk.binding_kind('engine.rotate_vector') == 'typed' and
   fdk.binding_kind('engine.controlled_character') == 'typed' then
    local character = fdk.controlled_character_snapshot()
    if character then
        local axis = fdk.rotate_vector(character.rotation_xyzw, {1, 0, 0})
        print(table.unpack(axis))
    end
end
```

Both arguments must be plain arrays of finite, exactly representable float32
components. The call checks the update owner, original routine and active
Framework callback. A malformed input, unmasked floating-point exception mode
or nonfinite result raises an error. The routine uses the thread's arithmetic
mode and the adapter restores its floating-point status. The installed editor
declaration is `include/fdkss/vector_rotation.lua`.

In Horizon's VAR-halla field, five live calls matched independent quaternion
arithmetic. Both Nordics builds passed the same five calls with ADOL in Adamas.
Three exercised identity, zero and a nonunit quaternion. Two used
the selected character's independently read rotation to transform basis vectors.

The ActorAxes example accepts a stored Actor name and an optional exact class.
Use `actor_axes(name, class_name)` in the mod console. A unique match returns
the three rotated basis vectors as `x`, `y` and `z`. Missing and ambiguous
selections report their matching counts. An absent Scene returns nil.

### Watch the controlled character

`fdk.observe_controlled_character(seconds, callback)` samples this selection
on the update owner. The callback receives `current, previous, initial`.
After the first stable sample it runs when the name, optional hash, Scene
identity, Scene count or any stored float32 pose bits change. A verified
absence is delivered as nil. A refused read or changing Scene leaves the
previous sample intact. Call `fdk.cancel_timer(token)` to stop sampling.
The callback owns both snapshots. Characters with identical copied fields
cannot be distinguished by this observer.

### Read current health

On the pinned Horizon build, `fdk.controlled_character_health_snapshot()`
copies `current_hp` from the selected field Actor's party status row. Pass
`true` to include the `maximum_hp` used by the original status gauge. Both
are integers. The copy also includes `stored_name`, `scene_count` and
`atomic=false`. A verified absent selection returns `nil`.

Horizon checks the status wrapper's Actor back-reference, the exact manager
table and row, and the row's stored key against the selected Actor. A read
outside that contract raises an error. Check `engine.controlled_character_health_i32`
with `fdk.binding_kind` before use. CurrentSceneObserver provides
`watch_selected_health`, which returns the observer timer and a function for
reading the latest sample, callback count and interruption state.

Horizon and both pinned Daybreak builds also support `fdk.player_resources()`. It copies `hp`, `max_hp`,
`ep`, `max_ep`, `cp` and `max_cp` together from the verified selected
character's savedata row. The game stores all three maxima. The call returns
`nil` for a verified absent selection or status row. CurrentSceneObserver's
`player_resource_report()` displays the current values. The shared
`fdk.observe_player_resources()` observer records selected-player samples
and interruptions. Horizon has a live field baseline. Both Daybreak builds
have original-code, fixture and SDK coverage. Daybreak II's status plate
refreshes derived values before display. FDKss observes the stored row as it
stands at the sampled owner update. [Record selected resources](combat-observations.md#sample-the-selected-players-resources)

Both pinned Daybreak builds expose the same integer API. Each adapter uses
its own savedata manager, character key and first matching status row.
Daybreak I also checks the idle save lock when copying the row. Daybreak II
requires a direct key match and refuses the original resolver's data-table
aliases. Both builds have original-code, fixture and SDK coverage.

On both pinned Nordics builds, `fdk.controlled_character_health_snapshot()`
copies the selected party character's `current_hp` as a float32 value. The
result includes `stored_name`, `stored_name_hash`, `scene_count` and
`atomic=false`. It returns `nil` when the Scene or selection is absent.

The status reference must agree with the same Actor and status in exactly one
Game party row. The source must be the party-owned CStatus for the selected
member. Other status links or changing source fields cause the query to raise
an error. By default the operation copies the four-byte current-health field.

Three protected Lua reads in each Adamas fixture returned ADOL at 157 HP.
Independent memory copies on both sides of each read agreed on the exact
float32 bits on both Nordics builds.

```lua
if fdk.binding_kind('engine.controlled_character_health') == 'typed' then
    local player = fdk.controlled_character_health_snapshot()
    if player then
        print(player.stored_name, player.current_hp)
    end
end
```

Pass `true` to `fdk.controlled_character_health_snapshot(true)` to also read
`maximum_hp`. Each build uses its own pinned float32 calculation with current
party inputs and the extra-status record selected by the active mode. Original
Nordics uses one configuration scale. Proud Nordics also applies two caps and
requires party status kind 1. The query raises an error if a required source
changes or the layout lies outside that scope.
Calling without the argument continues to use the current-health path.
Each protected Adamas run matched 157 for both values in three exact float32
comparisons. The maximum comparisons included the populated bonus records.

`fdk.controlled_party_member_snapshot(true)` also returns `character_id`
and `party_row` in the same guarded copy. The selected Actor and its borrowed
status must match one of the three party rows, and its ID (1 or 2) must be
unique and agree with the status. The row is zero-based and can change when
the party changes. The copy gives a mod the game's current selection without
inferring it from a name. `fdk.observe_controlled_party_member` takes the same
arguments as the health observer and also delivers changes in either identifier.

Use `fdk.party_member_snapshot(id, include_maximum)` to inspect either
materialized party member by game ID 1 or 2. The copy includes the member's
stored name, hash, current HP, current party row, Scene count and a
`controlled` boolean. Pass `true` for effective maximum HP. A missing row or
a row without a materialized Actor returns `nil`. An inconsistent row,
borrowed status or Scene membership raises an error. Each call resolves its
own selection, so two calls can describe different updates.

To locate either materialized member, call `fdk.party_member_snapshot(id,
false, true)`. The third argument adds the containing Scene index, three
translation components and four XYZW rotation components from the same
guarded traversal. Use the index within this copy. The second argument still
controls maximum HP independently. The NordicsParty example exposes
`show_party()` and `show_party(true)` to also print positions.

To follow a specific member when control changes, call
`fdk.observe_party_member(id, seconds, callback, include_maximum, on_interruption)`.
The callback receives owned current and previous samples and an initial flag.
Changing control or party row triggers a callback even when HP stays constant.
A stable missing member yields nil. An inconsistent read breaks the comparison,
optionally invokes the interruption callback, and makes the next stable sample
initial. In the NordicsParty console, `token = watch_party_member(2)` prints
changes for member 2. End the subscription with `fdk.cancel_timer(token)`.

### Watch the selected character's health

`fdk.observe_controlled_character_health(seconds, callback, include_maximum)`
delivers the first stable sample and then changes in the Scene, selected name,
or copied health bits. Each callback receives independently owned current and
previous samples. A verified absence is `nil`. Inconsistent reads are skipped.
The interval ranges from 0.01 to 60 seconds on the verified update owner.
The protected original Nordics test received one initial callback and then
verified silence across further owner updates after cancellation. Offline
tests cover changed HP, signed zero, absence and inconsistent observations.

Pass a fourth callback to receive one notification when reads become
inconsistent. Its next stable sample has `initial=true` and `previous=nil`,
including when the health value is unchanged. The NordicsHealthJournal
example uses this callback to distinguish a failed observation from a
verified absence. Each selected-character row retains the stored name bytes
and exact current and maximum HP float32 bytes. To seal one run, use
`python tools/combat_observations.py record FDKss.log health.jsonl --session field --nordics-health 1`.
The `timeline` command decodes those values for inspection. Changes between
timer ticks and combat attribution remain unknown.

```lua
local token = fdk.observe_controlled_character_health(0.1, function(current, previous, initial)
    if current then
        print(current.stored_name, current.current_hp, current.maximum_hp)
    end
end, true)

-- Cancel when the mod no longer needs the observation.
fdk.cancel_timer(token)
```

## Finding the Scene that contains a match

On a runtime exposing `engine.scene_actor_tree_details`, use the ordinary detail
filters to get each Actor's containing Scene in the same guarded traversal.

```lua
local result = fdk.scene_actor_tree_details_snapshot(nil, 1, "ADOL")
if result then
    for _, actor in ipairs(result.actors) do
        local scene = result.nodes[actor.scene_index]
        print(actor.scene_index, scene.class_name, actor.translation[1])
    end
end
```

Node indices start at one and apply only to this copy. Each node counts all its
direct Actor references. The snapshot's Actor count counts matches. A present
Scene with zero matches returns the complete tree and an empty Actor array.

### Find nearby Actors in the same Scene

`fdk.nearby_scene_actors(slot, name, limit, class_name)` finds an exact stored
name in one indexed copy, then ranks other references in its containing Scene
by squared distance between their stored translations. The optional exact
class filters the neighbors. A unique anchor returns its copied record, its
Scene, the total matching neighbors and up to 64 ranked records. Equal
distances retain the original traversal order. Missing or ambiguous anchors
return their match count. An absent Scene returns nil.

```lua
local around = fdk.nearby_scene_actors(1, "ADOL", 4)
if around and around.state == "unique" then
    for _, row in ipairs(around.neighbors) do
        print(row.actor.class_name, row.distance_squared)
    end
end
```

Stored references can include inactive pools. Distance is in the stored
coordinate frame. The query performs a bounded full Scene traversal and is
intended for on-demand inspection. In the ActorAxes example,
`nearby_actor_axes(name, class_name, limit)` also rotates the three basis
vectors for each returned neighbor on builds with verified vector rotation.

`fdk.scene_actor_pair_distance(slot, first_name, second_name)` measures two
distinct stored names in one traversal. Both names use the same string slot.
Only matching references have their transforms copied. For a unique pair in
one Scene, `delta` points from the first stored translation to the second and
`distance` and `distance_squared` use that Scene's coordinate frame.
The result includes both match counts. A missing name, duplicate match or
pair in different Scenes yields `missing`, `ambiguous` or `different_scenes`.
An absent Scene yields nil. In ActorAxes, call
`measure_landmarks(first_name, second_name)` for a formatted measurement.

## Look up a position by exact stored name

`fdk.scene_actor_position_snapshot(name, class_name)` selects a stored Actor
name and an optional exact decorated class. On Sky it queries the Scene
collection and copies declared Actor position properties. On the non-Sky
adapters it selects the first stored name slot and copies the stored translation.
The result reports `missing`, `unique` or `ambiguous` and the matching count.
A unique match has a three-component `position` and the leaf `actor_class`.
An absent Scene returns nil. Indices, units and coordinate frames belong to
the selected adapter. A matching name on a subsequent frame can refer to a
different Actor.

The exact Sky1 and Sky2 routines each passed 128 original-code numerical
cases. In Sky2 Krone Trail and Horizon VAR-halla, ActorAxes transformed three
basis vectors from independently read player orientations. The nonunit input
also matched independent quaternion arithmetic. Use `player_axes()` in
ActorAxes for the selected character on builds with a verified pose source.

### Find the Scene containing the selected character

On both Nordics builds, both Daybreak builds and Horizon,
`fdk.controlled_character_scene_snapshot()` returns the selected character's
copied pose and `scene_path` in a single traversal. The path runs from the
root through the Scene that directly contains the Actor. Each node has its
class, depth, direct Actor count, parent index and its own one-based index.
Indices distinguish same-class siblings within this copy. They can change
after a transition. A verified absence returns nil.

In the CurrentSceneObserver console, run `return player_scene_path()` for the
class names and indices.

On those same builds, `fdk.controlled_character_slot()` copies an exact Scene
locator. It identifies the selected Actor's direct slot and first stored name
in the traversal, including its containing Scene's same-class sibling ordinal.
Pass those four fields to `fdk.scene_actor_slot_query()` to inspect supported
properties. ObjectProbe's `inspect_controlled_character_properties(properties)`
does this for a property array or, with no argument, returns the slot schema.
Verified absence returns nil. Resolve the locator again on a later update or
after a Scene transition.

### Find Actors near the selected player

`fdk.nearby_player_actors(class_name, limit)` accepts an exact decorated
Actor class and a limit from 1 to 64. It copies the selected character and
matching Actors from the same containing Scene. The selected Actor is excluded
even when several Actors have the same stored name. Each row contains the
first stored name, translation, squared distance and one-based Actor slot in
that Scene. Equal distances follow slot order. `total` counts all matches
before the limit. A missing player yields nil.

In the CurrentSceneObserver console on Horizon, run
`return nearby_player_report(".?AVActor@chara@ed9@@", 5)` to list up to five
nearby character Actors. Distances use the stored game coordinates. Scene
slots apply only to the current copy.

### Watch a saved area

Call `fdk.observe_player_region(center, radius, seconds, callback, on_failure)`
with a center returned by `fdk.player_location_snapshot()`. It copies the
Scene identifier and coordinates. The callback receives the current state,
previous state and an initial-sample flag. It runs on the first sample,
on changes of state and when a new comparison starts. The watch follows
the current player. Use a [bound reader](#track-one-player-selection)
to stop on a detected selection change.

Within the same Scene, the states are `inside` and `outside`. The boundary
counts as inside. A different Scene produces `other_scene`, missing location
data produces `unavailable`, and a Scene change during a read produces
`transition`. On Nordics, Daybreak and Horizon, a loader completion during
a read also produces `transition`. When the sequence differs from the last
stable sample, the next stable result has `initial=true` and `previous=nil`,
even for another `inside` result on the same map. A read error cancels the
timer and invokes the optional failure callback. Movement between samples
can go unobserved.

In FieldBookmarks, save a location with `save_field_bookmark("Inn")`. Run
`watch = watch_field_bookmark("Inn", 5)` to print changes within five stored
coordinate units. Stop with `fdk.cancel_timer(watch)`.

### Locate a named waypoint from the player

On the pinned Nordics, Daybreak and Horizon builds,
`fdk.player_waypoint(class_name, name)` checks the first stored name of
exact-class Actors directly in the selected player's Scene. It excludes the
player. The name filter runs before distance ranking, so a farther landmark
can be found among many others of the same class. Names are case-sensitive
byte strings of up to 31 bytes.

The result reports the match count and state. A unique waypoint includes the
two copied positions, target-minus-player XYZ delta, straight-line distance
in stored units, and target slot in this copy. Missing and ambiguous targets
have no direction or distance. An absent player returns nil. FieldBookmarks
offers `field_waypoint(class_name, name)` to print the measurement.

Stored positions can include parked or inactive Actors. Use a game's verified gameplay state when a mod needs an active destination or a walkable route.

### Disambiguate named Actors by their containing Scenes

Call `query:containing_scenes()` to list the Scenes containing a name match.
Each row gives a Scene index in this copy, its number of matches, and a
root-to-owner path. Each path segment names the class and its one-based
ordinal among children of that class under the same parent.

In CurrentSceneObserver, `local r = landmark_scenes("FieldTerrain", terrain_class)`
returns the matching paths. Pass a row's `path` as the third argument to
`inspect_landmark`, or as the fourth argument to `fdk.scene_actor_query`.
A scoped query copies the path and resolves it anew on each property read.
When a path disappears the query reports a missing match. Reordering
same-class siblings can select a different Scene. Multiple matching Actors
within one Scene still yield an ambiguous result.
