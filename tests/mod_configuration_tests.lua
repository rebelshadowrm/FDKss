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
