---@meta

---@class FdkActorMethodDeclaration
---@field name string Name accepted by the Actor's call method.
---@field receiver "actor"|"character" Required receiver family.
---@field argument_count integer Count after the method name.
---@field result_type "nil"|"string"|"integer"|"number"
---@field result_count integer Number of Lua results of the declared type.
---@field mutates boolean Whether calling the method writes engine state.

---@return FdkActorMethodDeclaration[] declarations
function fdk.actor_method_schema() end
