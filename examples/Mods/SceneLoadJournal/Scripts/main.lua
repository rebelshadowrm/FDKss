local capabilities = fdk.call and fdk.call("game.capabilities") or ""
if not capabilities:find('"scene_loads":true', 1, true) then
    print("SceneLoadJournal: scene load observation unavailable on this attachment")
    return
end
local last = 0
local observations = 0
local copied
local function quote(value)
    return '"' .. value:gsub('\\', '\\\\'):gsub('"', '\\"') .. '"'
end

fdk.on("update", function()
    local value = fdk.scene_load_snapshot()
    if value and value.sequence ~= last then
        last = value.sequence
        observations = observations + 1
        copied = value
        print("SceneLoadJournal: " .. value.path .. " result=" .. tostring(value.succeeded))
    end
end)

function scene_load_journal_status()
    return copied and ("{\"observations\":" .. observations ..
        ",\"sequence\":" .. copied.sequence .. ",\"path\":" .. quote(copied.path) ..
        ",\"succeeded\":" .. tostring(copied.succeeded) .. "}") or "null"
end

fdk.on("stop", function() print("SceneLoadJournal stopped") end)
