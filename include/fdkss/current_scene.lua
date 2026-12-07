---@class FDKCurrentScene
---@field kind 'path'|'name' Nordics/Kyoto stored full path or Horizon/Daybreak stored normalized name.
---@field value string Owned printable ASCII identifier, at most255/31 bytes respectively.
---@field atomic false Non-atomic field observation; no load-success, gameplay or object-lifetime guarantee.

---@return FDKCurrentScene? snapshot Nil for a verified absent root or empty stored identifier.
function fdk.current_scene_snapshot() end

---@param seconds number Sampling interval in0.01..60 seconds.
---@param callback fun(current:FDKCurrentScene?,previous:FDKCurrentScene?,initial:boolean)
---@return integer token Cancel with fdk.cancel_timer; lifecycle cleanup cancels it automatically.
function fdk.observe_current_scene(seconds,callback) end
