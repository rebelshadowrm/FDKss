if fdk.binding_kind('engine.battle_activity') ~= 'typed' then return end

local sequence = 0
local timer
local function record(kind, fields)
    sequence = sequence + 1
    fields.kind, fields.sequence, fields.at_unix = kind, sequence, os.time()
    print(fdk.encode_json(fields))
end

record('start', {format='fdkss.battle-activity-journal', version=1,
                build_sha256=fdk.call('game.build_sha256')})
timer = fdk.observe_battle_activity(0.10, function(sample, _, initial)
    record('sample', {value=sample or fdk.json_null, initial=initial})
end, function(reason)
    record('gap', {reason=reason})
end)

function stop_battle_activity_journal()
    if not timer then return false end
    fdk.cancel_timer(timer)
    timer = nil
    record('stop', {})
    return true
end

fdk.on('stop', stop_battle_activity_journal)
