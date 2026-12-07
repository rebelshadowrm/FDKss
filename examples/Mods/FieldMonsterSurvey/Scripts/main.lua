local character_class = '.?AVActor@chara@sora@@'

function field_monster_survey(area_name, include_scene_locations)
    assert(area_name == nil or (type(area_name) == 'string' and #area_name <= 31 and
           area_name:match('^[A-Za-z0-9_.%-]+$')), 'expected a stored area name')
    if fdk.binding_kind('engine.actor_field_monster_setup') ~= 'typed' then return nil end
    assert(include_scene_locations == nil or type(include_scene_locations) == 'boolean', 'expected a Scene location option')
    if include_scene_locations then
        assert(fdk.binding_kind('engine.actor_scene_locations') == 'typed', 'Scene locations unavailable')
    end

    local monsters = fdk.json_array()
    for _, actor in ipairs(fdk.find_objects(character_class)) do
        if actor.class == character_class then
            local setup = actor:field_monster_setup()
            if setup and (area_name == nil or setup.area_name == area_name) then
                if #monsters == 256 then return {monsters=monsters, truncated=true} end
                setup.position = actor:copy_properties({'position'}).values.position
                if include_scene_locations then setup.scene_locations = actor:scene_locations() end
                monsters[#monsters+1] = setup
            end
        end
    end
    return {monsters=monsters, truncated=false}
end
