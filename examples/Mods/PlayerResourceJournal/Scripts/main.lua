local full = fdk.binding_kind('engine.player_resources') == 'typed'
local sky = full and fdk.binding_kind('engine.get') == 'typed'
local field = fdk.binding_kind('engine.current_scene') == 'typed' and fdk.binding_kind('engine.scene_load') == 'typed'
local field_source = (full and fdk.binding_kind('engine.player_resource_sample') == 'typed') or
    (not full and fdk.binding_kind('engine.player_health_sample') == 'typed')
if not sky and not (field and field_source) then
    print('Player resource observation unavailable')
    return
end

local sequence = 0
local history, epoch = {}, nil
local capacity = 64
local recording = false
local function entry(index)
    return history[(index - 1) % capacity + 1]
end

local function start_recording()
    if recording then return end
    recording = true
    print(string.format('{"kind":"start","format":"fdkss.player-resource-journal","version":1,"build_sha256":"%s"}',
        fdk.call('game.build_sha256')))
end

-- Readers keep their own cursors. Reload starts a new observation history.
function open_player_journal(nonce)
    assert(type(nonce) == "string" and #nonce == 32 and nonce:match("^[a-f0-9]+$"), "Invalid journal nonce")
    epoch = epoch or nonce
    return string.format('{"version":1,"epoch":"%s","build":"%s","sequence":%d,"last":%s}',
        epoch, fdk.call('game.build_sha256'), sequence, sequence > 0 and entry(sequence) or 'null')
end

function read_player_journal(expected_epoch, cursor)
    assert(epoch and epoch == expected_epoch, "Player journal instance changed")
    assert(math.type(cursor) == "integer" and cursor >= 0 and cursor <= sequence, "Invalid player journal cursor")
    local first = math.max(cursor + 1, sequence - capacity + 1)
    local rows = {}
    for i = first, math.min(first + 23, sequence) do rows[#rows + 1] = entry(i) end
    return string.format('{"version":1,"epoch":"%s","after":%d,"missed":%d,"latest":%d,"samples":[%s]}',
        epoch, cursor, first-cursor-1, sequence, table.concat(rows, ','))
end

local interval = sky and 0.01 or 0.04
local timer = fdk.observe_player_resources(interval, function(sample)
    -- A replacement script is prepared before the old timer is stopped.
    start_recording()
    sequence = sequence + 1
    local values = ''
    if sample.state == 'present' then
        values = string.format(',"scope":%d,"hp":%d,"max_hp":%d', sample.scope, sample.hp, sample.max_hp)
        if full then
            values = values .. string.format(',"ep":%d,"max_ep":%d,"cp":%d,"max_cp":%d',
                sample.ep, sample.max_ep, sample.cp, sample.max_cp)
        end
    end
    local row = string.format('{"kind":"sample","sequence":%d,"at_unix":%d,"state":"%s"%s}',
        sequence, os.time(), sample.state, values)
    history[(sequence - 1) % capacity + 1] = row
    print(row)
end)
function stop_player_journal()
    if not timer then return false end
    fdk.cancel_timer(timer)
    timer = nil
    start_recording()
    print(string.format('{"kind":"stop","sequence":%d}', sequence))
    return true
end

fdk.on('stop', stop_player_journal)
