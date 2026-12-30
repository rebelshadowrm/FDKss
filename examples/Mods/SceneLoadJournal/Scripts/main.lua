local capabilities = fdk.binding_kind("game.capabilities") == "string" and fdk.call("game.capabilities") or ""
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

local function record(value)
    if value and value.sequence ~= last then
        last = value.sequence
        observations = observations + 1
        copied = value
        print("SceneLoadJournal: " .. value.path .. " result=" .. tostring(value.succeeded))
    end
end

if type(fdk.observe_scene_loads) == "function" and fdk.binding_kind("engine.scene_load_history") == "typed" then
    fdk.observe_scene_loads(0.04, function(batch)
        if batch.sequence_restarted then
            last = 0
            print("SceneLoadJournal: completion sequence restarted")
        elseif batch.missed > 0 then
            print("SceneLoadJournal: " .. batch.missed .. " completions left the history before delivery")
        end
        for _, value in ipairs(batch.entries) do record(value) end
    end)
else
    fdk.on("update", function() record(fdk.scene_load_snapshot()) end)
end

function scene_load_journal_status()
    return copied and ("{\"observations\":" .. observations ..
        ",\"sequence\":" .. copied.sequence .. ",\"path\":" .. quote(copied.path) ..
        ",\"succeeded\":" .. tostring(copied.succeeded) .. "}") or "null"
end

fdk.on("stop", function() print("SceneLoadJournal stopped") end)
