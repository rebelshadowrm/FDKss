---@meta
-- Owned copies of separately verified stored fields; no native references.
---@class FDKStoredActorString
---@field hex string Raw stored bytes as lowercase hex; no text encoding inferred.
---@field hash? integer Opaque uint32 only when the profile stores a hash.
---@class FDKSceneActorMetadataRecord
---@field class_name string
---@field update_flags integer Opaque uint32.
---@field strings FDKStoredActorString[] Ordered stored slots; semantic roles unassigned.
---@class FDKSceneActorMetadata
---@field actor_count integer
---@field scene_count integer
---@field string_hashes boolean[] Hash availability for each stored slot.
---@field actors FDKSceneActorMetadataRecord[] Order belongs to this copy only.
---@field atomic false
---@return FDKSceneActorMetadata? snapshot Nil only for checked absence; malformed/changing data refuses.
function fdk.scene_actor_metadata_snapshot() end

---@class FdkSceneActorNameCount
---@field slot integer
---@field stored_name string Exact bytes selected by the caller.
---@field class_name? string Optional exact Actor class.
---@field count integer Matched Actor references.
---@field scene_count integer
---@field scene_kind? 'name'|'path' Present in bracketing observer results when a current Scene ID is available.
---@field scene_value? string
---@field atomic false

---@param slot integer One-based stored string slot, where the profile provides it.
---@param name string Up to 31 case-sensitive stored bytes without NUL.
---@param class_name? string Exact Actor class.
---@return FdkSceneActorNameCount? snapshot Nil on checked absence.
function fdk.scene_actor_name_count(slot, name, class_name) end

---@param slot integer
---@param name string
---@param seconds number
---@param callback fun(current:FdkSceneActorNameCount?,previous:FdkSceneActorNameCount?,initial:boolean)
---@param class_name? string
---@param on_interruption? fun(reason:'scene_changed'|'read_failed') Report one gap and resume with a fresh baseline.
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_scene_actor_name_count(slot, name, seconds, callback, class_name, on_interruption) end
