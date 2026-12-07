-- Use "return show_party()" from the NordicsParty mod console.
function show_party(with_positions)
    assert(with_positions == nil or type(with_positions) == 'boolean', 'Expected an optional position flag')
    if fdk.binding_kind('engine.party_member') ~= 'typed' then return 'Party inspection unavailable' end
    local rows = {}
    for id = 1, 2 do
        local member = fdk.party_member_snapshot(id, true, with_positions)
        if member then
            rows[#rows+1] = string.format('%d  %s  HP %g / %g%s', id, member.stored_name,
                member.current_hp, member.maximum_hp, member.controlled and '  [controlled]' or '')
            if with_positions then
                local p = member.translation
                rows[#rows] = rows[#rows] .. string.format('  Scene %d  (%.3f, %.3f, %.3f)',
                    member.scene_index, p[1], p[2], p[3])
            end
        end
    end
    return #rows == 0 and 'No materialized party members' or table.concat(rows, '\n')
end

-- Watch one member across changes of control. Cancel the returned timer to stop.
function watch_party_member(id)
    return fdk.observe_party_member(id, 0.1, function(member)
        if member then
            print(string.format('Party %d row %d %s HP %g/%g controlled=%s', id, member.party_row,
                member.stored_name, member.current_hp, member.maximum_hp, tostring(member.controlled)))
        else
            print('Party ' .. id .. ' absent')
        end
    end, true, function() print('Party ' .. id .. ' sample interrupted') end)
end

local journal
local function hex(bytes)
    return (bytes:gsub('.', function(c) return string.format('%02x', c:byte()) end))
end

function start_party_health_journal()
    assert(fdk.binding_kind('engine.party_member') == 'typed', 'Party inspection unavailable')
    assert(not journal, 'Party journal already active')
    local timers, sequence = {}, 0
    local function sample(id, state, member)
        local fields = ''
        if member then
            assert(id == member.character_id, 'Party lookup returned a different character')
            fields = string.format(',"character_id":%d,"party_row":%d,"controlled":%s,"stored_name_hex":"%s",' ..
                '"stored_name_hash":%d,"scene_count":%d,"hp_le":"%s","max_hp_le":"%s"',
                member.character_id, member.party_row, tostring(member.controlled), hex(member.stored_name),
                member.stored_name_hash, member.scene_count, hex(string.pack('<f',member.current_hp)),
                hex(string.pack('<f',member.maximum_hp)))
            if member.scene_kind then
                fields = fields .. string.format(',"scene_kind":"%s","scene_hex":"%s"',
                    member.scene_kind, hex(member.scene_value))
            end
        end
        sequence = sequence + 1
        local row = string.format('{"kind":"sample","sequence":%d,"at_unix":%d,"member_id":%d,"state":"%s"%s}',
            sequence, os.time(), id, state, fields)
        print(row)
        fdk.publish_mod_snapshot('party_member_' .. id, 1, row)
        if #row <= 4096 then
            local sent, reason = fdk.send_mod_event('party_health', 1, row)
            if not sent then print('Health notification skipped: ' .. reason) end
        else
            print('Health notification exceeded the message size limit')
        end
    end
    local build = fdk.call('game.build_sha256')
    for id = 1, 2 do
        local ok, token = pcall(fdk.observe_party_member, id, 0.04, function(member)
            sample(id, member and 'present' or 'absent', member)
        end, true, function() sample(id, 'interrupted') end)
        if not ok then
            for _, added in ipairs(timers) do fdk.cancel_timer(added) end
            error(token)
        end
        timers[#timers+1] = token
    end
    journal = function()
        for _, token in ipairs(timers) do fdk.cancel_timer(token) end
        for id = 1, 2 do fdk.publish_mod_snapshot('party_member_' .. id, 1, nil) end
        print(string.format('{"kind":"stop","sequence":%d}', sequence))
    end
    print(string.format('{"kind":"start","format":"fdkss.nordics-party-health-journal","version":1,"build_sha256":"%s"}',build))
    return true
end

function stop_party_health_journal()
    if not journal then return false end
    journal()
    journal = nil
    return true
end
fdk.on('stop', stop_party_health_journal)
