-- Enable the installed example and open inspector.py PID --panel GAME --mod SceneDisplay.
local panel = require('inspector_panel')
local config = require('configuration')

local function preferences()
    local value, revision = config.read('show_kind')
    assert(revision == 0 or type(value) == 'boolean', 'Invalid show_kind setting')
    return value == true, revision
end

local show_kind, revision = preferences()
local last = false
local needs_read = false

local function sample()
    local ok, scene = pcall(fdk.scene_identity)
    if ok then return scene end
end

local function same(left, right)
    return left == right or (left and right and left.kind == right.kind and left.value == right.value)
end

local function display(scene)
    local status = 'Scene identifier unavailable'
    if scene then
        status = show_kind and (scene.kind .. ' = ' .. scene.value) or scene.value
    end
    return {
        title = 'Stored scene identifier',
        status = status,
        available = scene ~= nil,
        controls = {{id='show_kind', label='Show identifier type', value=show_kind}},
    }
end

local function change(id, desired)
    local scene = sample()
    if needs_read or id ~= 'show_kind' or not scene or not same(scene, last) then return false end
    -- A write can fail before or after creating the next revision.
    -- A later timer reads back the preference without repeating the write.
    needs_read = true
    local next_revision = config.commit(id, revision, desired)
    if not next_revision then return false end
    show_kind, revision = desired, next_revision
    needs_read = false
    return display(scene)
end

local function refresh()
    if needs_read then
        local ok, value, current_revision = pcall(preferences)
        if not ok then
            if last ~= false then
                local view = display(nil)
                view.status = 'Waiting for saved preferences'
                panel.publish(view, change)
                last = false
            end
            return
        end
        show_kind, revision = value, current_revision
        last, needs_read = false, false
    end
    local scene = sample()
    if not same(scene, last) then
        panel.publish(display(scene), change)
        last = scene
    end
end

refresh()
local timer = fdk.every(0.5, refresh)
fdk.on('stop', function()
    fdk.cancel_timer(timer)
    panel.withdraw()
end)
