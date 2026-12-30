local module_path, profiles_path = ...
local function load_configuration()
    return assert(loadfile(module_path))()
end

local config = load_configuration()
local file = assert(io.open(profiles_path, 'rb'))
local profiles = fdk.decode_json(file:read('a')).profiles
file:close()
assert(#profiles == 8)

for _, profile in ipairs(profiles) do
    local key = 'details-' .. profile.id
    local absent, empty_revision = config.read(key)
    assert(absent == nil and empty_revision == 0)
    local settings = {game = profile.id, group_by = 'actor', include_healing = false}
    assert(config.commit(key, empty_revision, settings) == 1)
    local stored, revision = load_configuration().read(key)
    assert(stored.game == profile.id and stored.group_by == 'actor' and stored.include_healing == false)
    assert(revision == 1)
    stored.include_healing = true
    assert(config.commit(key, revision, stored) == 2)
    local stale, reason = config.commit(key, revision, settings)
    assert(stale == nil and reason == 'revision conflict')
    stored, revision = config.read(key)
    assert(stored.game == profile.id and stored.group_by == 'actor' and stored.include_healing and revision == 2)
end

local key = 'quartz-sky2'
local first = {game = 'sky2', char_id = 0, slots = {{index = 0, item_id = 5000}, {index = 1, item_id = 5012}}}
local second = {game = 'sky2', char_id = 0, slots = {{index = 0, item_id = 5014}, {index = 1, item_id = 5012}}}
assert(config.commit(key, 0, first) == 1)

-- Force a second writer to publish after the first has selected its revision.
local save_new_data = fdk.save_new_data
fdk.save_new_data = function(name, bytes)
    assert(name == 'fdk-config-quartz-sky2.00000002.cfg')
    assert(save_new_data(name, fdk.encode_json(second)))
    return save_new_data(name, bytes)
end
local lost, reason = config.commit(key, 1, first)
fdk.save_new_data = save_new_data
assert(lost == nil and reason == 'revision conflict')

local saved, revision = load_configuration().read(key)
assert(revision == 2 and saved.game == 'sky2' and saved.char_id == 0)
assert(saved.slots[1].index == 0 and saved.slots[1].item_id == 5014)
assert(saved.slots[2].index == 1 and saved.slots[2].item_id == 5012)
assert(not pcall(config.commit, key, revision, string.rep('x', 65536)))
assert(select(2, config.read(key)) == revision)
assert(not pcall(config.read, '../quartz-sky2'))
assert(not pcall(config.read, 'Quartz-sky2'))
assert(not pcall(config.commit, key, -1, first))

assert(fdk.save_new_data('quartz-sky2.json', '{}'))
assert(select(2, config.read(key)) == revision)
assert(fdk.save_new_data('fdk-config-quartz-sky2.00000003.cfg', '{'))
assert(not pcall(config.read, key))

-- This host supplies just the Data API. Model the adapter's build binding
-- separately, so the filenames and revision checks still use the real filesystem.
local function standalone() return nil end
fdk.binding_kind = standalone
assert(config.commit('receipt', 0, 'global') == 1)
for _, profile in ipairs(profiles) do
    fdk.binding_kind = function(name)
        if name == 'game.build_sha256' then return 'string' end
    end
    fdk.call = function(name)
        assert(name == 'game.build_sha256')
        return profile.sha256
    end
    for _, other in ipairs(profiles) do
        if other.id ~= profile.id then
            assert(not pcall(config.for_save, other.id, 'a'))
        end
    end

    local a = config.for_save(profile.id, 'a')
    local b = config.for_save(profile.id, 'b')
    local function absent(store)
        local value, rev = store.read('receipt')
        assert(value == nil and rev == 0)
    end
    absent(a)
    assert(a.commit('receipt', 0, {id = profile.id}) == 1)
    absent(b)
    assert(b.commit('receipt', 0, false) == 1)
    assert(a.commit('receipt', 1, {id = profile.id, received = 7}) == 2)
    local stale, why = a.commit('receipt', 1, 'stale')
    assert(stale == nil and why == 'revision conflict')
end
for _, profile in ipairs(profiles) do
    fdk.binding_kind = standalone
    fdk.call = nil
    local fresh = load_configuration()
    local value, rev = fresh.for_save(profile.id, 'a').read('receipt')
    assert(value.id == profile.id and value.received == 7 and rev == 2)
    value, rev = fresh.for_save(profile.id, 'b').read('receipt')
    assert(value == false and rev == 1)
end
assert(config.read('receipt') == 'global')

-- Invalid identities cannot fall back to mod settings, or become paths.
local before = table.concat(fdk.list_data(), '\n')
assert(not pcall(config.for_save, 'sky1'))
assert(not pcall(config.for_save, nil, 'a'))
local a = config.for_save('sky1', 'a')
for _, token in ipairs({'', 'A', '1.2', 'a/b', 'a\\b', 'a\0b', 'a ', '\195\169', ('x'):rep(33), {}, 1, false}) do
    assert(not pcall(config.for_save, token, 'a'))
    assert(not pcall(config.for_save, 'sky1', token))
    assert(not pcall(a.read, token))
    assert(not pcall(a.commit, token, 0, 7))
end
assert(not pcall(config.for_save, 'unknown', 'a'))
assert(not pcall(a.commit, 'receipt', 2.0, 7))
assert(not pcall(a.commit, 'receipt', 2, ('x'):rep(65536)))
for _, kind in ipairs({'typed', 'string'}) do
    fdk.binding_kind = function() return kind end
    fdk.call = function() return ('0'):rep(64) end
    assert(not pcall(config.for_save, 'sky1', 'a'))
end
fdk.binding_kind = function(name) if name == 'game.name' then return 'string' end end
assert(not pcall(config.for_save, 'sky1', 'a'))
fdk.binding_kind, fdk.call = standalone, nil
assert(before == table.concat(fdk.list_data(), '\n'))

local longest = ('x'):rep(32)
assert(config.for_save('daybreak1', longest).commit(longest, 0, 123) == 1)
local path = 'fdk-sv1.daybreak1.' .. longest .. '.' .. longest .. '.00000001.cfg'
assert(#path == 96 and fdk.read_data(path) == '123')
assert(config.commit(longest .. longest, 0, 456) == 1)
assert(fdk.read_data('fdk-config-' .. longest .. longest .. '.00000001.cfg') == '456')
assert(config.for_save('ysx', 'a-b').commit('c', 0, 1) == 1)
assert(config.for_save('ysx', 'a').commit('b-c', 0, 2) == 1)

-- A failed publication leaves the previous revision readable. If another
-- writer won the race, its new value remains authoritative in this context.
local b = config.for_save('sky1', 'b')
fdk.save_new_data = function() error('simulated interruption') end
assert(not pcall(b.commit, 'receipt', 1, 'lost'))
fdk.save_new_data = save_new_data
local value, rev = b.read('receipt')
assert(value == false and rev == 1)
fdk.save_new_data = function(name, bytes)
    assert(name == 'fdk-sv1.sky1.b.receipt.00000002.cfg')
    assert(save_new_data(name, '"winner"'))
    return save_new_data(name, bytes)
end
local conflict, message = b.commit('receipt', 1, 'lost')
fdk.save_new_data = save_new_data
assert(conflict == nil and message == 'revision conflict')
value, rev = b.read('receipt')
assert(value == 'winner' and rev == 2)
assert(fdk.save_new_data('fdk-sv1.sky1.b.receipt.00000003.cfg', '{'))
assert(not pcall(b.read, 'receipt'))
assert(a.read('receipt').received == 7 and config.read('receipt') == 'global')
assert(fdk.save_new_data('fdk-sv1.sky1.a.full.99999999.cfg', '123'))
assert(not pcall(a.commit, 'full', 99999999, 456))
assert(a.read('full') == 123)

-- A backup tool may change a filename's case. Skipping that revision
-- could make a stale journal look current after restoration.
local restored = config.for_save('sky2', 'restored')
assert(restored.commit('inbox', 0, 'older') == 1)
assert(fdk.save_new_data('FDK-SV1.SKY2.RESTORED.INBOX.00000002.CFG', '"newer"'))
local ok, err = pcall(restored.read, 'inbox')
assert(not ok and tostring(err):find('filename case', 1, true), 'read skipped the restored revision')
ok, err = pcall(restored.commit, 'inbox', 1, 'wrong')
assert(not ok and tostring(err):find('filename case', 1, true), 'commit ignored the restored revision')
assert(fdk.read_data('FDK-SV1.SKY2.RESTORED.INBOX.00000002.CFG') == '"newer"')
assert(restored.commit('other', 0) == 1)
local empty, version = restored.read('other')
assert(empty == fdk.json_null and version == 1)
assert(config.commit('inbox', 0, 'global') == 1)
assert(config.read('inbox') == 'global')
