#pragma once

namespace combat_observation {
inline constexpr char lua[] = R"lua(
    local function typed(name)
        return fdk.binding_kind('engine.' .. name) == 'typed'
    end

    function fdk.combat_observation_capabilities()
        local activity, resources
        if typed('battle_activity') then
            activity = 'battle_activity'
        elseif typed('turn_battle') then
            activity = 'turn_battle'
        elseif typed('wave_battle') then
            activity = 'wave_battle'
        end
        if typed('player_resources') and (typed('get') or
                (typed('player_resource_sample') and typed('current_scene') and typed('scene_load'))) then
            resources = 'player_resources'
        elseif typed('player_health_sample') and typed('current_scene') and typed('scene_load') then
            resources = 'player_health'
        elseif typed('controlled_party_member') and typed('current_scene') then
            resources = 'controlled_party_member'
        end
        local resource_changes, resource_target_status
        if typed('hook_supported') and fdk.invoke('engine.hook_supported', 'status.resource_change') then
            resource_changes = 'status.resource_change'
            if typed('resource_battle_membership') then resource_target_status = 'roster_status_word' end
        end
        local party_resources
        if typed('party_member') and typed('current_scene') and typed('scene_load') then
            party_resources = 'party_member'
        end
        return {activity=activity, resources=resources, party_resources=party_resources,
                resource_changes=resource_changes, resource_target_status=resource_target_status,
                action_attribution=false}
    end

    local function observe_activity(basis, seconds, callback)
        local observe = ({battle_activity=fdk.observe_battle_activity,turn_battle=fdk.observe_turn_battle,
                          wave_battle=fdk.observe_wave_battle})[basis]
        local last_window = 0
        local window, seen_inactive

        local function emit(state, sample)
            local boundary
            if state == 'active' and not window then
                last_window = last_window + 1
                window = last_window
                boundary = seen_inactive and 'observed_start' or 'initially_active'
            elseif state ~= 'active' and window then
                boundary = state == 'inactive' and 'observed_end' or 'lost'
            end

            local row = {state=state, window_id=window, boundary=boundary}
            if sample then
                row.roster_count = sample.roster_count
                row.raw_flags = sample.raw_flags
            end
            if state ~= 'active' then window = nil end
            seen_inactive = state == 'inactive'
            callback(row)
        end

        return observe(seconds, function(sample)
            local state = 'unavailable'
            if sample then state = sample.active and 'active' or 'inactive' end
            emit(state, sample)
        end, function() emit('interrupted') end)
    end

    local function resource_value(current, maximum, previous)
        return {current=current, maximum=maximum, delta=previous and current-previous}
    end

    local function observe_nordics_resources(seconds, callback, party_id)
        local scope, unavailable = 0, false
        local function sample_health(sample, previous)
            if not sample or not sample.scene_kind then
                if not unavailable then
                    unavailable = true
                    callback({state='unavailable'})
                end
                return
            end
            local continuous = not unavailable and previous and
                sample.scene_kind == previous.scene_kind and sample.scene_value == previous.scene_value and
                sample.scene_load_sequence == previous.scene_load_sequence and
                sample.scene_count == previous.scene_count and sample.stored_name == previous.stored_name and
                sample.stored_name_hash == previous.stored_name_hash and
                sample.character_id == previous.character_id and sample.party_row == previous.party_row
            if not continuous then scope = scope + 1 end
            unavailable = false
            callback({state='present', subject=party_id and 'party_member' or 'selected_character', scope=scope,
                      party_id=sample.character_id, controlled=party_id and sample.controlled,
                      values={hp=resource_value(sample.current_hp, sample.maximum_hp,
                                                continuous and previous.current_hp or nil)}})
        end
        local function interrupt()
            unavailable = false
            callback({state='interrupted'})
        end
        if party_id then return fdk.observe_party_member(party_id, seconds, sample_health, true, interrupt) end
        return fdk.observe_controlled_party_member(seconds, sample_health, true, interrupt)
    end

    local function observe_resources(basis, seconds, callback)
        if basis == 'controlled_party_member' then return observe_nordics_resources(seconds, callback) end
        return fdk.observe_player_resources(seconds, function(sample, previous)
            local row = {state=sample.state}
            if sample.state == 'present' then
                if previous and previous.scope ~= sample.scope then previous = nil end
                row.subject, row.scope = 'selected_character', sample.scope
                row.values = {
                    hp=resource_value(sample.hp, sample.max_hp, previous and previous.hp),
                }
                if basis == 'player_resources' then
                    row.values.ep = resource_value(sample.ep, sample.max_ep, previous and previous.ep)
                    row.values.cp = resource_value(sample.cp, sample.max_cp, previous and previous.cp)
                end
            end
            callback(row)
        end)
    end

    function fdk.observe_combat(stream, seconds, callback, ...)
        local count,party_id = select('#', ...), ...
        if stream == 'party_resources' then
            assert(count == 1 and math.type(party_id) == 'integer' and (party_id == 1 or party_id == 2),
                   'expected party resources for party ID 1 or 2')
        else
            assert(count == 0 and (stream == 'activity' or stream == 'resources'),
                   'expected combat observation stream activity, resources or party_resources')
        end
        assert(type(seconds) == 'number' and seconds >= 0.01 and seconds <= 60 and type(callback) == 'function',
               'expected combat observation interval of 0.01..60 seconds and a callback')
        local basis = fdk.combat_observation_capabilities()[stream]
        if not basis then return nil, 'unsupported' end
        local sequence = 0
        local function emit(row)
            sequence = sequence + 1
            row.kind, row.basis, row.sequence = stream, basis, sequence
            if party_id then row.party_id = party_id end
            callback(row)
        end
        if stream == 'activity' then return observe_activity(basis, seconds, emit) end
        if stream == 'party_resources' then return observe_nordics_resources(seconds, emit, party_id) end
        return observe_resources(basis, seconds, emit)
    end
)lua";
}
