---@meta
---@class FDKTurnBattleSnapshot
---@field active boolean Stored turn-battle flag. An inactive flag can coexist with field combat.
---@field atomic false

---@return FDKTurnBattleSnapshot? snapshot Nil when the Battle Manager is absent.
function fdk.turn_battle_snapshot() end

---@param seconds number Owner timer interval from 0.01 to 60 seconds.
---@param callback fun(current: FDKTurnBattleSnapshot?, previous: FDKTurnBattleSnapshot?, initial: boolean)
---@param on_interruption? fun(reason: string) Called once per interrupted interval. The next sample is a fresh baseline.
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_turn_battle(seconds, callback, on_interruption) end
