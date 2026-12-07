-- Configure NativeClock's publication interval independently of the compiled mod.
function set_clock_sample_frames(frames)
    if frames == nil then
        return fdk.publish_mod_snapshot("sample_frames", 1, nil)
    end
    assert(math.type(frames) == "integer" and frames >= 1 and frames <= 255,
           "Expected an interval from 1 to 255 updates")
    return fdk.publish_mod_snapshot("sample_frames", 1, string.char(frames))
end

local function clock_counts(bytes)
    local frame, pre, post, thread = bytes:match("^(%d+) (%d+) (%d+) (%d+)$")
    assert(frame, "Invalid NativeClock sample")
    return {frame=tonumber(frame), pre=tonumber(pre), post=tonumber(post), thread=tonumber(thread)}
end

local function print_clock_counts(row)
    if not row then print("NativeClock sample unavailable"); return end
    print(string.format("Update %d on thread %d, %d pre and %d post callbacks",
                        row.frame, row.thread, row.pre, row.post))
end

-- Receive individual native samples until fdk.off(token). The callback owns its row.
function watch_clock_counts(callback)
    assert(callback == nil or type(callback) == "function", "Expected an optional sample callback")
    callback = callback or print_clock_counts
    return fdk.on_mod_event("NativeClock", "update_counts", 1, function(bytes, sequence, instance)
        local row = clock_counts(bytes)
        row.sequence, row.instance = sequence, instance
        callback(row)
    end)
end

-- Observe the latest publication, including one published before this subscription.
function watch_latest_clock_counts(callback)
    assert(callback == nil or type(callback) == "function", "Expected an optional sample callback")
    callback = callback or print_clock_counts
    return fdk.observe_mod_snapshot("NativeClock", "update_counts", 1, 0.05, function(current, previous, initial)
        local function decode(snapshot)
            if not snapshot then return nil end
            local row = clock_counts(snapshot.bytes)
            row.revision, row.instance = snapshot.revision, snapshot.instance
            return row
        end
        callback(decode(current), decode(previous), initial)
    end)
end

set_clock_sample_frames(10)
