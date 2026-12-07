local timer, sequence

function stop_condition_journal()
    if not timer then return false end
    fdk.cancel_timer(timer)
    timer = nil
    print(string.format('{"kind":"stop","sequence":%d}', sequence))
    return true
end

local function sample(state, rows)
    sequence = sequence + 1
    local payload = ""
    if rows then
        local records = {}
        for i, row in ipairs(rows) do
            local hex = row.raw_bytes:gsub(".", function(c) return string.format("%02x", c:byte()) end)
            records[i] = '"' .. hex .. '"'
        end
        payload = ',"records":[' .. table.concat(records, ",") .. ']'
    end
    print(string.format('{"kind":"sample","sequence":%d,"at_unix":%d,"state":"%s"%s}',
                        sequence, os.time(), state, payload))
end

function start_condition_journal(actor)
    assert(not timer, "A condition journal is already running")
    local selection = actor and "selected_actor" or "current_player"
    actor = actor or assert(fdk.current_player_actor(), "Current player unavailable")
    local build = fdk.call("game.build_sha256"):lower()
    assert(#build == 64 and build:match("^[0-9a-f]+$"), "Expected a pinned build")
    sequence = 0
    timer = actor:observe_conditions(0.1, function(current)
        if not current then sample("unavailable")
        else sample(#current == 0 and "empty" or "populated", current) end
    end, function()
        sample("read_failed")
        stop_condition_journal()
    end)
    print(string.format('{"kind":"start","format":"fdkss.character-condition-journal","version":1,' ..
                        '"build_sha256":"%s","selection":"%s"}', build, selection))
    return true
end

fdk.on("stop", stop_condition_journal)
