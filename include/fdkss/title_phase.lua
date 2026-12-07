---@class FDKTitlePhase
---@field samples integer Observer publication sequence; not an engine generation.
---@field stack_position integer Native inline title record index, 0 through 3.
---@field state_id integer Copied pre-dispatch title state, 0 through 25.
---@field requested_state_id integer Copied requested title state, 0 through 25.
---@field frame_count integer Copied pre-dispatch counter, saturating at 2147483640.
---@field age_milliseconds integer Elapsed monotonic time since entry observation; can become stale after title exit.
---@field update_thread integer Native title update thread, which can differ from the Framework owner.

---@return FDKTitlePhase? last Owned last completed observation, or nil before capture. Pinned Daybreak I only.
function fdk.title_phase_snapshot() end
