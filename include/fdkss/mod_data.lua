---@meta

---A busy writer or full Data directory (4096 entries, including hidden names) raises an error for new names.
---@param filename string A portable filename in this mod's Data directory.
---@param bytes string Up to 65536 bytes. May contain NUL.
---@return boolean created False when a file with that name already exists.
function fdk.save_new_data(filename, bytes) end

---@param filename string A portable filename in this mod's Data directory.
---@return string? bytes Nil when this file is absent.
function fdk.read_data(filename) end

---@param bytes string Up to 65536 bytes of UTF-8 JSON.
---@return any value Arrays use one-based indices. Compare JSON null with fdk.json_null.
function fdk.decode_json(bytes) end

---More than 4096 entries, including hidden names and directories, raises an error.
---@return string[] names Portable regular filenames in bytewise order in this mod's Data directory.
function fdk.list_data() end

---@param channel string One to 64 ASCII letters, digits, hyphens or underscores.
---@param version integer Positive 32-bit format version.
---@param bytes string|nil Up to 64 KiB. Nil withdraws a matching publication.
---@return integer|boolean revision_or_removed
function fdk.publish_mod_snapshot(channel, version, bytes) end

---@param provider string Exact loaded mod name.
---@param channel string Published channel name.
---@param version integer Required format version.
---@return string? bytes Latest value or nil when unavailable.
---@return integer? revision Monotonically increasing within this provider instance.
---@return integer? instance Changes on successful reload.
function fdk.read_mod_snapshot(provider, channel, version) end

---@param text string|nil Up to 4096 UTF-8 bytes for this mod's Sky overlay panel. Nil withdraws the text.
---@return integer|boolean revision_or_removed
function fdk.set_overlay_text(text) end

---@param operation "open"|"selected"|"close" Opens this mod's panel, queries its selection or dismisses it.
---@return boolean selected Whether opened or selected before dismissal.
function fdk.mod_panel(operation) end

---@param channel string
---@param version integer
---@param bytes string Up to 4096 bytes.
---@return integer? sequence Publisher instance sequence, or nil when the queue is full.
---@return string? reason
function fdk.send_mod_event(channel,version,bytes) end

---@param provider string
---@param channel string
---@param version integer
---@param callback fun(bytes:string,sequence:integer,publisher_instance:integer)
---@return integer subscription Use fdk.off to unsubscribe.
function fdk.on_mod_event(provider,channel,version,callback) end

---@param enabled boolean Allow this mod's indexed Sky Assets on subsequent opens after owner update.
---@return integer|boolean suspension_revision_or_removed
function fdk.set_assets_enabled(enabled) end

---@param keys string[] Up to 64 distinct relative asset keys to withhold from this mod. An empty list restores all keys.
---@return integer|boolean exclusion_revision_or_removed
function fdk.set_asset_exclusions(keys) end

---@param key string Relative logical asset key.
---@return string|nil mod_name Effective provider, or nil for the game's normal resolution.
function fdk.asset_provider(key) end
