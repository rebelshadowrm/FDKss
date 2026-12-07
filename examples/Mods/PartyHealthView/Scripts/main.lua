-- Run party_health_report() while NordicsParty is recording.
local function from_hex(text)
    return (text:gsub('..', function(pair) return string.char(tonumber(pair, 16)) end))
end

local function member_line(member)
    if member.state == 'present' then
        local hp = string.unpack('<f', from_hex(member.hp_le))
        local maximum = string.unpack('<f', from_hex(member.max_hp_le))
        return string.format('%s  %g / %g HP%s', from_hex(member.stored_name_hex),
            hp, maximum, member.controlled and '  [controlled]' or '')
    end
    return string.format('Member %d  %s', member.member_id, member.state)
end

-- Subscribe before starting the journal to see its first samples. Cancel with fdk.off(token).
function watch_party_health()
    return fdk.on_mod_event('NordicsParty', 'party_health', 1, function(bytes)
        print(member_line(fdk.decode_json(bytes)))
    end)
end

function party_health_report()
    local lines = {}
    for id = 1, 2 do
        local bytes = fdk.read_mod_snapshot('NordicsParty', 'party_member_' .. id, 1)
        if bytes then
            local member = fdk.decode_json(bytes)
            assert(member.member_id == id, 'Party member identity differs')
            lines[#lines+1] = member_line(member)
        end
    end
    return #lines > 0 and table.concat(lines, '\n') or 'No party health samples'
end
