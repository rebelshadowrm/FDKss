---@meta
---@class FDKControlledCharacterHealthSnapshot
---@field stored_name string Stored name bytes from the selected Actor.
---@field stored_name_hash? integer Unsigned stored name hash when available.
---@field scene_count integer
---@field current_hp number Stored integer on Horizon and both Daybreak builds. Float32 on Nordics.
---@field maximum_hp? number Effective maximum when requested and supported by the current status sources.
---@field scene_kind? string Scene identity kind in a timer sample.
---@field scene_value? string|integer Scene identity value in a timer sample.
---@field atomic false

---@param include_maximum? boolean Read the effective maximum in the same sample.
---@return FDKControlledCharacterHealthSnapshot? snapshot Nil for verified absence.
function fdk.controlled_character_health_snapshot(include_maximum) end

---@param seconds number Owner timer interval from 0.01 to 60 seconds.
---@param callback fun(current: FDKControlledCharacterHealthSnapshot?, previous: FDKControlledCharacterHealthSnapshot?, initial: boolean)
---@param include_maximum? boolean Read the effective maximum in each sample.
---@param on_interruption? fun() Called once per inconsistent interval. The next stable callback starts with initial=true and previous=nil.
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_controlled_character_health(seconds, callback, include_maximum, on_interruption) end
