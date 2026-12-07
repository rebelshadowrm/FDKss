---@meta
---@class FDKPartyMember: FDKControlledCharacterHealthSnapshot
---@field character_id integer Requested game party ID 1 or 2.
---@field party_row integer Current zero-based row.
---@field controlled boolean Whether the selected Actor is this party member.
---@field scene_load_sequence? integer Latest observed load completion in a bracketed observer sample. Zero before the first completion.
---@field scene_index? integer Copy-local containing Scene when pose was requested.
---@field translation? number[] Three stored float32 components.
---@field rotation_xyzw? number[] Four stored quaternion components.

---@param id integer Game party ID 1 or 2.
---@param include_maximum? boolean Also copy effective maximum HP.
---@param include_pose? boolean Also copy Scene index, translation and rotation in the same traversal.
---@return FDKPartyMember? member Nil when the member has no materialized Actor.
function fdk.party_member_snapshot(id,include_maximum,include_pose) end

---@param id integer Game party ID 1 or 2, including the member outside player control.
---@param seconds number Interval from 0.01 through 60 seconds.
---@param callback fun(current:FDKPartyMember?,previous:FDKPartyMember?,initial:boolean)
---@param include_maximum? boolean Also sample effective maximum HP.
---@param on_interruption? fun() Called once per consecutive interval of inconsistent reads. Recovery starts a new baseline.
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_party_member(id,seconds,callback,include_maximum,on_interruption) end
