---@meta
---@class FDKSceneActorPosition
---@field state 'missing'|'unique'|'ambiguous'
---@field count integer Exact matching stored references.
---@field stored_name string Exact name bytes; first stored slot on tree-detail adapters.
---@field actor_class? string Decorated class on a unique match.
---@field position? number[] Three stored position components on a unique match.
---@field atomic false

---@param name string Exact stored bytes, at most 31 bytes.
---@param class_name? string Optional exact decorated class.
---@return FDKSceneActorPosition? snapshot Nil when the selected Scene is absent.
function fdk.scene_actor_position_snapshot(name, class_name) end

---@param expected number[] Current XYZ from a fresh selected-player copy.
---@param replacement number[] Requested XYZ.
---@return FdkPlayerPositionResult result Check engine.set_player_position_if_current on the attached build.
function fdk.set_player_position_if_current(expected, replacement) end

---@param locator FDKSceneActorLocator The exact current selected slot from controlled_character_slot.
---@param expected number[] Current XYZ from a fresh selected-player copy.
---@param replacement number[] Requested XYZ.
---@return {state:'submitted'|'value_changed'|'selection_changed',submitted?:boolean,previous?:number[],atomic:false} result Pinned Horizon field operation.
function fdk.set_scene_actor_position_if_current(locator, expected, replacement) end

---@class FDKFieldOrientation
---@field yaw number Controller yaw in radians.
---@field rotation_xyzw number[] Four stored float32 quaternion components.
---@field atomic? false Present on a copied sample.

---@return FDKFieldOrientation orientation Copied pair for the selected Horizon Field Actor in the supported upright mode.
function fdk.controlled_character_orientation_snapshot() end

---@param locator FDKSceneActorLocator The exact current selected slot from controlled_character_slot.
---@param expected FDKFieldOrientation A fresh copy of the current pair.
---@param replacement FDKFieldOrientation A consistent upright yaw and quaternion pair.
---@return {state:'submitted'|'value_changed'|'selection_changed',submitted?:boolean,previous?:FDKFieldOrientation,atomic:false} result Pinned Horizon field operation.
function fdk.set_scene_actor_orientation_if_current(locator, expected, replacement) end
