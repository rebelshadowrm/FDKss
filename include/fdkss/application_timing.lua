---@meta
---@class FDKApplicationTiming
---@field update_counter integer Native uint32 counter; wraps and is not a persistent frame identity.
---@field delta_seconds number Last native Application update argument; not wall-clock elapsed time.
---@field reported_fps number Native reciprocal of the last step above its threshold; may be historical.
---@class FDK
local fdk={}
---@return FDKApplicationTiming timing Copied non-atomic values on the pinned original Nordics build only.
function fdk.application_timing_snapshot() end
return fdk
