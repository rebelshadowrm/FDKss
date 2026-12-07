---@meta
---@class FDKFrameworkTiming
---@field clamped_step_seconds number Stored float32 step after the selected producer's reciprocal-denominator clamp.
---@field scaled_step_seconds number Stored clamped step multiplied by the native scale.
---@field smoothed_step_seconds number Stored ring statistic multiplied by the native scale. Daybreak I/II and Kyoto use a float32 mean. Horizon uses a float32 median.
---@field time_scale number Stored finite float32 multiplier, not a verified writable clock control.
---@field history_next integer Next slot in the native ring. Wraps after slot 15 on Daybreak I/II and Kyoto or slot 29 on Horizon.
---@field history_count integer Stored ring population. Saturates at 16 on Daybreak I/II and Kyoto or 30 on Horizon.
---@field atomic false Copies do not establish atomicity, owner advancement or wall-clock accuracy.
---@class FDK
local fdk={}
---@return FDKFrameworkTiming timing Owned finite copies for the separately pinned Daybreak I/II, Horizon and Kyoto profiles. Kyoto requires a populated ring.
function fdk.framework_timing_snapshot() end
return fdk
