---@class FDKSceneLoad
---@field sequence integer Completion sequence for observed bounded paths, not an engine generation.
---@field path string Owned printable ASCII native input identifier/path, at most 255 bytes; not necessarily the normalized stored scene name.
---@field succeeded boolean Native loader result; does not establish gameplay readiness.

---@return FDKSceneLoad? last Last completed observation, or nil before one was captured.
function fdk.scene_load_snapshot() end

---@class FDKSceneLoadHistory
---@field entries FDKSceneLoad[] Up to 32 owned observations in completion order.
---@field truncated boolean Earlier observations have left this attachment's buffer.
---@field sequence_wrapped boolean The signed completion counter has restarted at one.

---@return FDKSceneLoadHistory history Empty entries until the first captured completion.
function fdk.scene_load_history() end

---@class FDKSceneLoadBatch
---@field entries FDKSceneLoad[] New retained completions, including earlier entries on the first poll.
---@field missed? integer Observed count lost to the bounded history, unavailable across a sequence restart.
---@field sequence_restarted boolean The observer detected a new sequence run.

---@param seconds number Poll interval from 0.01 to 60 game seconds.
---@param callback fun(batch: FDKSceneLoadBatch)
---@return integer token Pass to fdk.cancel_timer to stop this mod's observer.
function fdk.observe_scene_loads(seconds,callback) end
