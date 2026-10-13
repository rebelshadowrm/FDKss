-- Observe the engine's presentation rectangle without retaining renderer objects.
local available=false
local current
local observations=0
local token
fdk.on('start',function()
    local ok,caps=pcall(fdk.call,'game.capabilities')
    available=ok and caps:find('"application_viewport":true',1,true)~=nil
    if not available then print('ViewportObserver: unavailable on this profile') end
    if available then
        token=fdk.observe_application_viewport(0.1,function(value)
            observations=observations+1
            if value then print(string.format('ViewportObserver: %d,%d %dx%d',value.x,value.y,value.width,value.height)) end
            current=value
        end)
    end
end)
function viewport_observation()
    if not current then return 'null' end
    return string.format('{"x":%d,"y":%d,"width":%d,"height":%d,"observations":%d}',
        current.x,current.y,current.width,current.height,observations)
end
fdk.on('stop',function()
    if token then fdk.cancel_timer(token) end
    print('ViewportObserver stopped')
end)
