-- In this mod's console, run: return show_registrations('ai_default_p')
function show_registrations(name)
    if fdk.binding_kind('engine.script_registrations') ~= 'typed' then
        return 'Script registrations unavailable'
    end
    local snapshot = fdk.script(name):registrations()
    if not snapshot then return 'Script manager absent' end
    local lines = {string.format('%s has %d registrations', name, #snapshot.entries)}
    for _, entry in ipairs(snapshot.entries) do
        lines[#lines+1] = string.format('slot %d, owner %u, group %u, references %d',
            entry.index, entry.owner, entry.group, entry.references)
    end
    return table.concat(lines, '\n')
end

function show_registered_variable(script_name, owner, group, variable)
    local copy = fdk.script(script_name):registered_variable(owner, group, variable)
    if not copy then return 'Registration or variable absent' end
    return string.format('slot %d, owner %u, group %u, %s = %s (raw %08x)',
        copy.registration_index, copy.owner, copy.group, copy.name, tostring(copy.value), copy.raw_value)
end

function watch_script_owners(script_name)
    return fdk.script(script_name):observe_registrations(0.1, function(change)
        fdk.log(string.format('%s registrations %d, added %d, removed %d, changed %d%s',
            change.name, change.count, #change.added, #change.removed, #change.changed,
            change.initial and ' (initial)' or ''))
    end, function() fdk.log(script_name .. ' registrations unavailable') end)
end

-- Returns a timer token. Use fdk.cancel_timer(token) in this mod to stop.
function watch_registered_variable(script_name, owner, group, variable)
    local label = string.format('%s owner %u group %u %s', script_name, owner, group, variable)
    return fdk.script(script_name):observe_registered_variable(owner, group, variable, 0.1, function(copy)
        if copy then
            fdk.log(string.format('%s = %s (raw %08x)', label, tostring(copy.value), copy.raw_value))
        else
            fdk.log(label .. ' absent')
        end
    end, function() fdk.log(label .. ' read interrupted') end)
end

-- Display up to eight current declarations, starting at a zero-based index.
function show_registered_page(script_name, owner, group, first)
    if fdk.binding_kind('engine.script_registered_variables') ~= 'typed' then
        return 'Registered variable inspection unavailable'
    end
    local page = fdk.script(script_name):registered_variables(owner, group, first or 0, 8)
    if not page then return '' end
    local lines = {}
    for _, copy in ipairs(page.entries) do
        lines[#lines+1] = string.format('%d  %s = %s', copy.index, copy.name, tostring(copy.value))
    end
    return table.concat(lines, '\n'), page.next_index
end

-- Page through a single owner's function declarations, including optional arguments.
function show_registered_functions(script_name, owner, group, first)
    local page = fdk.script(script_name):registered_functions(owner, group, first or 0, 8)
    if not page then return "Registration absent" end
    local lines = {string.format("%d functions, registration %d", page.total, page.registration_index)}
    for _, fn in ipairs(page.entries) do
        lines[#lines+1] = string.format("%d  %s  (%d of %d arguments required)",
            fn.index, fn.name, fn.required_count, fn.input_count)
    end
    return table.concat(lines, "\n"), page.next_index
end

-- Inspect a specific loaded registration when several owners use the same script.
function show_registered_parameters(script_name, owner, group, index)
    local signature = fdk.script(script_name):registered_parameters_at(owner, group, index)
    if not signature then return 'Registration or function absent' end
    local lines = {string.format('%s, slot %d, %d of %d required', signature.name,
        signature.registration_index, signature.required_count, #signature.parameters)}
    for _, p in ipairs(signature.parameters) do
        lines[#lines+1] = string.format('arg %d: %08x%s%s', p.index, p.raw_metadata,
            p.by_reference and ' by reference' or '',
            p.raw_default and string.format(' default %08x', p.raw_default) or '')
    end
    return table.concat(lines, '\n')
end

function preview_registered_minimum(script_name, owner, group, left, right)
    return fdk.script(script_name):preview_registered_pure(owner, group, 'math_min', left, right)
end

-- Run the loaded animation script's pure speed calculation in a private VM job.
function calculate_registered_speed(script_name, owner, group, speed)
    local job = fdk.script(script_name):call_registered_pure_async(owner, group, 'AdjustSpeed', 2, speed)
    local token
    token = fdk.on_script_job_finished(function(result)
        if result.id ~= job then return end
        fdk.off(token)
        print('Registered speed calculation', result.status, result.result, result.slices)
        fdk.discard_script_job_result(job)
    end)
    return job
end
