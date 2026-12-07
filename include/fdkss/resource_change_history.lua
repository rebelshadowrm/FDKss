---@meta
---@class FDKResourceChange
---@field sequence integer Local to this recording.
---@field observed_unix integer Wall-clock seconds.
---@field status_word integer Opaque original header word.
---@field level integer
---@field resource 'hp'|'ep'|'cp'
---@field operation 'set'|'add'
---@field request integer
---@field before integer
---@field maximum integer
---@field after? integer
---@field after_maximum? integer
---@field copy_error? string Present when post-call storage could not be verified.
---@field roster_state? 'absent'|'unlisted'|'unique'|'ambiguous'|'unavailable'
---@field roster_count? integer
---@field roster_matches? integer
---@field roster_index? integer Zero-based index in this event's unique matching copy.
---@class FDKResourceChangeBatch
---@field entries FDKResourceChange[]
---@field missed integer Delivered events evicted before the supplied cursor.
---@field sequence integer Cursor for the next read of this recording.
---@field latest integer Latest delivered sequence when this page was read.
---@class FDKResourceChangeHistory
---@field read fun(after_sequence: integer, limit?: integer): FDKResourceChangeBatch Optional page size 0..1024.
---@field stop fun(): boolean Unsubscribe and keep the buffered rows readable.
---@param capacity integer Maximum retained events, 1..1024.
---@param with_roster? boolean Copy battle membership during each successfully copied post callback.
---@return FDKResourceChangeHistory
function fdk.resource_change_history(capacity, with_roster) end

---@class FDKResourceBattleMembership
---@field state 'absent'|'unlisted'|'unique'|'ambiguous'
---@field roster_count? integer
---@field matches? integer
---@field index? integer Zero-based and only present for a unique match.

---Inspect the receiver in the active successfully copied resource post callback.
---@return FDKResourceBattleMembership
function fdk.resource_battle_membership() end
