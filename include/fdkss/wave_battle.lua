---@meta
---@class FDKWaveBattleSnapshot
---@field active boolean The pinned Kyoto manager is in its stored WaveBattle dispatch state.
---@field atomic false

---@return FDKWaveBattleSnapshot? snapshot Nil when the dispatch state is unavailable.
function fdk.wave_battle_snapshot() end

---@param seconds number Owner timer interval from 0.01 to 60 seconds.
---@param callback fun(current: FDKWaveBattleSnapshot?, previous: FDKWaveBattleSnapshot?, initial: boolean)
---@param on_interruption? fun(reason: string) Called once per interrupted interval. The next sample is a fresh baseline.
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_wave_battle(seconds, callback, on_interruption) end
