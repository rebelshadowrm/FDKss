---@meta

---@return {items:{item_id:integer,count:integer}[],atomic:false}? snapshot Nonzero stock in ascending ID order, or nil for missing storage.
function fdk.inventory_items() end

---@class FDKInventoryChange
---@field item_id integer
---@field before? integer Previous sampled count. Absent on a baseline.
---@field after integer Zero when the item is no longer held.
---@field delta? integer Signed net count since the previous sample in the same field.

---@class FDKInventoryChanges
---@field map_id string
---@field initial boolean
---@field held integer Number of distinct held item IDs.
---@field changes FDKInventoryChange[] Ascending item ID.
---@field atomic false

---@param seconds number
---@param callback fun(sample:FDKInventoryChanges)
---@param on_interruption? fun()
---@return integer timer
function fdk.observe_inventory_changes(seconds,callback,on_interruption) end

---@class FDKQuartzRule
---@field item_id integer
---@field duplicate_group integer Group compared with other equipped Quartz.
---@field duplicate_scope 'character'|'line'|'none'
---@field minimum_slot_level? integer Sky2's unsigned minimum. Sky1 checks the slot itself.
---@return {items:table<integer,FDKQuartzRule>,atomic:false}? snapshot By item ID, or nil for an absent Orbment table.
function fdk.quartz_catalog() end

---@class FDKOrbmentSlotDefinition
---@field index integer Zero-based ordinal among this character's definitions.
---@field line_id integer Stored line byte.
---@field element_restriction integer Stored element restriction, zero for unrestricted.
---@field level_bypass? boolean Sky1 only. A nonzero byte bypasses the slot level prerequisite.
---@param character integer
---@return {char_id:integer,slot_capacity:integer,slots:FDKOrbmentSlotDefinition[],atomic:false}? snapshot Nil for an absent table. An absent character has zero definitions.
function fdk.orbment_slot_definitions(character) end

---@class FDKQuartzItemDefinition
---@field item_id integer
---@field element integer
---@field characters integer[] Stored allowed character IDs in original order.
---@field any_character boolean True when the first stored ID is 65535.
---@param ids integer[] Select 1..64 distinct item IDs.
---@return {items:table<integer,FDKQuartzItemDefinition>,missing_ids:integer[],atomic:false}? snapshot Missing IDs include items outside the Quartz category.
function fdk.quartz_item_definitions(ids) end

---@class FDKItemDefinition
---@field item_id integer
---@field name? string Localized stored name bytes when requested and present.
---@field stack_size integer Stored uint32 stack limit from the loaded item row.
---@field return_limit integer Limit used by the original equipment return check.
---@class FDKItemDefinitions
---@field items table<integer,FDKItemDefinition> Present definitions, keyed by item ID.
---@field missing_ids integer[] Requested IDs with no row, in request order.
---@field atomic false
---@param ids integer[] From 1 through 64 distinct item IDs, each from 0 through 4999.
---@param with_names? boolean Request copied item names from this loaded table.
---@return FDKItemDefinitions? snapshot Nil if the item table owner is absent.
function fdk.item_definitions(ids,with_names) end

---@class FDKInventoryCounts
---@field counts table<integer, integer> Copied script-visible count keyed by each requested item ID.
---@field atomic false

---Read the stored item_count_get values on supported Sky builds. Pass 1 to 64
---distinct item IDs from 0 through 4999. A stable absent manager returns nil.
---A failed validation raises an error. The snapshot can outlive the update.
---@param ids integer[]
---@return FDKInventoryCounts?
function fdk.inventory_counts(ids) end

---@class FDKInventoryRecord
---@field count integer Stored script-visible count.
---@field acquisition_mark? boolean Stored acquisition mark for ordinary items. Absent for ID 0 and IDs 310 through 318.
---@param ids integer[] Select 1..64 distinct item IDs from 0 through 4999.
---@return {items:table<integer,FDKInventoryRecord>,atomic:false}? snapshot Nil for a stable absent manager.
function fdk.inventory_records(ids) end

---@class FDKBoundInventoryItem
---@field initial_count integer
---@field count integer
---@field count_delta integer Current count minus the count at binding.
---@field initial_acquisition_mark? boolean
---@field acquisition_mark? boolean
---@class FDKPlayerInventory
---@field map_id string
---@field items table<integer,FDKBoundInventoryItem>
---@field atomic false
---@alias FDKPlayerInventoryFailure "scene_changed"|"scene_unavailable"|"selection_changed"|"reference_changed"|"player_unavailable"|"inventory_unavailable"|"read_failed"
---@alias FDKPlayerInventoryReader fun():(FDKPlayerInventory?,FDKPlayerInventoryFailure?)

---Compare party stock on Sky 1 or Sky 2. The first failed map, player or
---inventory check ends the comparison. Marks are absent for ID 0 and IDs 310 through 318.
---@param ids integer[] Select 1..64 distinct item IDs from 0 through 4999.
---@return FDKPlayerInventoryReader? read
---@return FDKPlayerInventory|FDKPlayerInventoryFailure initial_or_reason
function fdk.bind_player_inventory(ids) end

---Observe the selected item counts by ID. A missing manager yields nil.
---The initial callback and each later change receive independent copies.
---A failed read cancels observation and invokes the optional failure handler.
---@param ids integer[]
---@param seconds number
---@param callback fun(current:table<integer,integer>?,previous:table<integer,integer>?,initial:boolean)
---@param on_failure? fun(reason:string)
---@return integer timer
function fdk.observe_inventory_counts(ids,seconds,callback,on_failure) end

---@class FDKQuartzSlot
---@field index integer Zero-based storage index.
---@field item_id integer Stored item word.
---@field level integer Stored slot-level word.

---@class FDKQuartzSlots
---@field char_id integer Requested character ID.
---@field present boolean Whether the character has a materialized record.
---@field slots FDKQuartzSlot[] Slots in storage order, or empty when absent.
---@field atomic false

---@param character integer Character ID from 0 through 65534.
---@return FDKQuartzSlots? A stable absent manager returns nil.
function fdk.quartz_slots(character) end

---@class FDKQuartzStockRequirement
---@field item_id integer
---@field desired_slots integer
---@field currently_slotted integer Equipped copies on the selected character.
---@field additional_copies integer Extra copies needed beyond that character's equipment.
---@field observed_inventory? integer Current spare quantity, if supported and readable.
---@field shortfall_against_observed_count? integer Additional copies still missing.
---@param character integer Stored character ID.
---@param desired integer[] All desired slot item IDs in slot order. Zero denotes an empty slot.
---@return {char_id:integer,current:FDKQuartzSlots,items:FDKQuartzStockRequirement[],atomic:false}? preview Rows sorted by item ID.
function fdk.quartz_stock_requirements(character,desired) end

---@class FDKQuartzInstallCheck
---@field index integer Zero-based slot.
---@field item_id integer Proposed incoming item, or zero for a removal.
---@field code? integer Projected per-build install check. Zero passes. Removals and unresolved checks have no code.
---@field reason string
---@param character integer Stored character ID.
---@param desired integer[] Desired items in slot order. Each install is checked against the current equipment.
---@return {char_id:integer,current:FDKQuartzSlots,checks:FDKQuartzInstallCheck[],atomic:false}? preview
function fdk.quartz_install_checks(character,desired) end

---@class FDKQuartzSlotOption
---@field item_id integer
---@field name? string Copied item name when available.
---@field count integer Observed spare inventory count.
---@field code? integer Projected install result, when resolved.
---@field reason string
---@param character integer Stored character ID.
---@param index integer Zero-based slot index.
---@param first_id? integer Inclusive first item ID. Use next_item_id for another page.
---@return {char_id:integer,index:integer,current:FDKQuartzSlots,options:FDKQuartzSlotOption[],next_item_id:integer?,atomic:false}? page
function fdk.quartz_slot_options(character,index,first_id) end

---Observe one character's equipped items and slot levels. Character absence
---has present=false. Missing manager storage yields nil. A validation failure
---cancels the timer and calls on_failure if supplied.
---@param character integer
---@param seconds number
---@param callback fun(current:FDKQuartzSlots?,previous:FDKQuartzSlots?,initial:boolean)
---@param on_failure? fun(reason:string)
---@return integer timer Cancel with fdk.cancel_timer.
function fdk.observe_quartz_slots(character,seconds,callback,on_failure) end

---@class FDKStoredCharacter
---@field char_id integer Direct character lookup ID from 0 through 65534.
---@field records integer Number of matching records in this copy.

---@class FDKStoredCharacters
---@field characters FDKStoredCharacter[] Distinct in-range IDs in storage order.
---@field excluded_records integer Number of records with an out-of-range ID.
---@field atomic false

---@return FDKStoredCharacters? A stable absent manager returns nil.
function fdk.stored_characters() end
