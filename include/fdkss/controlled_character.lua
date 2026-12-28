---@meta
---@class FDKControlledCharacterSnapshot
---@field stored_name string Stored name bytes from the selected character Actor.
---@field stored_name_hash integer? Unsigned stored name hash on the Nordics builds.
---@field scene_count integer
---@field translation number[] Three stored float32 components.
---@field rotation_xyzw number[] Four stored float32 components in XYZW order.
---@field scene_kind? string Scene identity kind in an observer sample.
---@field scene_value? string|integer Scene identity value in an observer sample.
---@field atomic false

---@return FDKControlledCharacterSnapshot? snapshot Nil for verified absence. Available on the pinned Nordics, both Daybreak games and Horizon builds.
function fdk.controlled_character_snapshot() end

---@class FDKCharacterSceneNode: FDKSceneTreeNode
---@field index integer One-based index of this node in the same traversal.
---@class FDKControlledCharacterScene: FDKControlledCharacterSnapshot
---@field scene_index integer Index of the containing Scene in this copy.
---@field scene_path FDKCharacterSceneNode[] From root through the containing Scene.
---@return FDKControlledCharacterScene? snapshot Nil when the selected character is absent.
function fdk.controlled_character_scene_snapshot() end

---@return FDKSceneActorLocator? locator An owned selector for the current controlled character, or nil when absent. Resolve it again before use.
function fdk.controlled_character_slot() end

---@class FDKPlayerNeighbor
---@field scene_slot integer One-based Actor slot in the containing Scene, local to this copy.
---@field stored_name string Stored bytes from the first name slot.
---@field translation number[] Three stored float32 coordinates.
---@field distance_squared number Squared distance from the selected character.
---@class FDKPlayerNeighborhood: FDKControlledCharacterScene
---@field class_name string Requested exact Actor class.
---@field total integer All matching neighbors before applying the limit.
---@field neighbors FDKPlayerNeighbor[] Nearest first. Equal distances are ordered by Scene slot.
---@param class_name string Exact decorated Actor class in this build.
---@param limit integer Maximum rows to return, from 1 to 64.
---@return FDKPlayerNeighborhood? snapshot Nil if the selected character is absent.
function fdk.nearby_player_actors(class_name,limit) end

---@param class_name string Exact decorated Actor class.
---@param name string Exact first stored name (up to 31 bytes).
---@return {state:'unique'|'missing'|'ambiguous',count:integer,scene_index:integer,target_slot:integer?,player_position:number[]?,target_position:number[]?,delta:number[]?,distance:number?,atomic:false}? waypoint Nil when the selected player is absent. Coordinates are only supplied for a unique match in the player's direct Scene.
function fdk.player_waypoint(class_name,name) end

---@param seconds number Owner timer interval from 0.01 to 60 seconds.
---@param callback fun(current: FDKControlledCharacterSnapshot?, previous: FDKControlledCharacterSnapshot?, initial: boolean)
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_controlled_character(seconds, callback) end

---@class FDKPlayerLocation
---@field scene_kind 'map_id'|'name'|'path'
---@field scene_value string Stored Scene identifier around the position read.
---@field position number[] Three coordinates in the game's stored units.
---@field atomic false

---@return FDKPlayerLocation? location Nil when the Scene identifier or selected player is absent.
function fdk.player_location_snapshot() end

---@alias FDKPlayerLocationFailure 'scene_changed'|'scene_unavailable'|'selection_changed'|'slot_count_changed'|'player_unavailable'|'read_failed'
---@alias FDKPlayerLocationReader fun():(FDKPlayerLocation?,FDKPlayerLocationFailure?)
---Each call checks the same observed Scene load, player locator and direct slot count.
---A failed check permanently expires this reader. A new binding selects the current player.
---@return FDKPlayerLocationReader? read
---@return FDKPlayerLocation|FDKPlayerLocationFailure initial_or_reason
function fdk.bind_player_location() end

---@alias FDKRegionState 'inside'|'outside'|'other_scene'|'unavailable'|'transition'
---@param center FDKPlayerLocation Scene and position are copied at registration.
---@param radius number Inclusive radius in stored game units.
---@param seconds number Sampling interval from 0.01 to 60 seconds.
---@param callback fun(current:FDKRegionState,previous:FDKRegionState?,initial:boolean) A changed load sequence starts a new comparison.
---@param on_failure? fun(reason:string)
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_player_region(center,radius,seconds,callback,on_failure) end
