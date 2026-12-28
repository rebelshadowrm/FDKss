---@class FDKSceneActorSelectorResult
---@field state 'unique'|'missing'|'ambiguous'
---@field count integer Number of matching character Actors in this Scene.
---@field scene_index integer Containing Scene in this copy only.
---@field slot_count integer All direct Actor slots in the Scene.
---@field pose? FDKSceneActorSelectorPose Only for a unique match. Selectors can be reused.
---@field atomic false

---@param path FDKScenePathPart[] Exact Scene path, excluding its descendants.
---@param actor_selector integer Unsigned 32-bit Kyoto Actor selector, including zero.
---@return FDKSceneActorSelectorResult? result Nil if the Scene is unavailable.
function fdk.find_scene_actor_by_selector(path,actor_selector) end

---@class FDKSceneActorSelectorObservation: FDKSceneActorSelectorResult
---@field scene_kind string
---@field scene_value string

---Search this Scene again on each tick. A change of slot starts a fresh comparison.
---@param path FDKScenePathPart[] Exact Scene path, excluding its descendants.
---@param actor_selector integer Unsigned 32-bit Kyoto Actor selector, including zero.
---@param seconds number Interval between 0.01 and 60 seconds.
---@param callback fun(current:FDKSceneActorSelectorObservation,previous:FDKSceneActorSelectorObservation?,initial:boolean)
---@param on_interruption? fun(reason:'scene_changed'|'scene_unavailable'|'read_failed')
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_scene_actor_by_selector(path,actor_selector,seconds,callback,on_interruption) end
