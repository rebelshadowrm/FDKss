-- Copied core observations only. Works with each accepted game adapter.
local samples, updates, seconds = 0, 0, 0
local native_game, build = pcall(fdk.call, 'game.build_sha256')
if not native_game then build = 'standalone' end
local capabilities = native_game and fdk.call('game.capabilities') or
    '{"update_source":"standalone","engine_properties":false,"actor_api":false,"vm_api":false}'
fdk.on('start', function() print('RuntimeDiagnostics start '..build) end)
fdk.on('update', function(delta)
    updates = updates + 1
    if type(delta) == 'number' and delta >= 0 and delta < math.huge then
        seconds = seconds + delta
    end
end)
fdk.every(0.25, function() samples = samples + 1 end)
-- The console can call this without keeping engine object references.
function diagnostics_snapshot()
    local owner = native_game and fdk.call('game.update_info') or
        '{"source":"standalone","thread":0,"count":'..updates..',"delta_seconds":0}'
    return '{"native_game":'..tostring(native_game)..',"build_sha256":"'..build..'","capabilities":'..capabilities..
        ',"updates":'..updates..',"samples":'..samples..
        ',"observed_delta_seconds":'..seconds..
        ',"owner":'..owner..'}'
end
fdk.on('stop', function() print('RuntimeDiagnostics stop '..build) end)
