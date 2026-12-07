-- In this mod's console, run nudge_player(0.01, -0.01), then undo_nudge().
local undo

local function position(actor)
    local p = actor:copy_properties({'position'}).values.position
    assert(actor:is_current_player(), 'Selected Actor is no longer the current player')
    return p
end

local function check_offsets(dx, dz)
    assert(type(dx) == 'number' and math.abs(dx) <= 0.25 and
           type(dz) == 'number' and math.abs(dz) <= 0.25, 'Expected X and Z offsets within +/-0.25')
end

local function target(p, dx, dz)
    local x = string.unpack('<f', string.pack('<f', p[1] + dx))
    local z = string.unpack('<f', string.pack('<f', p[3] + dz))
    return {x, p[2], z}
end

function nudge_player(dx, dz)
    assert(not undo, 'Undo or forget the previous nudge first')
    check_offsets(dx, dz)
    local actor = assert(fdk.current_player_actor(), 'Current player Scene Actor unavailable')
    local p = position(actor)
    local next_position = target(p, dx, dz)
    local result = actor:set_player_position_if_current(p, next_position)
    if result.submitted then
        undo = {x=p[1], z=p[3], moved_x=next_position[1], moved_z=next_position[3], actor=actor}
    end
    return result.submitted
end

function nudge_selected_field_player(dx, dz)
    check_offsets(dx, dz)
    assert(fdk.binding_kind('engine.controlled_character')=='typed' and
           fdk.binding_kind('engine.set_player_position_if_current')=='typed',
           'Selected Field Actor movement is unavailable')
    local snapshot = assert(fdk.controlled_character_snapshot(), 'Selected Field Actor unavailable')
    return fdk.set_player_position_if_current(snapshot.translation, target(snapshot.translation, dx, dz))
end

function turn_selected_field_player(radians)
    assert(type(radians)=='number' and math.abs(radians)<=2*math.pi, 'Expected yaw in radians within one turn')
    assert(fdk.binding_kind('engine.set_scene_actor_orientation_if_current')=='typed', 'Selected Field Actor turning is unavailable')
    local slot = assert(fdk.controlled_character_slot(), 'Selected Field Actor unavailable')
    local previous = fdk.controlled_character_orientation_snapshot()
    local yaw = string.unpack('<f', string.pack('<f', radians))
    local orientation = {yaw=yaw, rotation_xyzw={0, math.sin(yaw/2), 0, math.cos(yaw/2)}}
    return fdk.set_scene_actor_orientation_if_current(slot, previous, orientation)
end

function undo_nudge()
    if not undo then return false end
    local ok, selected = pcall(undo.actor.is_current_player, undo.actor)
    if not ok or not selected then return false end
    local p = position(undo.actor)
    if p[1] ~= undo.moved_x or p[3] ~= undo.moved_z then return false end
    local result = undo.actor:set_player_position_if_current(p, {undo.x, p[2], undo.z})
    if result.submitted then undo = nil end
    return result.submitted
end

function forget_nudge()
    undo = nil
end
