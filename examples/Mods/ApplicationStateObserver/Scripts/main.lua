-- Copied state changes; no engine references, writes or native game calls.
local available = false
local token
fdk.on('start', function()
    local ok, caps = pcall(fdk.call, 'game.capabilities')
    available = ok and caps:find('"application_state":true', 1, true) ~= nil
    if not available then print('ApplicationStateObserver: unavailable on this profile') end
    if available then
        token=fdk.observe_application_state(0.1,function(snapshot)
            print('ApplicationStateObserver: state '..tostring(snapshot and snapshot.state_id))
        end)
    end
end)
fdk.on('stop', function()
    if token then fdk.cancel_timer(token) end
    print('ApplicationStateObserver stopped')
end)
