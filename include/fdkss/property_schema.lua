---@meta

---@class FdkPropertyDeclaration
---@field name string Name accepted by the selected root's property API.
---@field type "string"|"integer"|"number"|"boolean"|"vector3"|"quaternion"
---@field components? string[] Ordered source fields for a structured copy.
---@field writable boolean The adapter declares a setter for this property.
---@field conditional_write boolean The current adapter supports set_property_if_current for this root and field.

---@param root string A named Sky root, "actor", or a canonical "script_group:N" selector.
---@param structured? boolean Include supported structured copies and their conditional operations.
---@return FdkPropertyDeclaration[] declarations
function fdk.property_schema(root, structured) end
