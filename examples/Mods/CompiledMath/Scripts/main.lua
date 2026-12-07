local function read_program()
    if fdk.binding_kind("game.mod_directory") ~= "string" then
        return assert(fdk.read_data("math.scp"), "Expected math.scp in the mod's Data directory")
    end
    local path = fdk.call("game.mod_directory") .. "/" .. fdk.mod_name .. "/math.scp"
    local file = assert(io.open(path, "rb"), "Expected the compiled math.scp alongside Scripts")
    local bytes, reason = file:read(1024 * 1024 + 1)
    file:close()
    assert(bytes, reason or "Compiled math.scp is empty")
    assert(#bytes <= 1024 * 1024, "Compiled math.scp exceeds 1 MiB")
    return bytes
end

local function run_function(bytes, name, ...)
    local job = fdk.call_compiled_async(bytes, name, 8, ...)
    local token
    token = fdk.on_script_job_finished(function(result)
        if result.id ~= job then return end
        fdk.off(token)
        if result.status == "complete" then
            fdk.log(string.format("Compiled %s = %s after %d slices",
                name == "Sum" and "sum" or name, tostring(result.result), result.slices))
        else
            fdk.log("Compiled job " .. result.status .. " " .. result.failure)
        end
        fdk.discard_script_job_result(job)
    end)
    return job
end

-- Run another sum at any time from this mod's console, e.g. return compiled_sum(7).
function compiled_sum(n)
    assert(math.type(n) == "integer" and n >= 0, "Expected a nonnegative integer")
    return run_function(read_program(), "Sum", n)
end

function compiled_math_functions(first)
    local page = fdk.compiled_functions(read_program(), first or 0, 8)
    local lines = {}
    for _, row in ipairs(page.entries) do
        lines[#lines+1] = string.format("%d  %s  (%d of %d arguments required)",
            row.index, row.name, row.required_count, row.input_count)
    end
    return table.concat(lines, "\n"), page.next_index
end

function compiled_math_run(index, ...)
    local bytes = read_program()
    local signature = assert(fdk.compiled_parameters_at(bytes, index), "Function index absent")
    return run_function(bytes, signature.name, ...)
end

if fdk.binding_kind("engine.script_compiled_async") == "typed" then compiled_sum(5) end
