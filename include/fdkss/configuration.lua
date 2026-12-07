-- Copy into a mod's Scripts directory and load with require('configuration').
local configuration = {}

local function namespace(key)
    assert(type(key) == 'string' and #key <= 64 and key:match('^[a-z0-9_%-]+$'),
           'Configuration key must contain 1 to 64 lowercase ASCII letters, digits, underscores or hyphens')
    return 'fdk-config-' .. key .. '.'
end

local function filename(prefix, revision)
    return prefix .. ('%08d.cfg'):format(revision)
end

local function latest(prefix, files)
    local revision = 0
    for _, name in ipairs(files) do
        if name:sub(1, #prefix) == prefix then
            local number = name:sub(#prefix + 1):match('^(%d%d%d%d%d%d%d%d)%.cfg$')
            if number then revision = math.max(revision, tonumber(number)) end
        end
    end
    return revision
end

function configuration.read(key)
    local prefix = namespace(key)
    local revision = latest(prefix, fdk.list_data())
    if revision == 0 then return nil, 0 end
    local bytes = assert(fdk.read_data(filename(prefix, revision)), 'Configuration revision disappeared')
    return fdk.decode_json(bytes), revision
end

function configuration.commit(key, expected_revision, value)
    local prefix = namespace(key)
    assert(math.type(expected_revision) == 'integer' and expected_revision >= 0 and expected_revision <= 99999999,
           'Invalid expected configuration revision')
    local files = fdk.list_data()
    if latest(prefix, files) ~= expected_revision then return nil, 'revision conflict' end
    assert(#files < 4096 and expected_revision < 99999999, 'Configuration revision storage is full')
    local revision = expected_revision + 1
    if not fdk.save_new_data(filename(prefix, revision), fdk.encode_json(value)) then
        return nil, 'revision conflict'
    end
    return revision
end

return configuration
