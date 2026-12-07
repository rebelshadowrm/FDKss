-- Optional, disabled by default. A short reversible test on the pinned Sky builds.
local initial, applied_scale
local slowed_scale = 0.5
local phase = "waiting"
local elapsed = 0
local samples = 0
local smallest, largest = math.huge, 0

local function restore()
    if applied_scale == nil then return false end
    local written = applied_scale
    applied_scale = nil
    local result = fdk.set_time_scale_if_current(written, initial)
    if result.applied then
        print("Restore time scale", result.value)
    else
        print("Time scale changed after the demo write", result.value)
    end
    return result.applied
end

fdk.on("start", function()
    initial = fdk.engine.framework.time_scale
    assert(type(initial) == "number" and initial >= 0.25 and initial <= 2, "unsupported starting time scale")
    print("Time-scale test starts with", initial)
end)

fdk.on("update", function(dt)
    if phase == "done" then return end
    elapsed = elapsed + dt
    if phase == "waiting" and elapsed >= 0.25 then
        phase = "done"
        if initial == slowed_scale then
            print("Time scale already matches the demo target", initial)
            return
        end
        local result = fdk.set_time_scale_if_current(initial, slowed_scale)
        if not result.applied then
            print("Time scale changed before the demo write", result.value)
            return
        end
        applied_scale = result.value
        print("Set time scale", applied_scale)
        phase, elapsed = "slowed", 0
    elseif phase == "slowed" then
        samples = samples + 1
        smallest, largest = math.min(smallest, dt), math.max(largest, dt)
        if elapsed >= 0.5 then
            print("Slowed update samples", samples, "delta range", smallest, largest)
            phase = "done"
            if restore() then phase, elapsed = "restored", 0 end
        end
    elseif phase == "restored" and elapsed >= 0.25 then
        print("Restored update delta", dt, "time scale", fdk.engine.framework.time_scale)
        print("Time-scale test complete")
        phase = "done"
    end
end)

fdk.on("stop", restore)
