---@meta
---@class FDKSceneActorDetailsRecord : FDKSceneActorMetadataRecord
---@field translation number[] Three stored float32 components.
---@field rotation_xyzw number[] Four stored float32 components in XYZW order.
---@class FDKSceneActorDetailsSnapshot
---@field actor_count integer Stored reference count, including pools.
---@field scene_count integer
---@field string_hashes boolean[] Hash availability for each stored string slot.
---@field actors FDKSceneActorDetailsRecord[] Copy-local order.
---@field atomic false
---@overload fun(class_name: string?, slot: integer, stored_name: string): FDKSceneActorDetailsSnapshot?
---@overload fun(class_name: string, include_derived: boolean): FDKSceneActorDetailsSnapshot?
---@overload fun(class_name: string, slot: integer, stored_name: string, include_derived: boolean): FDKSceneActorDetailsSnapshot?
---@param class_name? string Exact stored class name, with 1 to 127 printable ASCII bytes.
---@return FDKSceneActorDetailsSnapshot? snapshot Nil for an absent Scene. A selection with no matching records yields an empty Actor array in a present Scene.
function fdk.scene_actor_details_snapshot(class_name) end

---@class FDKSceneIndexedActor : FDKSceneActorDetailsRecord
---@field scene_index integer One-based containing node in this copy.
---@class FDKSceneActorTreeDetails : FDKSceneActorDetailsSnapshot
---@field actors FDKSceneIndexedActor[]
---@field nodes FDKSceneTreeNode[] All Scenes, including those without matches.
---@overload fun(class_name: string?, slot: integer, stored_name: string): FDKSceneActorTreeDetails?
---@overload fun(class_name: string, include_derived: boolean): FDKSceneActorTreeDetails?
---@overload fun(class_name: string, slot: integer, stored_name: string, include_derived: boolean): FDKSceneActorTreeDetails?
---@param class_name? string Exact stored class name, with 1 to 127 printable ASCII bytes.
---@return FDKSceneActorTreeDetails? snapshot Nil for an absent Scene. A selection with no matching records yields an empty Actor array in a present Scene.
function fdk.scene_actor_tree_details_snapshot(class_name) end

---@class FDKScenePageActor : FDKSceneIndexedActor
---@field slot integer One-based direct Actor slot within this Scene copy.
---@param scene_index integer One-based Scene tree index.
---@param first_slot integer First direct Actor slot, 1..4096.
---@param limit integer Maximum Actors to copy, 1..64.
---@param class_name? string Return only this exact decorated class and preserve each matching Actor's direct slot.
---@param include_derived? boolean Include classes whose pinned ancestry contains class_name.
---@return {scene_index:integer,scene:FDKSceneTreeNode?,first_slot:integer,actors:FDKScenePageActor[],next_slot:integer?,atomic:false}? page Nil when the root is absent. A missing node has no scene or Actors.
function fdk.scene_actor_page(scene_index, first_slot, limit, class_name, include_derived) end

---@param path FDKScenePathPart[] Root through containing Scene, using exact class and same-class sibling ordinal.
---@param first_slot integer First direct Actor slot, 1..4096.
---@param limit integer Maximum Actors to copy, 1..64.
---@param class_name? string Return only this exact decorated class and retain direct slots.
---@param include_derived? boolean Include classes whose pinned ancestry contains class_name.
---@return {scene_index:integer?,scene:FDKSceneTreeNode?,first_slot:integer,actors:FDKScenePageActor[],next_slot:integer?,atomic:false}? page Nil when the root is absent. An unmatched path has empty Actors and no Scene.
function fdk.scene_actor_page_by_path(path, first_slot, limit, class_name, include_derived) end

---@class FDKNearbySceneActor
---@field actor FDKSceneIndexedActor
---@field index integer Stored Actor reference index in this copy.
---@field distance_squared number Squared separation of stored translations.
---@class FDKNearbySceneActors
---@field state 'missing'|'unique'|'ambiguous'
---@field anchor_count integer
---@field anchor? FDKSceneIndexedActor Present for a unique named anchor.
---@field scene? FDKSceneTreeNode Containing Scene of a unique anchor.
---@field neighbors? FDKNearbySceneActor[] Nearest stored references in the same Scene, excluding the anchor.
---@field total? integer Number of matching neighbors before applying the limit.
---@field atomic false
---@param slot integer One-based stored name slot used to select the anchor.
---@param name string Exact stored bytes of the anchor name.
---@param limit integer Maximum neighbors to return, 1 through 64.
---@param class_name? string Optional exact decorated class for neighbors.
---@return FDKNearbySceneActors? snapshot Nil if the Scene is absent.
function fdk.nearby_scene_actors(slot, name, limit, class_name) end

---@class FDKSceneActorPairDistance
---@field state 'missing'|'ambiguous'|'different_scenes'|'unique'
---@field first_count integer
---@field second_count integer
---@field scene_index? integer Containing node in this copy.
---@field delta? number[] Second stored translation minus first.
---@field distance_squared? number
---@field distance? number
---@field atomic false
---@param slot integer One-based name slot for both Actors.
---@param first_name string Exact stored bytes.
---@param second_name string Different exact stored bytes.
---@return FDKSceneActorPairDistance? snapshot Nil when the Scene is absent.
function fdk.scene_actor_pair_distance(slot, first_name, second_name) end

---@class FDKSceneActorTransformSnapshot
---@field state 'missing'|'unique'|'ambiguous'
---@field count integer Matching stored references.
---@field scene_count integer
---@field slot integer
---@field stored_name string
---@field class_name? string Selected exact class filter.
---@field actor_class? string Leaf class of the unique match.
---@field translation? number[] Three stored float32 components of the unique match.
---@field rotation_xyzw? number[] Four stored float32 components of the unique match.
---@field scene_kind? string Scene identity kind in a timer sample.
---@field scene_value? string|integer Scene identity value in a timer sample.
---@field atomic false

---@param slot integer One-based stored string slot.
---@param name string Exact stored bytes.
---@param class_name? string Optional exact stored class name.
---@return FDKSceneActorTransformSnapshot? snapshot Nil for an absent Scene.
function fdk.scene_actor_transform_snapshot(slot, name, class_name) end

---@param slot integer One-based stored string slot.
---@param name string Exact stored bytes.
---@param seconds number Owner timer interval.
---@param callback fun(current: FDKSceneActorTransformSnapshot?, previous: FDKSceneActorTransformSnapshot?, initial: boolean)
---@param class_name? string Optional exact stored class name.
---@param on_interruption? fun(reason:'scene_changed'|'read_failed') Report one gap and resume with a fresh baseline.
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_scene_actor_transform(slot, name, seconds, callback, class_name, on_interruption) end

---@class FDKSceneQueryProperty
---@field name string
---@field type 'string'|'vector3'|'quaternion'|'integer'
---@field writable false
---@field conditional_write boolean Applies to declared exact named slot edits.
---@class FDKScenePathPart
---@field class_name string Exact Scene class.
---@field ordinal integer One-based position among same-class children of this parent. The root is 1.
---@class FDKSceneActorLocator
---@field path FDKScenePathPart[] Root through the containing Scene.
---@field direct_slot integer One-based direct slot in that Scene.
---@field class_name string Concrete Actor class.
---@field first_name string Exact first stored name bytes. The bytes can be empty or non-UTF-8.
---@class FDKSceneActorQuery
---@field containing_scenes fun(self:FDKSceneActorQuery):{state:string,count:integer,scenes:{index:integer,count:integer,path:FDKScenePathPart[]}[],atomic:false}
---@field matching_slots fun(self:FDKSceneActorQuery):{state:string,count:integer,slots:FDKSceneActorLocator[],atomic:false}
---@field property_schema fun(self:FDKSceneActorQuery):FDKSceneQueryProperty[] The selected field slot can declare integer HP, EP and CP pairs on supported builds.
---@field observe_properties fun(self:FDKSceneActorQuery,names:string[],seconds:number,callback:fun(current:FDKSceneQuerySample,previous:FDKSceneQuerySample?,initial:boolean),on_interruption?:fun(),resume_on_read_failure?:boolean):integer Set true with an interruption handler to retry failed copies. Cancel with fdk.cancel_timer.
---@field copy_properties fun(self:FDKSceneActorQuery,names:string[]):{state:'absent'|'missing'|'ambiguous'|'unique',count:integer,values:table?,atomic:false} Only a unique match supplies values.
---@field set_property_if_current? fun(self:FDKSceneActorQuery,name:string,expected:integer|number[],replacement:integer|number[]):FdkSceneActorResourceResult|{state:'submitted'|'value_changed'|'selection_changed',submitted?:boolean,previous?:number[],atomic:false} Exact named slots on supported builds.
---@class FDKSceneQuerySample
---@field state 'absent'|'missing'|'ambiguous'|'unique'|'unavailable' Unavailable means a present slot lost a requested property.
---@field count integer
---@field values? table Selected properties of a unique match.
---@field scene_kind? string
---@field scene_value? string
---@field atomic false
---@param slot integer One-based stored name slot.
---@param name string Exact stored bytes in that slot.
---@param class_name? string Exact Actor class.
---@param scene_class? string|FDKScenePathPart[] Exact containing class or root-to-owner class and sibling path.
---@return FDKSceneActorQuery query Resolves against the current tree on every read.
function fdk.scene_actor_query(slot,name,class_name,scene_class) end

---@param path FDKScenePathPart[] Root through containing Scene, using exact class and same-class sibling ordinal.
---@param direct_slot integer One-based direct Actor slot, 1 through 4096.
---@param class_name string Expected concrete Actor class in that slot.
---@param expected_name? string Exact slot-1 stored bytes. Pass an empty string to require an unnamed Actor.
---@return FDKSceneActorQuery query Reads the current slot on each query. The selected Nordics PlayerActor exposes number-valued hp and max_hp. Check conditional_write before submitting an edit.
function fdk.scene_actor_slot_query(path,direct_slot,class_name,expected_name) end

---@class FDKSceneActorLocatorPage
---@field first_slot integer First examined slot requested by the caller.
---@field slot_count integer Total slots in the copied Scene vector.
---@field examined_slots integer Number of slots examined for this page.
---@field skipped_slots integer Omitted empty or unverified slots.
---@field next_slot? integer First remaining slot in the portable range.
---@field scene_index? integer Containing index on copied Scene adapters.
---@field slots FDKSceneActorLocator[]
---@field truncated boolean True when the vector extends beyond slot 4096.
---@field atomic false
---@param path FDKScenePathPart[]
---@param first_slot integer One-based slot from 1 through 4096.
---@param limit integer Maximum physical slots to examine, from 1 through 64.
---@return FDKSceneActorLocatorPage? page Nil for an absent or missing path.
function fdk.scene_actor_slots_by_path(path,first_slot,limit) end

---@class FDKSceneActorSlotPose : FDKSceneActorLocator
---@field position number[] Three stored XYZ components.
---@field rotation_xyzw number[] Four stored quaternion components.
---@field atomic false
---@param path FDKScenePathPart[]
---@param direct_slot integer One-based direct slot, 1 through 4096.
---@param class_name string Expected concrete Actor class.
---@param expected_name? string Exact first stored name bytes.
---@return FDKSceneActorSlotPose? snapshot Owned values, or nil when the slot has no match.
function fdk.copy_scene_actor_at_path(path,direct_slot,class_name,expected_name) end

---@class FDKSceneActorSlotSample
---@field state 'present'|'missing'|'absent'
---@field scene_kind? string
---@field scene_value? string
---@field pose? FDKSceneActorSlotPose Present only when the slot matches.
---@field atomic false
---@param path FDKScenePathPart[]
---@param direct_slot integer One-based direct slot, 1 through 4096.
---@param class_name string Expected concrete Actor class.
---@param expected_name string|nil Exact first stored name bytes, or nil to omit the check.
---@param seconds number Interval between 0.01 and 60 seconds.
---@param callback fun(current:FDKSceneActorSlotSample,previous:FDKSceneActorSlotSample?,initial:boolean)
---@param on_interruption? fun(reason:'scene_changed'|'scene_unavailable'|'read_failed'|'slot_count_changed')
---@param expected_slot_count? integer Owning Scene's full direct slot count, from direct_slot to 4096 (16384 on Sky).
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_scene_actor_at_path(path,direct_slot,class_name,expected_name,seconds,callback,on_interruption,expected_slot_count) end

---@alias FDKPoseFailure 'scene_changed'|'scene_unavailable'|'slot_count_changed'|'no_match'|'actor_selector_changed'|'read_failed'
---@class FDKBoundActorPose : FDKSceneActorSlotPose
---@field actor_selector? integer Only for a Kyoto character.
---@alias FDKPoseReader fun():(FDKBoundActorPose?,FDKPoseFailure?)

---Recheck this slot on each call. Any failed check permanently expires the reader.
---@param path FDKScenePathPart[]
---@param direct_slot integer One-based direct slot, 1 through 4096.
---@param class_name string Exact concrete Actor class.
---@param expected_slot_count integer Full direct slot count of the owning Scene.
---@param expected_name? string Exact first name bytes. Omit to bind the first observed name.
---@return FDKPoseReader? read Nil if there was no initial match or a check failed.
---@return FDKBoundActorPose|FDKPoseFailure initial_or_reason
function fdk.bind_scene_actor_pose(path,direct_slot,class_name,expected_slot_count,expected_name) end

---@class FDKSceneActorRegionMatch : FDKSceneActorLocator
---@field position number[] Three stored float32 components.
---@field distance_squared number Squared separation in stored coordinate units.
---@param center number[] Three finite coordinates.
---@param radius number Nonnegative and finite. The boundary is included.
---@param limit integer Maximum returned matches, from 1 through 64.
---@param class_name? string Decorated Actor class.
---@param path? FDKScenePathPart[] Optional path restricting the containing Scene.
---@param include_derived? boolean Include classes whose pinned ancestry contains class_name.
---@return {actors:FDKSceneActorRegionMatch[],count:integer,scene_index:integer?,atomic:false}? result Nil if the root is absent. Count includes all matches before applying the limit.
function fdk.scene_actor_region(center,radius,limit,class_name,path,include_derived) end
