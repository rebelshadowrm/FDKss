---@meta

---@class FdkCompiledJobPreview
---@field result? integer|number|string Copied eventual result, which can also be nil.
---@field mode 'pure'|'private-wait'|'private-timer-read' Whole-program execution policy for this function.

---@param bytes string Owned compiled program bytes.
---@param fn string Function name.
---@param ... integer|number|nil Optional scalar arguments or omitted defaults.
---@return FdkCompiledJobPreview preview
function fdk.preview_compiled_job(bytes, fn, ...) end

---@class FdkScriptJobResult
---@field id integer ID in the current runtime.
---@field status 'queued'|'running'|'complete'|'cancelled'|'failed'
---@field result? integer|number|string Copied result on completion, which can also be nil.
---@field slices integer Number of owner-thread slices executed.
---@field failure string Empty unless the job failed.

---@param id integer Positive owned job ID.
---@return FdkScriptJobResult? result Nil for an unavailable job.
function fdk.script_job_result(id) end

---@return integer[] ids Active and retained job IDs owned by this mod, in submission order.
function fdk.script_job_ids() end

---@param id integer Positive owned job ID.
---@return boolean cancelled True when a queued or running owned job was cancelled.
function fdk.cancel_script_job(id) end

---@param id integer Positive owned job ID.
---@return boolean discarded True when an owned terminal result was released.
function fdk.discard_script_job_result(id) end

---@param id integer Positive owned job ID.
---@param seconds number Polling interval in 0.01..60 seconds.
---@param callback fun(result:FdkScriptJobResult?) Called once on completion, cancellation, failure or an unavailable result.
---@return integer token Cancel with fdk.cancel_timer.
function fdk.on_script_job_complete(id, seconds, callback) end

---@param callback fun(result:FdkScriptJobResult) Receives each newly serviced, retained terminal result owned by this mod.
---@return integer token Remove with fdk.off.
function fdk.on_script_job_finished(callback) end
