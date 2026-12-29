---@class FDKCurrentScene
---@field kind 'path'|'name' Nordics/Kyoto stored full path or Horizon/Daybreak stored normalized name.
---@field value string Owned printable ASCII identifier, at most 255/31 bytes respectively.
---@field atomic false Non-atomic field observation; no load-success, gameplay or object-lifetime guarantee.

---@return FDKCurrentScene? snapshot Nil for a verified absent root or empty stored identifier.
function fdk.current_scene_snapshot() end

---@param seconds number Sampling interval in 0.01..60 seconds.
---@param callback fun(current:FDKCurrentScene?,previous:FDKCurrentScene?,initial:boolean)
---@param on_interruption? fun(reason:'read_failed'|'scene_changed') Opt in to recovery and fresh baselines after observed loads. Omit to cancel on a read error.
---@return integer token Cancel with fdk.cancel_timer; lifecycle cleanup cancels it automatically.
function fdk.observe_current_scene(seconds,callback,on_interruption) end
