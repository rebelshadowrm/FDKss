-- Compare the current selected player's stored coordinates with a named field observation.
local suffix = ".fwp"

local function filename(name)
    assert(type(name) == "string" and #name > 0, "Expected a bookmark name")
    return name .. suffix
end

local function current_build()
    local build = fdk.call("game.build_sha256"):lower()
    assert(#build == 64 and build:match("^[0-9a-f]+$"), "Expected a pinned game build")
    return build
end

function field_bookmarks()
    local names = {}
    for _, file in ipairs(fdk.list_data()) do
        if file:sub(-#suffix) == suffix then
            names[#names + 1] = file:sub(1, -#suffix - 1)
        end
    end
    return names
end

local format = "<c4c64s1s1ddd"

function save_field_bookmark(name)
    local file = filename(name)
    local sample = assert(fdk.player_location_snapshot(), "Player location unavailable")
    local data = string.pack(format, "FWP1", current_build(), sample.scene_kind,
                             sample.scene_value, table.unpack(sample.position))
    return fdk.save_new_data(file, data)
end

local function read_field_bookmark(name)
    local data = assert(fdk.read_data(filename(name)), "Bookmark unavailable")
    local magic, build, kind, scene, x, y, z, next_byte = string.unpack(format, data)
    assert(magic == "FWP1" and next_byte == #data + 1, "Invalid field bookmark")
    assert(build == current_build(), "Bookmark belongs to another build")
    for _, component in ipairs({x, y, z}) do
        assert(math.abs(component) <= 0x1.fffffep127, "Invalid stored coordinate")
    end
    return {scene_kind=kind, scene_value=scene, position={x,y,z}}
end

local function matching_player_location(saved)
    local current = assert(fdk.player_location_snapshot(), "Player location unavailable")
    assert(current.scene_kind == saved.scene_kind and current.scene_value == saved.scene_value, "Bookmark belongs to another Scene")
    return current
end

local function comparison(saved, current)
    local x,y,z = table.unpack(saved.position)
    local dx, dy, dz = x-current.position[1], y-current.position[2], z-current.position[3]
    return {saved = {x, y, z}, current = current.position, delta = {dx, dy, dz},
            coordinate_distance = math.sqrt(dx*dx + dy*dy + dz*dz)}
end

function compare_field_bookmark(name)
    local saved = read_field_bookmark(name)
    return comparison(saved, matching_player_location(saved))
end

-- Track distance to the saved point until the original selection fails a check.
function bind_field_bookmark(name)
    local saved = read_field_bookmark(name)
    local read, initial = fdk.bind_player_location()
    if not read then return nil, initial end
    assert(initial.scene_kind == saved.scene_kind and initial.scene_value == saved.scene_value, "Bookmark belongs to another Scene")
    local function compare(...)
        assert(select('#', ...) == 0, "A bookmark reader takes no arguments")
        local current, reason = read()
        if not current then return nil, reason end
        return comparison(saved, current)
    end
    return compare, comparison(saved, initial)
end

function return_to_field_bookmark(name)
    local slot_edit = fdk.binding_kind('engine.set_scene_actor_position_if_current') == 'typed'
    assert(slot_edit or fdk.binding_kind('engine.set_player_actor_position_if_current') == 'typed', 'Bookmark return unavailable')
    local saved = read_field_bookmark(name)
    local current = matching_player_location(saved)
    if slot_edit then
        local locator = assert(fdk.controlled_character_slot(), 'Selected player slot unavailable')
        local scene = fdk.scene_identity()
        if not scene or scene.kind ~= saved.scene_kind or scene.value ~= saved.scene_value then
            return {state='selection_changed', atomic=false}
        end
        return fdk.set_scene_actor_position_if_current(locator, current.position, saved.position)
    end
    local actor = assert(fdk.current_player_actor(), 'Guarded player unavailable')
    local locations = assert(actor:scene_locations(1), 'Player Scene unavailable')
    local location = assert(locations.locations[1], 'Player has no Scene slot')
    local sample = assert(actor:copy_properties({'class', 'name', 'position'}), 'Guarded player changed')
    local values = sample.values
    for i = 1, 3 do
        assert(values.position[i] == current.position[i], 'Player moved during bookmark selection')
    end
    local locator = {path=location.path, direct_slot=location.direct_slot, class_name=values.class, first_name=values.name}
    local plan = assert(fdk.prepare_scene_actor_position_edit(locator, current.position, saved.position), 'Player slot changed')
    local scene = fdk.scene_identity()
    if not scene or scene.kind ~= saved.scene_kind or scene.value ~= saved.scene_value then
        plan.cancel()
        return {state='selection_changed', atomic=false}
    end
    return plan.commit()
end

function watch_field_bookmark(name, radius, callback)
    return fdk.observe_player_region(read_field_bookmark(name), radius, 0.1, callback or function(state)
        print(name .. ": " .. state)
    end)
end

-- Locate a named Actor in the selected player's current Scene.
function field_waypoint(class_name, name)
    if fdk.binding_kind('engine.controlled_character') ~= 'typed' then return 'Waypoint lookup unavailable' end
    local mark = fdk.player_waypoint(class_name, name)
    if not mark then return 'Player unavailable' end
    if mark.state ~= 'unique' then return string.format('%s: %s (%d matches)', name, mark.state, mark.count) end
    return string.format('%s: %.3f units, delta (%.3f, %.3f, %.3f)', name, mark.distance, table.unpack(mark.delta))
end
