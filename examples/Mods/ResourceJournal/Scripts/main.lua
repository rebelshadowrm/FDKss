-- A recording contains owner-thread setter observations since this mod loaded.
if fdk.binding_kind("engine.hook_supported") ~= "typed"
    or not fdk.invoke("engine.hook_supported", "status.resource_change") then
    print("Resource change hook unavailable")
    return
end

local with_roster = fdk.binding_kind("engine.resource_battle_membership") == "typed"
local history = fdk.resource_change_history(128, with_roster)
local cursor = 0
local function number_or_null(value)
    return value == nil and "null" or tostring(value)
end

local function encode_entry(e)
    local roster = ""
    if e.roster_state then
        roster = string.format(',"roster_state":"%s","roster_count":%s,"roster_matches":%s,"roster_index":%s',
            e.roster_state, number_or_null(e.roster_count), number_or_null(e.roster_matches),
            number_or_null(e.roster_index))
    end
    return string.format('{"kind":"resource","sequence":%d,"at_unix":%d,"status_word":%d,"level":%d,'
        .. '"resource":"%s","operation":"%s","request":%d,"before":%d,"maximum":%d,'
        .. '"after":%s,"after_maximum":%s,"post_copy_failed":%s%s}',
        e.sequence, e.observed_unix, e.status_word, e.level, e.resource, e.operation,
        e.request, e.before, e.maximum, number_or_null(e.after), number_or_null(e.after_maximum),
        tostring(e.copy_error ~= nil), roster)
end

local epoch
function open_setter_journal(nonce)
    assert(type(nonce) == "string" and #nonce == 32 and nonce:match("^[a-f0-9]+$"), "Invalid journal nonce")
    epoch = epoch or nonce
    return string.format('{"version":1,"epoch":"%s","build":"%s","sequence":%d,"at_unix":%d,"coverage":%s}',
        epoch, fdk.call("game.build_sha256"), history.read(0, 0).latest, os.time(),
        fdk.invoke("engine.resource_hook_info"))
end

function read_setter_coverage(expected_epoch)
    assert(epoch and epoch == expected_epoch, "Setter journal instance changed")
    return fdk.invoke("engine.resource_hook_info")
end

function read_setter_journal(expected_epoch, after)
    assert(epoch and epoch == expected_epoch, "Setter journal instance changed")
    local page = history.read(after, 8)
    local rows = {}
    for i, e in ipairs(page.entries) do rows[i] = encode_entry(e) end
    return string.format('{"version":1,"epoch":"%s","after":%d,"latest":%d,"missed":%d,"entries":[%s]}',
        epoch, after, page.latest, page.missed, table.concat(rows, ','))
end

local function flush()
    local batch = history.read(cursor)
    if batch.missed > 0 then
        print(string.format('{"kind":"gap","after_sequence":%d,"count":%d}', cursor, batch.missed))
    end
    for _, e in ipairs(batch.entries) do
        print(encode_entry(e))
    end
    cursor = batch.sequence
end

print(string.format('{"kind":"start","format":"fdkss.resource-journal","version":1,"build_sha256":"%s","at_unix":%d}',
    fdk.call("game.build_sha256"), os.time()))
fdk.every(0.25, flush)
fdk.on("stop", function()
    history.stop()
    flush()
    print(string.format('{"kind":"stop","sequence":%d}', cursor))
end)
