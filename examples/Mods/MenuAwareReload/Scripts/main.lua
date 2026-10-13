-- Independently verified Ys profiles. A policy using copied Main state.
-- It does not establish that arbitrary engine calls are safe inside menus.
local available=false
local pending=false
local queued=false
local deferred_frames=0
local generation='unstarted'
local profiles={
    ['224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246']=5,
    ['34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e']=5,
}
local main_state=nil
fdk.on('start',function()
    local ok,build=pcall(fdk.call,'game.build_sha256')
    main_state=ok and profiles[build] or nil
    available=main_state~=nil
    if available then available=fdk.call('game.capabilities'):find('"application_state":true',1,true)~=nil end
    if available then
        generation=fdk.call('game.update_info'):match('"count":(%d+)')
        print('MenuAwareReload start '..generation)
    else print('MenuAwareReload: unavailable on this profile') end
end)
function menu_reload_request()
    if not available then error('Verified Ys menu adapter required') end
    pending=true
    return 'requested'
end
function menu_reload_status()
    return string.format('{"pending":%s,"queued":%s,"deferred_frames":%d,"generation":"%s"}',
        tostring(pending),tostring(queued),deferred_frames,generation)
end
fdk.on('update',function()
    if not available or not pending then return end
    local value=fdk.application_state_snapshot()
    if not value or value.state_id~=main_state then deferred_frames=deferred_frames+1;return end
    fdk.call('game.request_reload')
    pending=false;queued=true
    print('MenuAwareReload queued in Main')
end)
fdk.on('stop',function() print('MenuAwareReload stopped') end)
