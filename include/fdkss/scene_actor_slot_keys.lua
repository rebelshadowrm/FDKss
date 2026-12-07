---@class FDKSceneActorSlotKeys
---@field actor_selector integer Copied 32-bit selector used by Kyoto's original Actor lookup.
---@field status_key? integer Copied row key while an attached Unit and status are present.
---@field atomic false

---@param path {class_name:string,ordinal:integer}[] Copied path to the containing Scene.
---@param slot integer One-based direct slot in the Scene.
---@param expected_name? string Exact first stored name bytes.
---@return FDKSceneActorSlotKeys? keys Nil for a missing slot, different Actor type or name mismatch.
function fdk.scene_actor_keys_at_path(path, slot, expected_name) end
