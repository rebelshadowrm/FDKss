-- Enable explicitly. Inspect actual objects in the current scene without writing properties.
local sampled = false
fdk.on('update', function()
    if sampled or fdk.binding_kind('engine.list') ~= 'typed' or not fdk.engine.scene.class then return end
    local actors = fdk.find_objects()
    local characters = fdk.find_objects('Actor@chara@sora')
    local controlled = fdk.engine.player.address
    local found = false
    for _, actor in ipairs(characters) do
        assert(type(actor.position_x) == 'number')
        assert(type(actor.position_y) == 'number')
        assert(type(actor.position_z) == 'number')
        if actor.address == controlled then found = true end
    end
    assert(not controlled or found, 'controlled actor missing from scene collection')
    assert(#characters <= #actors)
    assert(not pcall(fdk.invoke, 'engine.get', '@0:1:1', 'class'))
    assert(not pcall(fdk.invoke, 'engine.list', 0, 64, ''))
    print('scene objects passed', fdk.engine.scene.map_id, #actors, #characters, found)
    sampled = true
end)

-- Inspect a single match for the supplied exact fields in the currently supported collection.
function inspect_matching_actor(selector)
    local found = fdk.find_unique_actor(selector)
    if not found then return nil, "Scene absent" end
    if not found.actor then return nil, string.format("%s (%d matches)", found.state, found.count) end
    return found.actor:copy_properties({"class", "name", "entity_id", "position"}).values
end

function inspect_scene_pose(path, direct_slot, expected_class, expected_name)
    return fdk.copy_scene_actor_at_path(path, direct_slot, expected_class, expected_name)
end

-- Use one row of scene_actor_slots_by_path and its page's full slot_count.
-- Keep the reader for later updates. A refusal is final for this selection.
function bind_scene_pose(locator, slot_count)
    return fdk.bind_scene_actor_pose(locator.path, locator.direct_slot, locator.class_name,
                                     slot_count, locator.first_name)
end

-- On Kyoto, omit the selector to discover the value stored alongside the pose.
function inspect_scene_pose_with_selector(path, direct_slot, expected_name, expected_selector)
    return fdk.copy_scene_actor_pose_with_selector(path, direct_slot, expected_name, expected_selector)
end

function find_scene_character(path, actor_selector)
    return fdk.find_scene_actor_by_selector(path, actor_selector)
end

function inspect_scene_slot_properties(path, direct_slot, expected_class, expected_name, properties)
    local query = fdk.scene_actor_slot_query(path, direct_slot, expected_class, expected_name)
    if properties then return query:copy_properties(properties) end
    return query:property_schema()
end

function inspect_controlled_character_properties(properties)
    local locator = fdk.controlled_character_slot()
    if not locator then return nil end
    local sample = inspect_scene_slot_properties(locator.path, locator.direct_slot, locator.class_name,
                                                 locator.first_name, properties)
    return locator, sample
end

function inspect_scene_slots(path, first_slot, limit)
    return fdk.scene_actor_slots_by_path(path, first_slot, limit)
end

function inspect_scene_paths()
    return fdk.scene_paths_snapshot()
end

function inspect_enemy_health(path, direct_slot, expected_name)
    return fdk.scene_actor_health_at_path(path, direct_slot, expected_name)
end

function watch_scene_paths(seconds, callback, on_interruption)
    return fdk.observe_scene_paths(seconds, callback or function(current)
        print('Scene paths', current and current.scene_value or 'absent', current and current.scene_count or 0)
    end, on_interruption)
end

local function pose_callbacks()
    local latest, gap, samples = nil, nil, 0
    local function receive(current)
        latest, gap, samples = current, nil, samples + 1
    end
    local function interrupt(reason)
        latest, gap = nil, reason
    end
    return receive, interrupt, function() return latest, gap, samples end
end

-- Search all direct Kyoto character slots each time. Only a unique result has a pose.
function watch_scene_character(path, actor_selector, seconds)
    local receive, interrupt, poll = pose_callbacks()
    return fdk.observe_scene_actor_by_selector(path, actor_selector, seconds, receive, interrupt), poll
end

-- Pass the owning page's slot_count last to interrupt on a changed count.
function watch_scene_pose(path, direct_slot, expected_class, expected_name, seconds, ...)
    local receive, interrupt, poll = pose_callbacks()
    return fdk.observe_scene_actor_at_path(path, direct_slot, expected_class, expected_name, seconds,
        receive, interrupt, ...), poll
end

-- Optional arguments are the full direct slot count, then the Kyoto selector.
function watch_scene_pose_with_selector(path, direct_slot, expected_name, seconds, ...)
    local receive, interrupt, poll = pose_callbacks()
    return fdk.observe_scene_actor_pose_with_selector(path, direct_slot, expected_name, seconds,
        receive, interrupt, ...), poll
end

function inspect_scene_slot(path, direct_slot, expected_class, expected_name)
    if fdk.binding_kind('engine.scene_actor_at_path') ~= 'typed' then return nil end
    local actor = fdk.scene_actor_at_path(path, direct_slot, expected_class, expected_name)
    if actor then return actor:copy_properties({'class', 'name', 'entity_id', 'position'}).values end
end
