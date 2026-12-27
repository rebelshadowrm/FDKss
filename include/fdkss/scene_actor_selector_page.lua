---@class FDKSceneActorSelectorPose: FDKSceneActorSlotPose
---@field actor_selector integer Kyoto's stored unsigned 32-bit selector. Values can repeat.

---@param path FDKScenePathPart[] Copied path to the containing Scene.
---@param direct_slot integer One-based direct slot, 1 through 4096.
---@param expected_name? string Exact first stored name bytes.
---@param expected_selector? integer Require this unsigned 32-bit Actor selector.
---@return FDKSceneActorSelectorPose? pose Nil for a missing or mismatched Kyoto character.
function fdk.copy_scene_actor_pose_with_selector(path,direct_slot,expected_name,expected_selector) end

---@class FDKSceneActorSelectorSample
---@field state 'present'|'missing'|'absent'
---@field scene_kind? string
---@field scene_value? string
---@field pose? FDKSceneActorSelectorPose Present only when the slot matches.
---@field atomic false
---@param path FDKScenePathPart[]
---@param direct_slot integer One-based direct slot, 1 through 4096.
---@param expected_name string|nil Exact first stored name bytes, or nil to omit the check.
---@param seconds number Interval between 0.01 and 60 seconds.
---@param callback fun(current:FDKSceneActorSelectorSample,previous:FDKSceneActorSelectorSample?,initial:boolean)
---@param on_interruption? fun(reason:'scene_changed'|'scene_unavailable'|'read_failed'|'slot_count_changed'|'actor_selector_changed')
---@param expected_slot_count? integer Expected full direct slot count of the owning Scene.
---@param expected_selector? integer On mismatch, interrupt instead of following a different selector.
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_scene_actor_pose_with_selector(path,direct_slot,expected_name,seconds,callback,on_interruption,expected_slot_count,expected_selector) end
