---@meta

---@class FDKPlayerResources
---@field hp integer
---@field max_hp integer
---@field ep? integer
---@field max_ep? integer
---@field cp? integer
---@field max_cp? integer

---@class FDKPlayerResourceSample
---@field state 'present'|'unavailable'|'transition'|'read_failed'
---@field scope integer? Observation scope for a present sample.
---@field hp integer?
---@field max_hp integer?
---@field ep integer?
---@field max_ep integer?
---@field cp integer?
---@field max_cp integer?

local fdk = {}

---Copy the selected field character's stored resource pairs. Kyoto supplies HP.
---@return FDKPlayerResources|nil
function fdk.player_resources() end

---Observe owned resource samples on the Framework owner thread.
---Scope numbers describe observed continuity. Cancel with fdk.cancel_timer.
---@param seconds number
---@param callback fun(current: FDKPlayerResourceSample, previous: FDKPlayerResourceSample?, initial: boolean)
---@return integer token
function fdk.observe_player_resources(seconds, callback) end

return fdk
