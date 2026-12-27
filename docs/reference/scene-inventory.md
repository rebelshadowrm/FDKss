# Copied Scene class inventory

Use `fdk.scene_actor_page(scene_index, first_slot, limit)` to inspect up to
64 direct Actors in stored order. Each row gives the one-based direct slot,
class, flags, stored name fields, translation and quaternion. The result
includes the containing Scene and `next_slot` if there are more Actors.
A missing root returns nil. A Scene index outside the current tree yields
an empty page with a nil `scene`. A first slot beyond the current Actor count
yields an empty page with the Scene still present. Counts and indices belong
to the current read and can change between pages.

In CurrentSceneObserver, run `return browse_scene_actors(2, 1, 8)` to
display the first eight Actors in Scene 2 and the next slot.

Pass a decorated class as the fourth argument to return up to the requested
number of matches in that Scene. Each result keeps its actual direct slot.
For example, `browse_scene_actors(2, 1, 8, ".?AVEventBox@fieldmap@ed9@@")`
lists Horizon event boxes in Scene 2. Pass the returned `next_slot` to
continue from the first remaining match. Nil means that the current tree
contained no more matches. Each page reads the tree again.

Pass `true` as the fifth argument to include the base class and descendants
from the pinned ancestry catalog. The result keeps each Actor's concrete class
and direct slot. Both `fdk.scene_actor_page` and
`fdk.scene_actor_page_by_path` accept the option. On Horizon,
`browse_scene_actors(1, 1, 8, ".?AVActor@fdk@@", true)` browses the root
Scene across Actor classes.

Both pinned Nordics builds, Daybreak I/II, Horizon and Kyoto expose `fdk.scene_inventory_snapshot()` through the
`scene_inventory` capability. It returns owned class/count data from the selected
main Scene and its bounded child tree. It exposes no object address, handle,
instance ID, property write or game-method call:

```lua
if fdk.call("game.capabilities"):find('"scene_inventory":true', 1, true) then
    local inventory = fdk.scene_inventory_snapshot()
    if inventory then
        for _, row in ipairs(inventory.classes) do
            print(row.class_name, row.count)
        end
    end
end
```

The table contains `actor_count`, `scene_count`, `classes` and `atomic=false`.
Each class row has `class_name` and `count`; names are decorated RTTI type names,
sorted without duplicates. Counts sum to `actor_count`. Held tables and nested
rows are ordinary Lua data; editing them changes only the copy. A valid empty
Scene has zero Actors, one Scene and an empty class list. A checked missing Scene
returns nil. Malformed, unreadable or observably changing storage refuses the
query rather than becoming an empty result.

Use `fdk.scene_tree_snapshot()` to find which Scenes hold the stored
references. Its `nodes` array begins with the main Scene and follows children
in breadth-first order. Each row gives the Scene class, depth, direct Actor
count and one-based `parent_index`. The main Scene has depth zero and no parent.
The indices belong to that copy. The direct counts sum to the tree's
`actor_count`. Check `fdk.binding_kind('engine.scene_tree')` on the attachment.

Use `fdk.scene_tree_snapshot(true)` to discover the exact Actor classes in
each Scene. Every node gains a `classes` array of `class_name` and `count`
rows in decorated-name order. Counts cover direct references in that node.
Empty Scenes have an empty list. All counts and nodes come from one checked
traversal. In CurrentSceneObserver, `return scene_actor_classes(1)` lists
the classes in the root Scene. Pass another one-based index for a child.

On pinned Nordics and Proud Nordics, pass `true` as the second argument to
include `actor_group_count` on every node. Each value counts the stored group
directory entries for that Scene. A zero means the directory was empty. The
option checks up to 4,096 entries across the tree and returns owned counts.
`actor_count`, Actor class counts and slot queries still describe direct Actors.

```lua
if fdk.binding_kind('engine.scene_tree_groups') == 'typed' then
    local tree = fdk.scene_tree_snapshot(false, true)
    if tree then
        for index, scene in ipairs(tree.nodes) do
            print(index, scene.actor_count, scene.actor_group_count)
        end
    end
end
```

Pass `true, true` to get both direct class counts and group directory counts
in one traversal. Omitting the second argument leaves `actor_group_count`
absent.
Original traversal and teardown check the group directory at `+0x1a8` in
Nordics and `+0x118` in Proud Nordics. Generated fixtures check populated and
empty directories and refuse malformed or changing descriptors and entries.
Two protected Lua samples per build matched independent reads of an empty
Adamas group directory. Populated directories have fixture coverage.

Pass `'members'` as the second argument to also copy
`actor_group_member_counts`. The array holds the number of stored Actor slots
in each group, in one-based directory order. An empty directory has an empty
array. This option verifies the original `SceneGrid` receiver and its vector
descriptor for each group. It checks at most 4,096 slots across the tree.
The snapshot gives counts without reading individual group member records.

```lua
if fdk.binding_kind('engine.scene_tree_group_members') == 'typed' then
    local tree = fdk.scene_tree_snapshot(false, 'members')
    if tree then
        for scene_index, scene in ipairs(tree.nodes) do
            for group_index, count in ipairs(scene.actor_group_member_counts) do
                print(scene_index, group_index, count)
            end
        end
    end
end
```

Original factory, teardown and named `SceneGrid::AddActor` bodies pin the
receiver and member vector at `+0x50`. Populated groups have generated
fixture coverage. Both protected Adamas runs returned empty member lists on
two updates. A changed or unfamiliar receiver refuses the member selection.
Use `true` to copy the directory counts on their own.

In the protected Horizon field, the main Scene held 3,549 Actor references and
its two children held 8 and 164. In original Nordics, one Scene held all 49.
For each game, three Lua snapshots matched independent reads of the same field
before and after the call. The six non-Sky layouts also have offline coverage.

These are **stored references**, including inactive pools. Both observed Nordics title
scenes contained Player-class objects, and contained more references than the
selected loaded saves. Class presence and totals therefore supply no gameplay,
party-size, active-object or loading-success predicate. They do not make
`fdk.find_objects`, Actor handles, property/VM APIs or arbitrary calls available
on these games. Those [object APIs](engine-api.md) retain their separate scope.

The copier reads pointer/count/capacity at Scene `+0x30/+0x38/+0x40`, except
Kyoto's independently proved `+0x158/+0x160/+0x168` descriptor.
Proud Nordics, Daybreak I/II and Horizon children use `+0x48/+0x50`; original Nordics uses `+0xd8/+0xe0`.
Kyoto children use `+0x170/+0x178`.

Only the child pointer/count pair consumed by the original recursion is read;
no unproved child capacity field is used. Profile-specific Scene tables, 32
Actor class tables per Nordics build,22 for Daybreak I,23 each for Daybreak II/Horizon
or25 for Kyoto, and RTTI data are checked. Original update virtual slots
differ between builds; this operation invokes none of them. Unknown classes,
builds and profiles remain refused.


Nordics roots use their exact static CApp storage. Daybreak I/II instead check their
own dynamic fieldmap Manager roots/tables and Manager+8 self-links. Daybreak I
uses Scene member+0xe8 and22 Actor tables; Daybreak II uses+0x128 and23. Each
has two Scene type tables. The same descriptor offsets
are independently proved from each build's constructor, registration, reserve,
update and teardown bodies. Daybreak I's original update reads Actor flags+0x1a8
and uses virtual slot+0x40; Daybreak II reads+0x18c and uses+0x48. Their child
update calls use+0x40. This copier reads neither those flags nor names.
The separate [name/raw-flag API](scene-actors.md) remains Nordics-only.


Horizon independently uses Manager root/table/self-link and Scene member+0x148,
with23 Actor/two Scene type tables. Its registration passes Scene+0x30 to an own
append helper, which uses relative count+8/capacity+0x10 and inlines allocation,
copy, free and publication. Its update calls an own flag accessor; this API reads
no flag field and invokes none of those methods. A separate incomplete static
path remains rejected and is not evidence for the copied inventory contract.

Kyoto separately checks its dynamic fieldmap Manager root/table/self-link and
Scene member `+0x198`, with25 Actor/two Scene type tables. Its selected registration
path reads that Scene member, forms `Scene+0x158`, checks relative count+8 and
capacity+0x10, reserves storage, stores the pointer and then increments count.
Two frozen caller paths load the pinned Manager root before registration. Its
reserve copies count*8 bytes and invokes descriptor cleanup before publishing
the new pointer/capacity. The update reads Actor flags+0x190 and uses virtual
Actor slot+0x40/child slot+0x38; this API reads no flags and invokes no game method.
A separate removal path is retained as rejected append evidence. These selected
paths do not establish all producers, exceptional paths or receiver lifetime.

On the six copied adapters, inventory, ungrouped tree and path snapshots
can inspect **8,192 direct references across the tree**. Each Scene can
hold up to 4,096 direct references. To browse a larger tree, take a path
from `fdk.scene_paths_snapshot()` and request [Actor pages](scene-actor-spatial.md#browse-a-scene-by-path)
of up to 64 rows. Each page checks the entire tree, including unselected
registrations. A later page can see different occupants.

Full Actor, metadata, spatial and detail copies, unpaged searches and
queries that include groups still require at most 4,096 direct references
across the tree. A class filter on a full copy does not reduce that cost.
All these operations retain the limits of 128 Scene nodes, depth 16 and
primary array capacity 1,048,576. Duplicate references, repeated/cyclic Scenes and invalid
descriptor bounds refuse. Parent-first rereads check consumed descriptors,
pointer arrays, vtables and RTTI data. Queries also require the established
Framework owner, exact application context, owned scene-hook context and pinned
complete constructor, registration, reserve, update and clear bodies.

Reserve releases old storage before publishing its replacement. Selected clear
paths invoke virtual slot0 with argument1 before clearing slots and resetting
the count. That call ordering alone does not prove deletion of every receiver;
Kyoto's base table begins with an accessor, so its callee behavior remains
unresolved. Readability, a worker
join, owner execution and rereads do not establish liveness, all-writer exclusion,
atomicity or same-address reuse safety. No receiver is retained after the copy.
Selected Nordics acceptance cases contain one Scene. The selected Daybreak I
save exercised83 Scenes and1970 stored Actor references across reload; its title
case had an available empty Scene. Original-code and synthetic boundaries cover
additional refusal cases. These observations do not establish broad live-state
coverage or activity/party semantics.

`runtime_status.py --scene-inventory` adds a supported/available/snapshot section.
Shared core tests use `--with-scene-inventory`, or matrix option
`with-scene-inventory`, for two advancing API/native comparisons at startup and
on both sides of reload. The independent reader is `tools/scene_inventory.py`.
Source changes reset consecutive samples; stable disagreements fail. The saved
auditor checks six packets, schemas, sums, owner/progress and matrix declarations.
Historical receipt consistency is separate from fresh native acceptance.

The independent reader checks a class name once per distinct vtable within each
query, then checks that metadata observation again during its final reread. Every
object's vtable is still read and reread, including later objects of the same
class. No metadata cache survives a query. This reduces repeated external RTTI
reads on large inventories without turning copied references into live handles.

The typed `engine.scene_inventory` binding returns three values: Actor count,
Scene count and zero or more132-byte little-endian records (uint32 count followed
by a128-byte NUL-terminated, zero-padded ASCII class name). At most32 class rows
are returned. Absence is exactly one nil. The Lua wrapper rejects extra arguments,
wrong arity, malformed padding/text, duplicate/unsorted names and inconsistent
totals before returning owned data. See [game tests](game-tests.md).

`fdk.scene_actor_class_ancestry(class_name)` copies the pinned catalog's names
from the requested class through its direct and indirect bases. It returns nil
for a class outside that catalog. The lookup uses the original compiler
metadata for each build, so it can describe a class with no live instances.
The returned names describe ancestry and grant no receiver or cast operation.

`fdk.observe_scene_actor_class(class_name, seconds, callback, include_derived, on_interruption)`
watches a class count on those same pinned builds. The default counts the
exact class. Pass `true` as the fourth argument to include classes whose
pinned ancestry contains the requested name. The callback receives owned
current and previous values and an `initial` flag. An available Scene with
zero matching records reports `count = 0`. An absent inventory reports nil.
The copied Scene identifier brackets the inventory. A change between those
reads skips the sample. Equal samples within a baseline do not repeat the
callback. A new [observed load](scene-loads.md#scene-observer-baselines)
starts a fresh baseline, even for an unchanged count. Pass a fifth argument
to receive `scene_changed` or `read_failed` once per interruption and resume
after a failed copy. With no handler, a failed copy in a stable load stops
the timer. Cancel the returned token with `fdk.cancel_timer`.
The protected Proud Nordics test checked one Terrain match and an empty
class during advancing owner updates, then verified both cancellations.

```lua
local token = fdk.observe_scene_actor_class('.?AVTerrainActor@field@ysX@@', 0.25,
    function(current, previous, initial)
        if current then print(current.scene_value, current.count) end
    end)
```

```lua
local token = fdk.observe_scene_actor_class('.?AVActor@fdk@@', 0.25,
    function(current)
        if current then print(current.count) end
    end, true)
```

## Sample Nordics boss Actor presence

The two pinned Nordics builds expose `fdk.nordics_boss_actor_snapshot()`.
It reports whether the original boss Actor predicate matches an exact
enemy entry in the current field Scene. The copy checks that the original
predicate uses the same root as the accepted field Scene. It follows
direct Actor slots, typed SceneGrid member slots and child Scenes.

```lua
if fdk.binding_kind('engine.nordics_boss_actor') == 'typed' then
    local snapshot = fdk.nordics_boss_actor_snapshot()
    if snapshot then print(snapshot.present) end
end
```

The owned result contains `present` and `atomic=false`. The predicate
requires condition `0x35` and a nonzero setup byte on the exact enemy
class. A checked absent field Scene returns nil. A changing or unfamiliar
root, group, Actor or condition tree raises an error. The copy checks up
to 4,096 Actor slots across both direct and grouped storage.

Both original visitors have generated matches in direct, grouped and
child Scene entries. The installed diagnostic twice matched an independent
false result in protected Adamas fields on each build. Natural boss
appearance, encounter progress and exit remain pending live verification.
