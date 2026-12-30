local capabilities = fdk.binding_kind("game.capabilities") == "string" and fdk.call("game.capabilities") or ""
if not capabilities:find('"current_scene":true', 1, true) then
    print("CurrentSceneObserver: stored scene fields unavailable")
    return
end

local observations, interruptions = 0, 0
local interrupted = false
local current
local function quote(value)
    return '"' .. value:gsub('\\', '\\\\'):gsub('"', '\\"') .. '"'
end

-- Each callback receives owned copies. An absent value is a useful observation.
-- The identifier describes stored bytes, not a successful load or gameplay state.
fdk.observe_current_scene(0.25, function(value)
    observations = observations + 1
    current, interrupted = value, false
    print("CurrentSceneObserver: " .. (value and value.value or "absent"))
end, function(reason)
    -- A refused read gives us no value, even if the last copy was absent.
    current, interrupted = nil, true
    interruptions = interruptions + 1
    print("CurrentSceneObserver interrupted: " .. reason)
end)

-- Print the current player's owning Scene, including same-class siblings.
function player_scene_path()
    if fdk.binding_kind("engine.controlled_character") ~= "typed" then return nil end
    local player = fdk.controlled_character_scene_snapshot()
    if not player then return nil end
    local path = {}
    for i, node in ipairs(player.scene_path) do
        path[i] = string.format("%s [%d]", node.class_name, node.index)
    end
    return table.concat(path, " / ")
end

-- Browse copied direct Actors in their stored slot order.
function browse_scene_actors(index, first_slot, limit, class_name, include_derived)
    local by_path = type(index) == "table"
    local binding = by_path and "engine.scene_actor_page_by_path" or "engine.scene_actor_page"
    if fdk.binding_kind(binding) ~= "typed" then return nil end
    local read = by_path and fdk.scene_actor_page_by_path or fdk.scene_actor_page
    local page
    if include_derived ~= nil then
        page = read(index, first_slot or 1, limit or 16, class_name, include_derived)
    else
        page = read(index, first_slot or 1, limit or 16, class_name)
    end
    if not page then return "No active Scene" end
    if not page.scene then return by_path and "Scene path absent" or "Scene index absent" end
    local lines = {string.format("[%d] %s (%d Actors)", page.scene_index, page.scene.class_name, page.scene.actor_count)}
    for _, actor in ipairs(page.actors) do
        local position = actor.translation
        lines[#lines+1] = string.format("%d  %s  (%.3f, %.3f, %.3f)", actor.slot,
            actor.class_name, position[1], position[2], position[3])
    end
    return table.concat(lines, "\n"), page.next_slot
end

-- Return the owning paths of matches. Pass any returned path to inspect_landmark.
function landmark_scenes(name, actor_class)
    return fdk.scene_actor_query(1, name, actor_class):containing_scenes()
end

-- Discover the direct slots of every current match.
function landmark_slots(name, actor_class, scene_class)
    return fdk.scene_actor_query(1, name, actor_class, scene_class):matching_slots()
end

-- Find nearby stored Actors before choosing their names or slots.
function actor_region(x, y, z, radius, limit, actor_class, path, include_derived)
    return fdk.scene_actor_region({x, y, z}, radius, limit, actor_class, path, include_derived)
end

local function describe_actor(query)
    local result = query:copy_properties({'class', 'position', 'scene_index', 'scene_class'})
    if result.state ~= 'unique' then return string.format('%s (%d matches)', result.state, result.count) end
    local v = result.values
    return string.format('%s in Scene %d %s at (%.3f, %.3f, %.3f)',
        v.class, v.scene_index, v.scene_class, table.unpack(v.position))
end

-- Inspect a named landmark, optionally narrowing it to a containing Scene class or path.
function inspect_landmark(name, actor_class, scene_class)
    return describe_actor(fdk.scene_actor_query(1, name, actor_class, scene_class))
end

-- Inspect an exact direct slot found while browsing a Scene.
function inspect_actor_slot(path, slot, actor_class, expected_name)
    return describe_actor(fdk.scene_actor_slot_query(path, slot, actor_class, expected_name))
end

-- Notify a mod when a named landmark's stored position, flags or selection changes.
function watch_landmark(name, actor_class, scene_class, callback)
    local query = fdk.scene_actor_query(1, name, actor_class, scene_class)
    return query:observe_properties({'position', 'update_flags'}, 0.1, callback or function(sample)
        local v = sample.values
        if v then
            print(string.format('%s flags %d at (%.3f, %.3f, %.3f)', name, v.update_flags, table.unpack(v.position)))
        else
            print(string.format('%s: %s (%d matches)', name, sample.state, sample.count))
        end
    end)
end

-- Discover the Actor classes stored directly in one Scene.
function scene_actor_classes(index)
    if fdk.binding_kind("engine.scene_tree") ~= "typed" then return nil end
    local tree = fdk.scene_tree_snapshot(true)
    if not tree then return nil end
    assert(math.type(index) == "integer" and tree.nodes[index], "Select a Scene index in this tree")
    local node = tree.nodes[index]
    local lines = {string.format("[%d] %s (%d Actors)", index, node.class_name, node.actor_count)}
    for _, row in ipairs(node.classes) do
        lines[#lines+1] = string.format("%d  %s", row.count, row.class_name)
    end
    return table.concat(lines, "\n")
end

-- List exact-class neighbors in the player's own Scene, nearest first.
function nearby_player_report(class_name, limit)
    if fdk.binding_kind("engine.controlled_character") ~= "typed" then return nil end
    local sample = fdk.nearby_player_actors(class_name, limit)
    if not sample then return nil end
    local lines = {string.format("%d matching Actors", sample.total)}
    for _, actor in ipairs(sample.neighbors) do
        lines[#lines+1] = string.format("[%d] %s  %.3f", actor.scene_slot, actor.stored_name,
                                        math.sqrt(actor.distance_squared))
    end
    return table.concat(lines, "\n")
end

function current_scene_observer_status()
    return '{"observations":' .. observations .. ',"interruptions":' .. interruptions ..
        ',"interrupted":' .. tostring(interrupted) .. ',"snapshot":' ..
        (current and ('{"kind":' .. quote(current.kind) .. ',"value":' ..
         quote(current.value) .. ',"atomic":false}') or 'null') .. '}'
end

function player_resource_report()
    local full = fdk.binding_kind("engine.player_resources") == "typed"
    if not full and fdk.binding_kind("engine.player_health_sample") ~= "typed" then return nil end
    local values = fdk.player_resources()
    if not values then return "Selected character resources unavailable" end
    if not full then return string.format("HP %d/%d", values.hp, values.max_hp) end
    return string.format("HP %d/%d  EP %d/%d  CP %d/%d",
        values.hp, values.max_hp, values.ep, values.max_ep, values.cp, values.max_cp)
end

function watch_selected_health(seconds)
    local sample, calls, interrupted = nil, 0, false
    local timer = fdk.observe_controlled_character_health(seconds, function(current)
        sample, calls, interrupted = current, calls + 1, false
    end, true, function()
        sample, interrupted = nil, true
    end)
    return timer, function() return sample, calls, interrupted end
end

-- Follow the Horizon turn-battle flag alongside selected-character health.
function watch_turn_battle(seconds, callback, on_interruption)
    if fdk.binding_kind("engine.turn_battle") ~= "typed" then return nil end
    return fdk.observe_turn_battle(seconds, callback or function(sample)
        local status = sample and (sample.active and "active" or "inactive") or "unavailable"
        print("CurrentSceneObserver turn battle " .. status)
    end, on_interruption)
end

fdk.on("stop", function() print("CurrentSceneObserver stopped") end)
