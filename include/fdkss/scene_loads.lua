---@class FDKSceneLoad
---@field sequence integer Completion sequence for observed bounded paths, not an engine generation.
---@field path string Owned printable ASCII native input path, at most 255 bytes.
---@field succeeded boolean Native loader result; does not establish gameplay readiness.

---@return FDKSceneLoad? last Last completed observation, or nil before one was captured.
function fdk.scene_load_snapshot() end
