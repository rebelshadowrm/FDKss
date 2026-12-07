---@meta
---@class FDKEnemyActorHealth
---@field current_hp number Original current HP float32.
---@field base_maximum_hp number Stored base maximum HP before the HUD's modifiers.
---@field atomic false

---@param path {class_name:string,ordinal:integer}[] Current Scene path from the Scene inventory.
---@param slot integer One-based direct slot from 1 to 4096.
---@param expected_name? string Optional exact first stored name, including the empty name.
---@return FDKEnemyActorHealth? snapshot Owned HP values for a verified Nordics enemy slot. Nil for a missing or unsupported receiver.
function fdk.scene_actor_health_at_path(path, slot, expected_name) end
