---@meta
---@class FDKControlledPartyMember: FDKControlledCharacterHealthSnapshot
---@field character_id integer Game party ID 1 or 2, independently matched to the selected Actor's status.
---@field party_row integer Current zero-based Game party row, from 0 through 2.

---@param include_maximum? boolean
---@return FDKControlledPartyMember? member Nil when no selection is present.
function fdk.controlled_party_member_snapshot(include_maximum) end

---@param seconds number Owner timer interval from 0.01 to 60 seconds.
---@param callback fun(current:FDKControlledPartyMember?,previous:FDKControlledPartyMember?,initial:boolean)
---@param include_maximum? boolean
---@param on_interruption? fun() Reset the observation baseline when the copy becomes inconsistent.
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_controlled_party_member(seconds,callback,include_maximum,on_interruption) end
