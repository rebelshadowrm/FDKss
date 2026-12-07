-- Console workflow: start_combat_log(), combat_window_meter(), stop_combat_log(),
-- then export_combat_log('field.json'). Enable this example with enabled.txt.
local capacity = 96
local capture
local panel

local resource_names = {'hp', 'ep', 'cp'}
local activity_labels = {
    awaiting_activity='Waiting for activity', inactive='Inactive', unavailable='Unavailable',
    interrupted='Interrupted', unsupported='Unsupported',
}
local close_labels = {observed_end='Ended', lost='Observation lost', capture_stopped='Capture stopped'}

local function panel_text()
    if not capture then return 'Combat observation\nCapture ready' end
    local window = capture.window
    local lines = {'Combat observation', capture.timers and 'Recording' or 'Capture stopped'}
    if window then
        local state = window.state == 'active' and 'Active' or close_labels[window.closing]
        lines[#lines+1] = string.format('Window %d  |  %s', window.window_id, state)
    else
        lines[#lines+1] = 'Activity  |  ' .. (activity_labels[capture.activity_state] or capture.activity_state)
    end
    local meter = window and window.resources or capture.meter
    if meter.values then
        lines[#lines+1] = 'Sampled resources  |  gain / loss'
        for _, name in ipairs(resource_names) do
            local total = meter.values[name]
            if total then
                local row = string.format('%s %s / %s', name:upper(), total.current, total.maximum)
                if total.comparisons > 0 then
                    row = row .. string.format('  |  +%s / -%s', total.increase, total.decrease)
                end
                lines[#lines+1] = row
            end
        end
    elseif meter.state ~= 'unsupported' then
        local status = meter.state == 'awaiting_sample' and 'Waiting for a sample' or activity_labels[meter.state]
        lines[#lines+1] = 'Sampled resources  |  ' .. (status or meter.state)
    end
    if window and window.setter_effects then
        lines[#lines+1] = 'Copied setter changes  |  gain / loss'
        for _, name in ipairs(resource_names) do
            local total = window.setter_effects[name]
            if total then
                local row = name:upper() .. '  |  ' .. total.copied .. ' copied'
                if total.copied > 0 then row = row .. string.format('  |  +%s / -%s', total.increased, total.decreased) end
                if total.readback_unavailable > 0 then row = row .. '  |  ' .. total.readback_unavailable .. ' unavailable' end
                lines[#lines+1] = row
            end
        end
    end
    return table.concat(lines, '\n')
end

local function panel_revision()
    local _, revision = fdk.read_mod_snapshot(fdk.mod_name, 'overlay_text', 1)
    return revision
end

function hide_combat_meter()
    if not panel then return false end
    local view = panel
    panel = nil
    if view.token then fdk.off(view.token) end
    if not view.revision or panel_revision() == view.revision then
        if view.opened then fdk.mod_panel('close') end
        if view.revision then fdk.set_overlay_text(nil) end
    end
    return true
end

local function refresh_panel()
    if not fdk.mod_panel('selected') then hide_combat_meter(); return end
    if not panel.dirty then return end
    if panel_revision() ~= panel.revision then hide_combat_meter(); return end
    local text = panel_text()
    if text ~= panel.text then panel.revision, panel.text = fdk.set_overlay_text(text), text end
    panel.dirty = false
end

function show_combat_meter()
    if fdk.binding_kind('game.mod_panel') ~= 'typed' or fdk.binding_kind('game.overlay') ~= 'string' then
        return false, 'unsupported'
    end
    if panel and fdk.mod_panel('selected') and panel_revision() == panel.revision then return true end
    hide_combat_meter()
    local view = {text=panel_text()}
    panel = view
    local ok, failure = pcall(function()
        view.opened = fdk.mod_panel('open')
        if view.opened then
            view.revision = fdk.set_overlay_text(view.text)
            view.token = fdk.on('update', refresh_panel)
        end
    end)
    if not ok or not view.opened then
        hide_combat_meter()
        if not ok then error(failure, 0) end
        return false, 'unavailable'
    end
    return true
end

local function initial_resource_meter(state, party_id, party_ids)
    if not party_ids then return {state=state, party_id=party_id} end
    local members = fdk.json_array()
    for _, id in ipairs(party_ids) do
        members[id] = {state=state, party_id=id}
    end
    return {state='party_members', members=members}
end

local function update_resource_meter(meter, row, require_window_baseline)
    if row.state ~= 'present' then return {state=row.state, party_id=row.party_id} end
    local same_scope = meter.scope == row.scope
    if not same_scope then
        meter = {state='present', scope=row.scope, party_id=row.party_id, values={}}
    end
    meter.controlled = row.controlled
    for name, value in pairs(row.values) do
        local total = meter.values[name]
        if not total then
            total = {comparisons=0}
            meter.values[name] = total
        end
        if value.delta ~= nil and (same_scope or not require_window_baseline) then
            total.comparisons = total.comparisons + 1
            total.increase = (total.increase or 0) + math.max(0, value.delta)
            total.decrease = (total.decrease or 0) + math.max(0, -value.delta)
        end
        total.current, total.maximum = value.current, value.maximum
    end
    return meter
end

local function record_resources(meter, row, require_window_baseline)
    if not meter.members then return update_resource_meter(meter, row, require_window_baseline) end
    local id = row.party_id
    meter.members[id] = update_resource_meter(meter.members[id], row, require_window_baseline)
    return meter
end

local function close_window(window, closing, order)
    if window and window.state == 'active' then
        window.state, window.closing, window.close_order = 'closed', closing, order
    end
end

local function add_setter_effect(totals, row)
    local total = totals[row.resource]
    if not total then
        total = {first_order=row.order, deliveries=0, copied=0, readback_unavailable=0, unchanged=0, target_states={}}
        totals[row.resource] = total
    end
    total.last_order = row.order
    total.deliveries = total.deliveries + 1
    local target = row.target.state
    total.target_states[target] = (total.target_states[target] or 0) + 1
    if row.state == 'copied' then
        total.copied = total.copied + 1
        total.unchanged = total.unchanged + (row.delta == 0 and 1 or 0)
        total.increased = (total.increased or 0) + math.max(0, row.delta)
        total.decreased = (total.decreased or 0) + math.max(0, -row.delta)
    else
        total.readback_unavailable = total.readback_unavailable + 1
    end
end

local function record(session, row)
    session.count = session.count + 1
    row.order = session.count
    session.rows[(row.order - 1) % capacity + 1] = row
    if session.journal then print(fdk.encode_json(row)) end

    if row.kind == 'activity' then
        session.activity_state = row.state
        if row.state == 'active' then
            if row.boundary then
                session.window = {
                    state='active', basis=row.basis, window_id=row.window_id, opening=row.boundary, open_order=row.order,
                    resources=initial_resource_meter(session.sources.resources and 'awaiting_sample' or 'unsupported',
                                                     nil, session.sources.party_ids),
                    setter_effects=session.sources.resource_change and {} or nil,
                }
            end
            session.window.last_active_order = row.order
        elseif row.boundary then
            close_window(session.window, row.boundary, row.order)
        end
    elseif row.kind == 'resources' then
        session.meter = record_resources(session.meter, row, false)
        local window = session.window
        if window and window.state == 'active' then
            window.resources = record_resources(window.resources, row, true)
        end
    elseif row.kind == 'resource_change' then
        local window = session.window
        if window and window.state == 'active' then add_setter_effect(window.setter_effects, row) end
    end
    if panel then panel.dirty = true end
end

function start_combat_log(journal, resource_changes, party_id, target_status)
    assert(journal == nil or type(journal) == 'boolean', 'expected an optional journal flag')
    assert(resource_changes == nil or type(resource_changes) == 'boolean', 'expected an optional resource change flag')
    assert(target_status == nil or type(target_status) == 'boolean', 'expected an optional target status flag')
    assert(not target_status or resource_changes, 'target status requires resource change capture')
    assert(party_id == nil or party_id == 'both' or (math.type(party_id) == 'integer' and (party_id == 1 or party_id == 2)),
           'expected party ID 1, party ID 2, or "both"')
    assert(party_id == nil or not resource_changes, 'party HP and resource setter captures use separate runs')
    local party_ids
    if party_id == 'both' then
        party_ids = fdk.json_array()
        party_ids[1], party_ids[2] = 1, 2
        party_id = nil
    end
    local fixed_party = party_id or party_ids
    if capture and capture.timers then return false, 'already running' end
    local declared = fdk.combat_observation_capabilities()
    if resource_changes and not declared.resource_changes then return false, 'resource changes unsupported' end
    if target_status and not declared.resource_target_status then return false, 'resource target status unsupported' end
    if fixed_party and not declared.party_resources then return false, 'party resources unsupported' end
    local sources = {activity=declared.activity, resources=fixed_party and declared.party_resources or declared.resources,
                     party_id=party_id, party_ids=party_ids,
                     resource_change=resource_changes and declared.resource_changes or nil,
                     resource_target_status=target_status and declared.resource_target_status or nil,
                     action_attribution=declared.action_attribution}
    if not sources.activity and not sources.resources and not sources.resource_change then return false, 'unsupported' end
    local build = fdk.binding_kind('game.build_sha256') == 'string' and fdk.call('game.build_sha256') or nil
    local next_capture = {
        sources=sources, build=build, rows={}, count=0, timers={}, journal=journal,
        version=target_status and 5 or (party_ids and 4 or (party_id and 3 or (resource_changes and 2 or 1))),
        meter=initial_resource_meter(sources.resources and 'awaiting_sample' or 'unsupported', party_id, party_ids),
        activity_state=sources.activity and 'awaiting_activity' or 'unsupported',
    }
    local ok, failure = pcall(function()
        local function subscribe(stream, id)
            local function sample(row)
                row.kind = stream
                record(next_capture, row)
            end
            local token, reason
            if id then
                token, reason = fdk.observe_combat('party_resources', 0.10, sample, id)
            else
                token, reason = fdk.observe_combat(stream, 0.10, sample)
            end
            assert(token, reason)
            next_capture.timers[#next_capture.timers + 1] = token
        end
        if sources.activity then subscribe('activity') end
        if party_ids then
            for _, id in ipairs(party_ids) do subscribe('resources', id) end
        elseif sources.resources then
            subscribe('resources', party_id)
        end
        if sources.resource_change then
            local token, reason = fdk.on_combat_resource_change(function(row) record(next_capture, row) end, target_status)
            assert(token, reason)
            next_capture.setter_token = token
        end
    end)
    if not ok then
        for _, token in ipairs(next_capture.timers) do fdk.cancel_timer(token) end
        error(failure, 0)
    end
    capture = next_capture
    if panel then panel.dirty = true end
    if journal then
        print(fdk.encode_json({kind='start', format='fdkss.combat-observation-journal', version=capture.version,
                              build_sha256=build, sources=sources}))
    end
    return true
end

function stop_combat_log()
    if not capture or not capture.timers then return false end
    for _, token in ipairs(capture.timers) do fdk.cancel_timer(token) end
    if capture.setter_token then
        fdk.off(capture.setter_token)
        capture.setter_token = nil
    end
    capture.timers = nil
    close_window(capture.window, 'capture_stopped')
    if panel then panel.dirty = true end
    if capture.journal then print(fdk.encode_json({kind='stop', records=capture.count})) end
    return true
end

function combat_resource_meter()
    return fdk.encode_json(capture and capture.meter or {state='not_started'})
end

function combat_window_meter()
    if not capture then return fdk.encode_json({state='not_started'}) end
    return fdk.encode_json(capture.window or {state=capture.activity_state})
end

function export_combat_log(filename)
    if not capture or capture.timers then return false, 'stop the capture before exporting' end
    local dropped = math.max(0, capture.count - capacity)
    local records = fdk.json_array()
    for order = dropped + 1, capture.count do
        records[#records + 1] = capture.rows[(order - 1) % capacity + 1]
    end
    local bytes = fdk.encode_json({format='fdkss.combat-observation-log', version=capture.version,
        build_sha256=capture.build, sources=capture.sources, dropped_records=dropped, records=records})
    if not fdk.save_new_data(filename, bytes) then return false, 'file already exists' end
    return true
end

fdk.on('stop', function()
    stop_combat_log()
    hide_combat_meter()
end)
