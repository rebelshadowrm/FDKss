---@meta
-- Editor declarations only; the runtime supplies the actual implementation.
---@class FDKApplicationStateSnapshot
---@field state_id integer Game-specific copied ID; not a gameplay readiness predicate.

---@class FDK
local fdk = {}

---Requires game.capabilities.application_state. No arguments or engine references.
---@return FDKApplicationStateSnapshot|nil
function fdk.application_state_snapshot() end
---@param seconds number Sampling interval in 0.01..60 seconds.
---@param callback fun(current: FDKApplicationStateSnapshot?, previous: FDKApplicationStateSnapshot?, initial: boolean)
---@return integer timer Cancellable with fdk.cancel_timer; callback values are independent copies.
function fdk.observe_application_state(seconds, callback) end

return fdk
