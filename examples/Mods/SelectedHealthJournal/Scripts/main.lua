local integer = fdk.binding_kind('engine.controlled_character_health_i32') == 'typed'
if not integer and fdk.binding_kind('engine.controlled_character_health') ~= 'typed' then
    print('Selected character health unavailable')
    return
end

local encoding = integer and 'i32-le' or 'f32-le'
local format = integer and '<i4' or '<f'
local sequence = 0
local function hex(bytes)
    return (bytes:gsub('.', function(c) return string.format('%02x', c:byte()) end))
end
local function emit(row)
    print(fdk.encode_json(row))
end
local function sample(state, initial, current)
    sequence = sequence + 1
    local row = {kind='sample', sequence=sequence, at_unix=os.time(), state=state, initial=initial}
    if current then
        row.stored_name_hex = hex(current.stored_name)
        row.stored_name_hash = current.stored_name_hash
        row.scene_count = current.scene_count
        row.scene_kind, row.scene_hex = current.scene_kind, hex(current.scene_value)
        row.encoding = encoding
        row.hp_le = hex(string.pack(format, current.current_hp))
        row.max_hp_le = hex(string.pack(format, current.maximum_hp))
    end
    emit(row)
end

local timer = fdk.observe_controlled_character_health(0.04, function(current, _, initial)
    sample(current and 'present' or 'absent', initial, current)
end, true, function()
    sample('interrupted')
end)

emit({kind='start', format='fdkss.selected-health-journal', version=1,
      build_sha256=fdk.call('game.build_sha256'), encoding=encoding})

function stop_selected_health_journal()
    if not timer then return false end
    fdk.cancel_timer(timer)
    timer = nil
    emit({kind='stop', sequence=sequence})
    return true
end

fdk.on('stop', stop_selected_health_journal)
