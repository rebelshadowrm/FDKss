-- Run from the mod console. Loading this mod makes no edits.
function inspect_actor_methods(actor)
    local schema = actor:method_schema()
    if not schema then return nil end
    local methods, values = {}, {}
    for _, method in ipairs(schema) do
        methods[#methods+1] = method.name
        if not method.mutates and method.argument_count == 0 then
            values[method.name] = table.pack(actor:call(method.name))
        end
    end
    return methods, values
end

function editable_values(root)
    local receiver = type(root) == 'string' and fdk.object(root) or root
    local schema = type(receiver) == 'table' and rawget(receiver, 'matching_slots') and
        receiver:property_schema() or receiver:property_schema(true)
    local names = {}
    for _, field in ipairs(schema) do
        if field.conditional_write then names[#names + 1] = field.name end
    end
    if #names == 0 then return {} end
    local snapshot = receiver:copy_properties(names)
    return snapshot and snapshot.values
end

function tune_property(root, name, expected, replacement)
    local receiver = type(root) == 'string' and fdk.object(root) or root
    return receiver:set_property_if_current(name, expected, replacement)
end

function prepare_slot_resource_edit(locator, resource, expected, replacement)
    return fdk.prepare_scene_actor_resource_edit(locator, resource, expected, replacement)
end

function tune_slot_resource(locator, resource, expected, replacement)
    return fdk.set_scene_actor_resource_if_current(locator, resource, expected, replacement)
end

function prepare_slot_position_edit(locator, expected, replacement)
    return fdk.prepare_scene_actor_position_edit(locator, expected, replacement)
end

function watch_actor_field(actor, name)
    local function format_value(value)
        if type(value) == 'table' then
            return string.format('(%.9g, %.9g, %.9g)', value[1], value[2], value[3])
        end
        return tostring(value)
    end
    return actor:observe_properties({name}, 0.05, function(current, previous, initial)
        if initial then
            print(name .. " = " .. format_value(current.values[name]))
        else
            print(name .. " = " .. format_value(previous.values[name]) .. " -> " .. format_value(current.values[name]))
        end
    end)
end

function watch_actor_conditions(actor)
    return actor:observe_conditions(0.1, function(current, previous)
        if not current then
            print('Condition storage unavailable')
            return
        end
        print(string.format('%d condition records', #current))
        for i, row in ipairs(current) do
            if not previous or not previous[i] or previous[i].raw_bytes ~= row.raw_bytes then
                print(string.format('Row %d has raw key %08x', i, row.raw_key))
            end
        end
    end, function(reason)
        print('Condition observation stopped: ' .. reason)
    end)
end
