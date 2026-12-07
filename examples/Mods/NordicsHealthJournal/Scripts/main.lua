if fdk.binding_kind('engine.controlled_character_health') ~= 'typed' then
    print('Selected character health unavailable')
    return
end

local sequence = 0
local function hex(bytes)
    return (bytes:gsub('.', function(c) return string.format('%02x', c:byte()) end))
end
local function sample(state, fields)
    sequence = sequence + 1
    print(string.format('{"kind":"sample","sequence":%d,"at_unix":%d,"state":"%s"%s}',
        sequence, os.time(), state, fields or ''))
end
local observe = fdk.binding_kind('engine.controlled_party_member') == 'typed'
    and fdk.observe_controlled_party_member or fdk.observe_controlled_character_health
local timer = observe(0.04, function(current)
    if not current then
        sample('absent')
        return
    end
    local fields = string.format(',"stored_name_hex":"%s","stored_name_hash":%d,"scene_count":%d',
        hex(current.stored_name), current.stored_name_hash, current.scene_count)
    if current.scene_kind then
        fields = fields .. string.format(',"scene_kind":"%s","scene_hex":"%s"',
            current.scene_kind, hex(current.scene_value))
    end
    if current.character_id then
        fields = fields .. string.format(',"character_id":%d,"party_row":%d', current.character_id, current.party_row)
    end
    sample('present', fields .. string.format(',"hp_le":"%s","max_hp_le":"%s"',
        hex(string.pack('<f', current.current_hp)), hex(string.pack('<f', current.maximum_hp))))
end, true, function() sample('interrupted') end)

print(string.format('{"kind":"start","format":"fdkss.nordics-health-journal","version":1,"build_sha256":"%s"}',
    fdk.call('game.build_sha256')))
fdk.on('stop', function()
    fdk.cancel_timer(timer)
    print(string.format('{"kind":"stop","sequence":%d}', sequence))
end)
