if fdk.binding_kind('engine.battle_snapshot') ~= 'typed' then
    print('Battle roster unavailable')
    return
end

local sequence = 0
local timer = fdk.observe_battle_roster(0.10, function(state, snapshot)
    sequence = sequence + 1
    local field = ''
    if snapshot then
        local rows = {}
        for i, r in ipairs(snapshot.records) do
            rows[i] = string.format('[%u,%u,%u,%u,%u,%u,%u,%u]',
                r.status_word, r.level, r.hp, r.max_hp, r.ep, r.max_ep, r.cp, r.max_cp)
        end
        field = ',"records":[' .. table.concat(rows, ',') .. ']'
    end
    print(string.format('{"kind":"sample","sequence":%d,"at_unix":%d,"state":"%s"%s}',
        sequence, os.time(), state, field))
end)

print(string.format('{"kind":"start","format":"fdkss.battle-roster-journal","version":1,"build_sha256":"%s"}',
    fdk.call('game.build_sha256')))
fdk.on('stop', function()
    fdk.cancel_timer(timer)
    print(string.format('{"kind":"stop","sequence":%d}', sequence))
end)
