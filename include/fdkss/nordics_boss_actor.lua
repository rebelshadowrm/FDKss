---@class FDKNordicsBossActorSnapshot
---@field present boolean An exact enemy entry matched the original boss Actor predicate.
---@field atomic false Bounded copy with repeated reads.

---@return FDKNordicsBossActorSnapshot? snapshot Nil for checked field Scene absence.
function fdk.nordics_boss_actor_snapshot() end
