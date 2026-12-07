---@meta

---@class FdkPropertyReceiver
---@field method_schema fun(self:FdkPropertyReceiver):FdkActorMethodDeclaration[]|nil Guarded Scene Actor or player. A missing current player returns nil.
---@field property_schema fun(self:FdkPropertyReceiver,structured?:boolean):FdkPropertyDeclaration[] Declarations for this receiver, including inherited fields and available conditional edits.
---@field set_property_if_current fun(self:FdkPropertyReceiver,name:string,expected:number|number[],replacement:number|number[]):FdkPlayerResourceResult|FdkPlayerPositionResult|FdkTimeScaleResult|FdkPlayerCoordinateResult Named roots use their declarations. Guarded Scene characters support HP/EP/CP. A guarded current player also supports position.
---@field copy_properties fun(self:FdkPropertyReceiver,names:string[]):FdkPropertySnapshot? Copy declared fields after resolving the receiver.
---@field observe_properties fun(self:FdkPropertyReceiver,names:string[],seconds:number,callback:fun(current:FdkPropertySnapshot?,previous:FdkPropertySnapshot?,initial:boolean)):integer Revalidate on every sample. An expired Scene Actor cancels its timer.

---@class FdkPropertySnapshot
---@field root string Named engine root selector or actor for a Scene Actor reference.
---@field values table<string, string|number|boolean|number[]> Owned property values keyed by name. Position uses XYZ and rotation_xyzw uses XYZW.
---@field atomic false

---@param root string Named root or canonical command group selector.
---@param names string[] Dense array of 1 to 16 distinct declared property names, excluding address.
---@return FdkPropertySnapshot? snapshot Nil when the selected named root was absent.
function fdk.copy_object_properties(root, names) end

---@param root string Named engine root or canonical command group selector.
---@param names string[] Dense array of 1 to 16 distinct declared property names, excluding address.
---@param seconds number Sampling interval in 0.01..60 seconds.
---@param callback fun(current:FdkPropertySnapshot?,previous:FdkPropertySnapshot?,initial:boolean)
---@return integer token Cancel with fdk.cancel_timer.
function fdk.observe_object_properties(root, names, seconds, callback) end

---@class FdkTimeScaleResult
---@field applied boolean The verified Framework held the expected scale and the setter completed.
---@field previous number Stored value before the guarded edit.
---@field value number Written float32 value on success, or the observed value on mismatch.
---@field atomic false

---@param expected number Exact current scale as returned by the game.
---@param replacement number Requested scale in 0.25..2.
---@return FdkTimeScaleResult
function fdk.set_time_scale_if_current(expected,replacement) end

---@class FdkPlayerCoordinateResult
---@field applied boolean The current player held the expected coordinate and the placement call completed.
---@field previous number Stored coordinate before the guarded edit.
---@field value number Requested float32 coordinate on success, or the observed value on mismatch.
---@field atomic false

---@param axis 'x'|'y'|'z'
---@param expected number Exact stored coordinate as returned by the game.
---@param replacement number Requested coordinate within plus or minus 1000000.
---@return FdkPlayerCoordinateResult
function fdk.set_player_coordinate_if_current(axis, expected, replacement) end

---@class FdkPlayerResourceResult
---@field applied boolean The selected character resource matched and the verified setter completed.
---@field previous integer Stored resource before the guarded edit.
---@field value integer Verified clamped resource after the operation.
---@field maximum integer Observed maximum.
---@field atomic false

---@param name 'hp'|'ep'|'cp'
---@param expected integer Nonnegative current resource value.
---@param replacement integer Signed 32-bit replacement, clamped by the engine.
---@return FdkPlayerResourceResult
function fdk.set_player_resource_if_current(name, expected, replacement) end

---@class FdkSceneActorResourceResult
---@field state 'applied'|'value_changed'|'selection_changed'
---@field applied boolean?
---@field previous integer?
---@field value integer?
---@field maximum integer?
---@field atomic false

---@param locator FDKSceneActorLocator Exact Scene path, direct slot, class and first stored name.
---@param name 'hp'|'ep'|'cp' Horizon supports CP.
---@param expected integer Nonnegative current resource value.
---@param replacement integer Signed 32-bit replacement, clamped by the engine.
---@return FdkSceneActorResourceResult
function fdk.set_scene_actor_resource_if_current(locator, name, expected, replacement) end

---@class FdkPlayerPositionResult
---@field submitted boolean The expected XYZ position matched and the placement call was submitted.
---@field previous number[] Owned XYZ values from the native comparison.
---@field atomic false

---@param root string Named root from the current adapter's property schema.
---@param name string Property declared with conditional_write=true.
---@param expected number|number[] Exact observed value. Resources require integers. Position requires an XYZ array.
---@param replacement number|number[] Subject to the selected property's native limits.
---@return FdkTimeScaleResult|FdkPlayerCoordinateResult|FdkPlayerResourceResult|FdkPlayerPositionResult
function fdk.set_property_if_current(root, name, expected, replacement) end
