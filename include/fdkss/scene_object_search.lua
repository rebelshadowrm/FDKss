---@meta

---@class FdkSceneObjectDescription
---@field class_name string Decorated class on the selected Sky build.
---@field name string Copied stored Actor name bytes.

---@class FdkSceneObjectSearchCopy
---@field records FdkSceneObjectDescription[]
---@field truncated boolean At least one further matching Actor was observed.

---@param limit? integer Default 64, from 1 to 256.
---@param class_filter? string Literal case-sensitive substring or exact decorated class with include_derived.
---@param name_filter? string Literal case-sensitive name substring.
---@param include_derived? boolean
---@return FdkSceneObjectSearchCopy copy
function fdk.copy_scene_objects(limit, class_filter, name_filter, include_derived) end

---@class FdkPlayerSceneActor: FdkPropertyReceiver
---@field reference_status fun(self:FdkPlayerSceneActor):"current"|"expired"|"not_member"|"type_changed"|"unavailable"
---@field is_current_player fun(self:FdkPlayerSceneActor):boolean Resolves the Scene reference again. Expired references raise an error.
---@field set_player_position_if_current fun(self:FdkPlayerSceneActor,expected:number[],replacement:number[]):FdkPlayerPositionResult Requires this Actor to resolve to the current player on the update owner.

---@return FdkPlayerSceneActor? actor Guarded reference to the player found in the supported Sky Scene collection.
function fdk.current_player_actor() end
