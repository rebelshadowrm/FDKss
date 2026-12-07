---@meta

---@param name string Exact name of a global or mod-local native binding.
---@return "string"|"typed"|nil kind Invocation convention for this binding.
function fdk.binding_kind(name) end

---@alias FDKssScalarType "nil"|"boolean"|"integer"|"number"|"string"
---@class FDKssBindingSignature
---@field parameters FDKssScalarType[]
---@field returns FDKssScalarType[]
---@param name string Exact name visible to this mod.
---@return FDKssBindingSignature? signature Fresh copy when a fixed signature is declared.
function fdk.binding_signature(name) end

---@param prefix? string Literal, case-sensitive binding name prefix.
---@return table<string,"string"|"typed"> bindings Fresh map visible to the calling mod.
function fdk.bindings(prefix) end
