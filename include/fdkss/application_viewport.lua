---@meta
-- Kyoto-only copied presentation rectangle before renderer scaling.
-- Availability must be checked through game.capabilities.application_viewport.
---@class FDKApplicationViewport
---@field x integer
---@field y integer
---@field width integer
---@field height integer
---@class FDK
local fdk = {}
---@return FDKApplicationViewport? viewport Non-atomic copy; nil before dimensions are initialized.
function fdk.application_viewport_snapshot() end
---@param seconds number Sampling interval in 0.01..60 seconds.
---@param callback fun(current: FDKApplicationViewport?, previous: FDKApplicationViewport?, initial: boolean)
---@return integer timer Cancellable with fdk.cancel_timer; callback values are independent copies.
function fdk.observe_application_viewport(seconds, callback) end
return fdk
