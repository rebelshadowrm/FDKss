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
