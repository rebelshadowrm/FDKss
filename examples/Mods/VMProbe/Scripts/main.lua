local pres, posts = 0, 0
local last
-- This selector occurs naturally in the pinned Sky2 field fixture.
local selected, selected_count = nil, 0
function implemented_vm_commands(group)
    return fdk.command_group(group):command_ids()
end
local installed, token = pcall(function()
    for _, id in ipairs(implemented_vm_commands(1)) do
        if id == 46 then
            return fdk.observe_script_command(1, id, function(event)
                selected, selected_count = event, selected_count + 1
            end)
        end
    end
    error('group 1 has no command 46')
end)
if not installed then fdk.log('Command 1/46 observer unavailable: ' .. tostring(token)) end
function selected_vm_command() return selected, selected_count end
function stop_selected_vm_command() return installed and fdk.unhook(token) end
local completed, completed_count = nil, 0
local observing, completion_token = pcall(fdk.observe_script_command_completion, 1, 46, function(event)
    completed, completed_count = event, completed_count + 1
end)
function selected_vm_command_completion() return completed, completed_count end
function stop_selected_vm_command_completion() return observing and fdk.unhook(completion_token) end
function record_vm_command_completions(capacity)
    return fdk.script_command_completion_history(1, 46, capacity)
end
function latest_vm_command()
    if not last then return nil end
    return {group=last.group, command=last.command, program=last.program, fn=last.fn,
            sample=fdk.decode_command_arguments(last.count,last.raw)}
end
fdk.observe_hook('script.command.capture', 'pre', function(group, command, program, fn, count, raw)
    pres = pres + 1
    last={group=group,command=command,program=program,fn=fn,count=count,raw=raw}
    if pres <= 3 then
        local sample=latest_vm_command().sample
        fdk.log(string.format('VM pre %d:%d %s/%s (%s arguments, %s)', group, command, program, fn,
                              tostring(count), sample.state))
    end
end)
fdk.observe_hook('script.command', 'post', function(group, command, program, fn, raw_arguments, result)
    posts = posts + 1
    if posts <= 3 then fdk.log(string.format('VM post %d:%d %s/%s result=%s', group, command, program, fn, tostring(result))) end
end)
fdk.on('stop', function() fdk.log(string.format('VM observed %d pre / %d post commands', pres, posts)) end)
