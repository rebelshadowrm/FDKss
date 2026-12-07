-- Inspect the three local basis vectors for a copied XYZW rotation.
function rotation_axes(q)
    return {
        x = fdk.rotate_vector(q, {1, 0, 0}),
        y = fdk.rotate_vector(q, {0, 1, 0}),
        z = fdk.rotate_vector(q, {0, 0, 1}),
    }
end

-- Read the selected character's stored orientation and rotate each basis vector.
function player_axes()
    local rotation
    if fdk.binding_kind('engine.controlled_character') == 'typed' then
        local character = fdk.controlled_character_snapshot()
        if not character then return nil end
        rotation = character.rotation_xyzw
    elseif fdk.binding_kind('engine.list') == 'typed' then
        local actor = fdk.current_player_actor()
        if not actor then return nil end
        rotation = actor:copy_properties({'rotation_xyzw'}).values.rotation_xyzw
    else
        return nil
    end
    return rotation_axes(rotation)
end

-- Inspect the orientation of each nearby reference with the requested class.
function nearby_actor_axes(name, class_name, limit)
    local sample = fdk.nearby_scene_actors(1, name, limit or 4, class_name)
    if sample and sample.state == 'unique' then
        for _, neighbor in ipairs(sample.neighbors) do
            neighbor.axes = rotation_axes(neighbor.actor.rotation_xyzw)
        end
    end
    return sample
end

-- Measure the displacement between two named landmarks in their Scene.
function measure_landmarks(first_name, second_name)
    local pair = fdk.scene_actor_pair_distance(1, first_name, second_name)
    if not pair then return 'Scene unavailable' end
    if pair.state ~= 'unique' then
        return string.format('%s (%d, %d matches)', pair.state, pair.first_count, pair.second_count)
    end
    return string.format('Scene %d, distance %.3f, delta (%.3f, %.3f, %.3f)',
        pair.scene_index, pair.distance, table.unpack(pair.delta))
end

function actor_axes(name, class_name)
    assert(fdk.binding_kind('engine.rotate_vector') == 'typed', 'Actor axis rotation unavailable')
    local pose = fdk.scene_actor_transform_snapshot(1, name, class_name)
    if not pose or pose.state ~= 'unique' then return pose end
    local axes = rotation_axes(pose.rotation_xyzw)
    axes.state, axes.count, axes.actor_class = pose.state, pose.count, pose.actor_class
    return axes
end
