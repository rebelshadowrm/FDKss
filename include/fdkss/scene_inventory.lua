---@class FDKSceneClassCount
---@field class_name string Pinned decorated RTTI class name, not an object name or handle.
---@field count integer Stored references with this class in the sampled tree.

---@class FDKSceneInventory
---@field actor_count integer Total stored Actor references including inactive pools, up to 8192.
---@field scene_count integer Sampled main/child Scene nodes, at most 128.
---@field classes FDKSceneClassCount[] Independent owned records sorted by class name.
---@field atomic false No liveness, identity, gameplay-readiness or retained-reference guarantee.

---@return FDKSceneInventory? snapshot Nil only for checked absent Scene; malformed/changing reads refuse.
function fdk.scene_inventory_snapshot() end

---@class FDKSceneTreeNode
---@field class_name string Decorated Scene class name.
---@field parent_index? integer One-based parent in this copy. Absent for the main Scene.
---@field depth integer The main Scene has depth zero.
---@field actor_count integer References stored directly in this Scene, up to 4096.
---@field classes? FDKSceneClassCount[] Direct Actor counts by class when requested.
---@field actor_group_count? integer Stored Actor group directory entries when requested on a supported build.
---@field actor_group_member_counts? integer[] Stored member slot counts for typed SceneGrid objects, in group directory order.

---@class FDKSceneTree
---@field nodes FDKSceneTreeNode[] Scenes in breadth-first order.
---@field actor_count integer Up to 8192 direct references across all nodes, or 4096 when groups are requested.
---@field scene_count integer Number of copied nodes.
---@field atomic false

---@param with_classes? boolean Include each Scene's direct Actor counts grouped by exact class.
---@param with_groups? boolean|'members' `true` requests directory counts. `'members'` also requests typed grid member counts.
---@return FDKSceneTree? snapshot Nil for checked absence.
function fdk.scene_tree_snapshot(with_classes, with_groups) end

---@class FDKScenePathEntry
---@field path {class_name:string,ordinal:integer}[] Root through this Scene.
---@field parent_index? integer Index of the parent within this snapshot.
---@field slot_count integer Number of physical slots stored directly in this Scene.
---@class FDKScenePathsSnapshot
---@field scenes FDKScenePathEntry[] Owned paths in breadth-first order.
---@field scene_count integer
---@field atomic false
---@return FDKScenePathsSnapshot? snapshot Nil when the current Scene is absent.
function fdk.scene_paths_snapshot() end

---@class FDKScenePathsObservation : FDKScenePathsSnapshot
---@field scene_kind 'path'|'name'|'map_id' Stored Scene identifier kind.
---@field scene_value string Stored Scene identifier for this comparison.
---@param seconds number Owner timer interval from 0.01 to 60 seconds.
---@param callback fun(current:FDKScenePathsObservation?, previous:FDKScenePathsObservation?, initial:boolean)
---@param on_interruption? fun(reason:'scene_changed'|'scene_unavailable'|'read_failed')
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_scene_paths(seconds, callback, on_interruption) end

---@param class_name string Exact decorated RTTI name from the pinned Scene inventory catalog.
---@return string[]? ancestry Owned leaf-to-base names, or nil for an unlisted class.
function fdk.scene_actor_class_ancestry(class_name) end

---@class FDKSceneClassObservation : FDKSceneClassCount
---@field scene_count integer
---@field scene_kind? 'path'|'name' Stored identifier representation when present.
---@field scene_value? string Stored Scene identifier when present.
---@field atomic false

---@param class_name string Exact stored class name, with 1 to 127 printable ASCII bytes.
---@param seconds number Poll interval in the range 0.01 to 60 game seconds.
---@param callback fun(current: FDKSceneClassObservation?, previous: FDKSceneClassObservation?, initial: boolean)
---@param include_derived? boolean Count classes whose pinned ancestry names the requested class. Defaults to false.
---@param on_interruption? fun(reason:'scene_changed'|'read_failed') Report one gap and resume with a fresh baseline.
---@return integer token Pass to fdk.cancel_timer to stop observation.
function fdk.observe_scene_actor_class(class_name, seconds, callback, include_derived, on_interruption) end
