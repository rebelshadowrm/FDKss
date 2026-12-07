---@meta

---@class FDKSceneIdentity
---@field kind 'map_id'|'path'|'name' The adapter's stored identifier representation.
---@field value string Owned printable ASCII identifier.
---@field atomic false

---@return FDKSceneIdentity? snapshot Nil when the selected reader reports an absent or empty identifier.
function fdk.scene_identity() end

---@param seconds number Sampling interval in 0.01..60 seconds.
---@param callback fun(current:FDKSceneIdentity?,previous:FDKSceneIdentity?,initial:boolean)
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_scene_identity(seconds, callback) end
