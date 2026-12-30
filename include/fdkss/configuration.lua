-- Copy into a mod's Scripts directory and load with require('configuration').
local builds = {
    sky1 = '4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf',
    sky2 = 'd8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf',
    ysx = '224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246',
    ysxpn = '34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e',
    daybreak1 = '089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a',
    daybreak2 = '2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27',
    kyoto = '3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610',
    horizon = 'd9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b',
}

local function check_token(value, limit, label)
    assert(type(value) == 'string' and #value <= limit and value:match('^[a-z0-9_%-]+$'),
           label .. ' must contain 1 to ' .. limit .. ' lowercase ASCII letters, digits, underscores or hyphens')
end

local function filename(prefix, revision)
    return prefix .. ('%08d.cfg'):format(revision)
end

local function latest(prefix, files, save_specific)
    local revision = 0
    for _, name in ipairs(files) do
        local canonical = save_specific and name:lower() or name
        if canonical:sub(1, #prefix) == prefix then
            local number = canonical:sub(#prefix + 1):match('^(%d%d%d%d%d%d%d%d)%.cfg$')
            if number then
                if name ~= canonical then error('Changed save journal filename case for ' .. name) end
                revision = math.max(revision, tonumber(number))
            end
        end
    end
    return revision
end

local function namespace(root, limit, save_specific)
    local journal = {}

    local function prefix_for(key)
        check_token(key, limit, 'Configuration key')
        return root .. key .. '.'
    end

    function journal.read(key)
        local prefix = prefix_for(key)
        local revision = latest(prefix, fdk.list_data(), save_specific)
        if revision == 0 then return nil, 0 end
        local bytes = assert(fdk.read_data(filename(prefix, revision)), 'Configuration revision disappeared')
        return fdk.decode_json(bytes), revision
    end

    function journal.commit(key, expected_revision, value)
        local prefix = prefix_for(key)
        assert(math.type(expected_revision) == 'integer' and expected_revision >= 0 and expected_revision <= 99999999,
               'Invalid expected configuration revision')
        local files = fdk.list_data()
        if latest(prefix, files, save_specific) ~= expected_revision then return nil, 'revision conflict' end
        assert(#files < 4096 and expected_revision < 99999999, 'Configuration revision storage is full')
        local revision = expected_revision + 1
        if not fdk.save_new_data(filename(prefix, revision), fdk.encode_json(value)) then
            return nil, 'revision conflict'
        end
        return revision
    end

    return journal
end

local configuration = namespace('fdk-config-', 64, false)

-- Bind a stable, author-supplied label. The game profile alone cannot identify a save.
function configuration.for_save(profile, identity)
    assert(type(profile) == 'string' and builds[profile], 'Unknown save profile')
    check_token(identity, 32, 'Save identity')
    local kind = fdk.binding_kind('game.build_sha256')
    if kind ~= nil then
        assert(kind == 'string' and fdk.call('game.build_sha256') == builds[profile],
               'Save profile does not match the current build')
    else
        -- A standalone host can exercise any supported profile.
        assert(not fdk.binding_kind('game.name') and not fdk.binding_kind('game.capabilities') and
               not fdk.binding_kind('game.update_info'), 'Missing game build identity')
    end
    -- Dots are reserved separators. The longest revision filename is 96 bytes.
    return namespace('fdk-sv1.' .. profile .. '.' .. identity .. '.', 32, true)
end

return configuration
