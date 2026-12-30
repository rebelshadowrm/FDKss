-- Copy to Scripts/inspector_panel.lua and require('inspector_panel').
-- One copied panel per mod. No Lua objects cross the mod boundary.
local panel = {}
local channel = 'fdkss_inspector'
local current
local tickets = {}
local applying = false

local function text(value, limit)
    assert(type(value) == 'string' and #value > 0 and #value <= limit and
           utf8.len(value) and not value:find('[%z\1-\31\127]') and
           not value:find('\u{fffd}', 1, true), 'Invalid panel text')
    return value
end

local function fields(value, allowed)
    assert(type(value) == 'table' and getmetatable(value) == nil, 'Expected a plain panel table')
    for key in pairs(value) do
        assert(allowed[key], 'Unexpected panel field')
    end
end

local function copy(spec)
    fields(spec, {title=true, status=true, available=true, controls=true})
    local title, status, available, controls = spec.title, spec.status, spec.available, spec.controls
    assert(type(available) == 'boolean', 'Missing panel availability')
    local view = {title=text(title, 96), status=text(status, 512), available=available, controls={}}
    assert(type(controls) == 'table' and getmetatable(controls) == nil and
           #controls >= 1 and #controls <= 6, 'Expected 1 to 6 panel controls')
    for i in pairs(controls) do
        assert(math.type(i) == 'integer' and i >= 1 and i <= #controls, 'Expected a dense control list')
    end
    local values = {}
    for i = 1, #controls do
        local item = controls[i]
        fields(item, {id=true, label=true, value=true})
        local id, label, value = text(item.id, 32), text(item.label, 96), item.value
        assert(id:match('^[a-zA-Z][a-zA-Z0-9_%-]*$') and values[id] == nil, 'Invalid or duplicate control id')
        assert(type(value) == 'boolean', 'Expected a boolean setting')
        values[id] = value
        view.controls[i] = {id=id, label=label, value=value}
    end
    return {view=view, values=values, bytes=fdk.encode_json(view)}
end

local function publish(next_panel, handler)
    next_panel.revision = fdk.publish_mod_snapshot(channel, 1, next_panel.bytes)
    next_panel.handler = handler
    current, tickets = next_panel, {}
    return current.revision
end

---Publish status and a dense list of boolean settings. Return the copied revision.
---The handler receives (id, desired) and returns a replacement view or false to decline.
function panel.publish(spec, handler)
    assert(not applying, 'Return a new panel from the change handler')
    assert(type(handler) == 'function', 'Expected a panel change handler')
    return publish(copy(spec), handler)
end

function panel.withdraw()
    assert(not applying, 'Cannot withdraw during a change')
    if not current then return false end
    current, tickets = nil, {}
    return fdk.publish_mod_snapshot(channel, 1, nil)
end

local function owner()
    if not current or applying then return nil end
    local bytes, revision, instance = fdk.read_mod_snapshot(fdk.mod_name, channel, 1)
    if bytes == current.bytes and revision == current.revision then return instance end
end

local function remove(ticket)
    for i, entry in ipairs(tickets) do
        if entry.key == ticket then return table.remove(tickets, i) end
    end
end

-- Inspector protocol v1. A read also retires this client's last ticket. Since
-- commands run on the owner, a late write using that ticket can no longer apply.
function panel._view(ticket, previous)
    assert(type(ticket) == 'string' and #ticket == 32 and ticket:match('^[0-9a-f]+$'), 'Invalid panel ticket')
    remove(previous)
    local instance = owner()
    if not instance then return 'absent' end
    assert(not remove(ticket), 'Duplicate panel ticket')
    if current.view.available then
        if #tickets == 16 then table.remove(tickets, 1) end
        tickets[#tickets+1] = {key=ticket, instance=instance}
    end
    return fdk.encode_json({schema=1, mod=fdk.mod_name, instance=instance,
                            revision=current.revision, ticket=ticket, panel=current.view})
end

local function change(id, desired)
    local result = current.handler(id, desired)
    if result == false then return 'declined' end
    local replacement = copy(result)
    assert(replacement.values[id] == desired, 'Setting not confirmed')
    publish(replacement, current.handler)
    return 'applied'
end

function panel._apply(ticket, instance, revision, id, desired)
    local entry = remove(ticket)
    if not entry or entry.instance ~= instance or owner() ~= instance or
       current.revision ~= revision or type(desired) ~= 'boolean' or
       current.values[id] ~= (not desired) then return 'stale' end
    applying = true
    local ok, outcome = pcall(change, id, desired)
    applying = false
    if ok then return outcome end
    -- A callback can fail after changing author state. Drop the old controls
    -- and require a new publication. Never replay a possibly completed write.
    panel.withdraw()
    print('Inspector change unconfirmed', outcome)
    return 'unconfirmed'
end

return panel
