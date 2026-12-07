-- Run "return quartz_report(0)" in this mod's console to inspect character 0.
-- Characters and item IDs belong to the current game's pinned adapter.
local builds = {
    ["4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf"] = "sky1",
    ["d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf"] = "sky2"
}

function list_quartz_loadouts()
    local names = {}
    for _, filename in ipairs(fdk.list_data()) do
        if filename:sub(-5):lower() == ".json" then
            names[#names+1] = filename:sub(1, -6)
        end
    end
    return names
end

function quartz_characters()
    if fdk.binding_kind("engine.stored_character_ids") ~= "typed" then return "Character discovery unavailable" end
    local snapshot = fdk.stored_characters()
    if not snapshot then return "Character storage unavailable" end
    local labels = {}
    for _, character in ipairs(snapshot.characters) do
        local suffix = character.records > 1 and " (duplicate)" or ""
        labels[#labels+1] = tostring(character.char_id) .. suffix
    end
    return table.concat(labels, ", ")
end

local function equipped_ids(slots)
    local ids, seen = {}, {}
    for _, slot in ipairs(slots) do
        if slot.item_id < 5000 and not seen[slot.item_id] then
            ids[#ids+1] = slot.item_id
            seen[slot.item_id] = true
        end
    end
    return ids
end

function inspect_quartz(character, include_acquisition)
    assert(include_acquisition == nil or type(include_acquisition) == "boolean", "Expected optional acquisition marks")
    if fdk.binding_kind("engine.quartz_slots") ~= "typed" or
       fdk.binding_kind(include_acquisition and "engine.inventory_records" or "engine.inventory_counts") ~= "typed" then
        return nil, "Quartz inspection unavailable on this build"
    end
    local snapshot = fdk.quartz_slots(character)
    if not snapshot then return nil, "Character storage unavailable" end
    if not snapshot.present then return nil, "Character record absent" end

    local ids = equipped_ids(snapshot.slots)
    if #ids > 0 then
        local read_stock = include_acquisition and fdk.inventory_records or fdk.inventory_counts
        local stock = read_stock(ids)
        if not stock then return nil, "Inventory unavailable" end
        local again = fdk.quartz_slots(character)
        if not again or #again.slots ~= #snapshot.slots then return nil, "Character changed" end
        for i, slot in ipairs(snapshot.slots) do
            local current = again.slots[i]
            if slot.item_id ~= current.item_id or slot.level ~= current.level then
                return nil, "Quartz configuration changed"
            end
            if include_acquisition then
                local item = stock.items[slot.item_id]
                if item then
                    slot.inventory_count = item.count
                    slot.acquisition_mark = item.acquisition_mark
                end
            else slot.inventory_count = stock.counts[slot.item_id] end
        end
    end
    return snapshot
end

function quartz_report(character, with_rules)
    assert(with_rules == nil or type(with_rules) == "boolean", "Expected an optional slot rule selection")
    local snapshot, reason = inspect_quartz(character)
    if not snapshot then return reason end
    local ids = equipped_ids(snapshot.slots)
    local names
    if #ids > 0 and fdk.binding_kind("engine.named_item_definitions") == "typed" then
        names = fdk.item_definitions(ids, true)
    end
    local lines = {names and "Slot  Item ID  Level  Inventory  Name" or "Slot  Item ID  Level  Inventory"}
    local rules
    if with_rules then
        rules = fdk.orbment_slot_definitions(character)
        lines[1] = lines[1] .. "  Orbment rules"
    end
    for _, slot in ipairs(snapshot.slots) do
        lines[#lines+1] = string.format("%4d  %7d  %5d  %s", slot.index, slot.item_id, slot.level,
                                      tostring(slot.inventory_count or "unknown"))
        if names then
            local row = names.items[slot.item_id]
            lines[#lines] = lines[#lines] .. "  " .. (row and row.name or "")
        end
        if with_rules then
            local rule = rules and rules.slots[slot.index+1]
            local text = "unavailable"
            if rule then
                text = string.format("line %d, element %d", rule.line_id, rule.element_restriction)
                if rule.level_bypass ~= nil then text = text .. ", level bypass " .. tostring(rule.level_bypass) end
            end
            lines[#lines] = lines[#lines] .. "  " .. text
        end
    end
    return table.concat(lines, "\n")
end

-- Inspect spare stock and the loaded limit used when returning an equipped item.
function quartz_stock_room(ids)
    local definitions = fdk.item_definitions(ids)
    local stock = fdk.inventory_counts(ids)
    if not definitions or not stock then return nil end
    local lines = {}
    for i, id in ipairs(ids) do
        local row = definitions.items[id]
        if row then
            lines[i] = string.format("Item %d stock %d return limit %d table stack %d", id,
                                     stock.counts[id], row.return_limit, row.stack_size)
        else
            lines[i] = string.format("Item %d definition missing", id)
        end
    end
    return table.concat(lines, "\n")
end

-- List spare Quartz that pass the selected slot's level and duplicate gates.
function spare_quartz_for_slot(character, index, check_items)
    assert(check_items == nil or type(check_items) == "boolean", "Expected an optional item restriction check")
    local current = assert(fdk.quartz_slots(character), "Character storage unavailable")
    assert(current.present, "Character record absent")
    assert(math.type(index) == "integer" and index >= 0 and index < #current.slots, "Invalid slot index")
    local layout = assert(fdk.orbment_slot_definitions(character), "Orbment table unavailable")
    assert(#layout.slots == #current.slots, "Incomplete character slot rules")
    local catalog = assert(fdk.quartz_catalog(), "Quartz catalog unavailable").items
    local stock = assert(fdk.inventory_items(), "Inventory unavailable")
    local slot, rule = current.slots[index+1], layout.slots[index+1]
    local function passes(candidate)
        if candidate.minimum_slot_level ~= nil then
            if slot.level < candidate.minimum_slot_level then return false end
        elseif slot.level == 0 and not rule.level_bypass then
            return false
        end
        local scope = candidate.duplicate_scope
        if scope == "none" then return true end
        local known = true
        for i, other in ipairs(current.slots) do
            if i ~= index+1 and other.item_id ~= 0 and
               (scope == "character" or rule.line_id == layout.slots[i].line_id) then
                local equipped = catalog[other.item_id]
                if equipped and equipped.duplicate_group == candidate.duplicate_group then return false end
                if not equipped then known = false end
            end
        end
        if known then return true end
        return nil
    end
    local definitions = {}
    if check_items then
        local ids = {}
        local function fetch()
            if #ids == 0 then return end
            local rows = assert(fdk.quartz_item_definitions(ids), "Item definitions unavailable")
            for id, row in pairs(rows.items) do definitions[id] = row end
            ids = {}
        end
        for _, held in ipairs(stock.items) do
            if catalog[held.item_id] and held.item_id ~= slot.item_id then
                ids[#ids+1] = held.item_id
                if #ids == 64 then fetch() end
            end
        end
        fetch()
    end
    local function passes_item(id)
        if not check_items then return true end
        local row = definitions[id]
        if not row then return nil end
        if rule.element_restriction ~= 0 and rule.element_restriction ~= row.element then return false end
        if row.any_character then return true end
        for _, allowed in ipairs(row.characters) do
            if allowed == character then return true end
        end
        return false
    end
    local matching, unresolved = {}, {}
    for _, item in ipairs(stock.items) do
        local candidate = catalog[item.item_id]
        if candidate and item.item_id ~= slot.item_id then
            local ok = passes(candidate)
            local item_ok = passes_item(item.item_id)
            if ok and item_ok then matching[#matching+1] = item
            elseif ok ~= false and item_ok ~= false then unresolved[#unresolved+1] = item end
        end
    end
    return {matching=matching, unresolved=unresolved}
end

-- Search one page of held items. Pass the returned next ID to continue.
function find_held_items(text, first_id)
    first_id = first_id or 0
    assert(type(text) == "string" and math.type(first_id) == "integer" and first_id >= 0 and first_id < 5000,
           "Expected search text and an optional starting item ID")
    local stock = assert(fdk.inventory_items(), "Inventory unavailable")
    local ids, counts, next_id = {}, {}, nil
    for _, item in ipairs(stock.items) do
        if item.item_id >= first_id then
            if #ids == 64 then next_id = item.item_id; break end
            ids[#ids+1] = item.item_id
            counts[item.item_id] = item.count
        end
    end
    if #ids == 0 then return "", nil end
    local definitions = assert(fdk.item_definitions(ids, true), "Item definitions unavailable")
    local lines = {}
    local needle = text:lower()
    for _, id in ipairs(ids) do
        local item = definitions.items[id]
        local name = item and item.name or ""
        if name:lower():find(needle, 1, true) or tostring(id) == text then
            lines[#lines+1] = string.format("%d  %d  %s", id, counts[id], name)
        end
    end
    return table.concat(lines, "\n"), next_id
end

-- Print the initial equipment and the slots that changed since the last sample.
function watch_quartz_loadout(character)
    return fdk.observe_quartz_slots(character, 0.1, function(now, previous)
        if not now then print("Character storage unavailable"); return end
        if not now.present then print("Character record absent"); return end
        for i, slot in ipairs(now.slots) do
            local old = previous and previous.slots[i]
            if not old or old.item_id ~= slot.item_id or old.level ~= slot.level then
                print(string.format("Character %d slot %d item %d level %d", character, slot.index, slot.item_id, slot.level))
            end
        end
    end)
end

-- Follow the whole field inventory, including item IDs first seen after registration.
function watch_inventory()
    return fdk.observe_inventory_changes(0.5, function(sample)
        if sample.initial then
            print(string.format("%s: %d distinct held items", sample.map_id, sample.held))
            return
        end
        local lines = {}
        for i = 1, math.min(20, #sample.changes) do
            local row = sample.changes[i]
            lines[i] = string.format("Item %d: %d -> %d (%+d)", row.item_id, row.before, row.after, row.delta)
        end
        if #sample.changes > #lines then lines[#lines+1] = string.format("%d further changes", #sample.changes-20) end
        print(table.concat(lines, "\n"))
    end, function() print("Field inventory unavailable") end)
end

-- Follow selected spare item counts until fdk.cancel_timer(token) or mod stop.
function watch_quartz_stock(ids)
    return fdk.observe_inventory_counts(ids, 0.1, function(now, previous)
        if not now then print("Inventory unavailable"); return end
        local changed = {}
        for item, count in pairs(now) do
            if not previous or previous[item] ~= count then changed[#changed+1] = item end
        end
        table.sort(changed)
        for _, item in ipairs(changed) do
            print(string.format("Item %d stock %d", item, now[item]))
        end
    end)
end

local function loadout_filename(name)
    assert(type(name) == "string" and #name > 0, "Expected a loadout name")
    return name .. ".json"
end

local function decode_loadout(bytes, character)
    local desired = fdk.decode_json(bytes)
    local build = fdk.call("game.build_sha256"):lower()
    local game = assert(builds[build], "Unknown Sky build")
    local count = game == "sky1" and 6 or 7
    assert(type(desired) == "table" and math.type(desired.version) == "integer" and desired.version == 1 and
           desired.game == game and desired.build_sha256 == build and math.type(desired.char_id) == "integer" and
           desired.char_id >= 0 and desired.char_id < 65535 and (character == nil or desired.char_id == character),
           "Loadout version, game, build or character differs")
    local planned = desired.format == "fdkss.quartz-preset"
    if planned then
        assert(type(desired.base_sha256) == "string" and #desired.base_sha256 == 64 and
               desired.base_sha256:match("^[0-9a-f]+$") and desired.process == nil and desired.inventory == nil and
               desired.atomic == nil and desired.map_id == nil, "Invalid planned preset")
    else
        assert(desired.format == "fdkss.quartz-loadout" and desired.atomic == false, "Invalid loadout observation")
    end
    assert(type(desired.slots) == "table" and #desired.slots == count, "Invalid loadout slot count")
    for key in pairs(desired.slots) do
        assert(math.type(key) == "integer" and key >= 1 and key <= count, "Invalid loadout slot list")
    end
    local function word(v) return math.type(v) == "integer" and v >= 0 and v <= 0xffffffff end
    local target_ids = {}
    for i = 1, count do
        local target = desired.slots[i]
        assert(type(target) == "table" and math.type(target.index) == "integer" and target.index == i-1 and
               word(target.item_id) and ((planned and target.level == nil) or (not planned and word(target.level))),
               "Invalid loadout slot")
        target_ids[i] = target.item_id
    end
    return desired, planned, game, target_ids
end

-- Transfer exact bytes through the calling mod's create-only Data directory.
function import_quartz_loadout(name, bytes, ...)
    assert(type(bytes) == "string" and select('#', ...) == 0, "Expected a loadout name and JSON bytes")
    local filename = loadout_filename(name)
    decode_loadout(bytes)
    return fdk.save_new_data(filename, bytes)
end

function export_quartz_loadout(name, ...)
    assert(select('#', ...) == 0, "Expected one loadout name")
    local bytes = assert(fdk.read_data(loadout_filename(name)), "Loadout unavailable")
    decode_loadout(bytes)
    return bytes
end

-- Compare a named observation or planned preset with the selected character.
function compare_quartz_loadout(character, name, with_stock, with_checks)
    assert(with_stock == nil or type(with_stock) == "boolean", "Expected an optional stock preview")
    assert(with_checks == nil or type(with_checks) == "boolean", "Expected an optional installation preview")
    assert(math.type(character) == "integer" and character >= 0 and character < 65535, "Invalid character")
    local bytes = assert(fdk.read_data(loadout_filename(name)), "Loadout unavailable")
    local desired, planned, game, target_ids = decode_loadout(bytes, character)
    local count = #desired.slots
    local preview = with_stock and assert(fdk.quartz_stock_requirements(character, target_ids), "Character slots unavailable")
    local installation = with_checks and assert(fdk.quartz_install_checks(character, target_ids), "Quartz rules unavailable")
    local current = installation and installation.current or preview and preview.current or
                    assert(fdk.quartz_slots(character), "Character storage unavailable")
    assert(current.present and #current.slots == count, "Character slots unavailable")
    local changes = {}
    for i, slot in ipairs(current.slots) do
        if preview and installation then
            local seen = preview.current.slots[i]
            assert(seen.item_id == slot.item_id and seen.level == slot.level, "Equipment changed between previews")
        end
        local target = desired.slots[i]
        if target.item_id ~= slot.item_id or (not planned and target.level ~= slot.level) then
            changes[#changes+1] = {index=slot.index, current_item=slot.item_id, desired_item=target.item_id,
                                   current_level=slot.level, desired_level=target.level}
        end
    end
    return {char_id=character, game=game, name=name, changes=changes, planned=planned,
            items=preview and preview.items or nil, checks=installation and installation.checks or nil}
end

local install_reasons = {
    compatible = "passes the current slot checks", removal = "removal requested",
    character_restriction = "character cannot use this item", slot_element = "wrong element for this slot",
    slot_level = "slot level too low", character_duplicate = "conflicts with another equipped Quartz",
    line_duplicate = "conflicts with Quartz on this line", already_equipped = "already equipped",
    missing_input = "slot or item rules unavailable", missing_duplicate_input = "duplicate check unresolved"
}

-- Browse spare Quartz for one slot, including each rejected or unresolved option.
function quartz_slot_report(character, index, first_id)
    local page = assert(fdk.quartz_slot_options(character, index, first_id), "Quartz options unavailable")
    local lines = {}
    for _, option in ipairs(page.options) do
        lines[#lines+1] = string.format("%d  %s  x%d  %s", option.item_id, option.name or "?",
            option.count, install_reasons[option.reason] or option.reason)
    end
    return #lines > 0 and table.concat(lines, "\n") or "No spare Quartz on this page", page.next_item_id
end

function quartz_compare_report(character, name, with_stock, with_checks)
    local diff = compare_quartz_loadout(character, name, with_stock, with_checks)
    local lines = {string.format("%s, character %d: %d changed slots", name, character, #diff.changes)}
    for _, row in ipairs(diff.changes) do
        local level = row.desired_level and row.desired_level ~= row.current_level and
            string.format(" (level %d to %d)", row.current_level, row.desired_level) or ""
        lines[#lines+1] = string.format("Slot %d: %d to %d%s", row.index, row.current_item, row.desired_item, level)
        if diff.checks and row.current_item ~= row.desired_item then
            local reason = diff.checks[row.index+1].reason
            lines[#lines] = lines[#lines] .. " (" .. (install_reasons[reason] or reason) .. ")"
        end
    end
    if diff.items then
        for _, item in ipairs(diff.items) do
            lines[#lines+1] = string.format("Item %d: %d wanted, %d equipped, %s spare, %s missing",
                item.item_id, item.desired_slots, item.currently_slotted,
                tostring(item.observed_inventory or "unknown"), tostring(item.shortfall_against_observed_count or "unknown"))
        end
    end
    return table.concat(lines, "\n")
end

-- Display this comparison until the player hides the panel or chooses another.
function show_quartz_loadout_panel(character, name, with_checks)
    local text = quartz_compare_report(character, name, true, with_checks)
    local revision = fdk.set_overlay_text(text)
    fdk.call("game.overlay", "panel " .. fdk.mod_name)
    return revision
end

local browser

local function browser_text(view)
    local name = view.names[view.page-1]
    local title = string.format("Character %d   %d/%d   %s", view.character, view.page,
        #view.names+1, name or "Current equipment")
    local ok, report
    if name then ok, report = pcall(quartz_compare_report, view.character, name, true, true)
    else ok, report = pcall(quartz_report, view.character, true) end
    if not ok then report = "Cannot inspect this page: " .. tostring(report) end
    return title .. "\nCtrl+F5 save current   Ctrl+F6 previous   Ctrl+F7 next   Ctrl+F8 close\n\n" .. report
end

function stop_quartz_browser()
    if not browser then return false end
    local view = browser
    browser = nil
    for _, token in ipairs(view.tokens) do fdk.off(token) end
    if view.opened then fdk.mod_panel('close') end
    if view.revision then
        local _, revision = fdk.read_mod_snapshot(fdk.mod_name, 'overlay_text', 1)
        if revision == view.revision then fdk.set_overlay_text(nil) end
    end
    return true
end

function quartz_browser_page(step)
    assert(step == -1 or step == 0 or step == 1, "Expected previous, refresh or next")
    if not browser then return nil end
    if not fdk.mod_panel('selected') then stop_quartz_browser(); return nil end
    local page = (browser.page - 1 + step) % (#browser.names + 1) + 1
    local next_view = {character=browser.character, names=browser.names, page=page}
    local revision = fdk.set_overlay_text(browser_text(next_view))
    browser.page, browser.revision = page, revision
    return page
end

-- Capture current equipment, including when the browser displays a proposed preset.
function save_quartz_browser_loadout(name)
    local view = browser
    if not view then return nil, "Quartz browser closed" end
    if not fdk.mod_panel('selected') then
        stop_quartz_browser()
        return nil, "Quartz panel no longer selected"
    end
    local ok, saved, names = pcall(function()
        local current = list_quartz_loadouts()
        if name == nil then
            local used = {}
            for _, existing in ipairs(current) do used[existing:lower()] = true end
            local prefix = string.format("Character %d - ", view.character)
            local number = 1
            while used[(prefix .. number):lower()] do number = number + 1 end
            name = prefix .. number
        end
        if not save_quartz_loadout(view.character, name) then return false end
        return true, current
    end)
    if not ok or not saved then
        local reason = ok and "A loadout with that name already exists" or tostring(saved)
        local shown, revision = pcall(function()
            return fdk.set_overlay_text(browser_text(view) .. "\nSave failed: " .. reason)
        end)
        if shown then view.revision = revision end
        return nil, reason
    end
    -- The file already exists even if the renderer becomes unavailable.
    names[#names+1] = name
    table.sort(names)
    for i, existing in ipairs(names) do
        if existing == name then view.page = i+1; break end
    end
    view.names = names
    local drawn, revision = pcall(function() return fdk.set_overlay_text(browser_text(view)) end)
    if not drawn then return name, tostring(revision) end
    view.revision = revision
    return name
end

function start_quartz_browser(character)
    assert(fdk.binding_kind("game.mod_panel") == "typed", "Quartz browser unavailable")
    local current = assert(fdk.quartz_slots(character), "Character storage unavailable")
    assert(current.present, "Character record absent")
    local view = {character=character, names=list_quartz_loadouts(), page=1, tokens={}}
    local text = browser_text(view)
    stop_quartz_browser()
    browser = view
    local ok, reason = pcall(function()
        assert(fdk.mod_panel('open'), "Quartz panel unavailable")
        view.opened = true
        view.revision = fdk.set_overlay_text(text)
        local function bind(code, callback)
            view.tokens[#view.tokens+1] = fdk.bind_key(code, callback, 2)
        end
        bind(0x74, function() save_quartz_browser_loadout() end)
        bind(0x75, function() quartz_browser_page(-1) end)
        bind(0x76, function() quartz_browser_page(1) end)
        bind(0x77, stop_quartz_browser)
        view.tokens[#view.tokens+1] = fdk.on('update', function()
            if not fdk.mod_panel('selected') then stop_quartz_browser() end
        end)
    end)
    if not ok then stop_quartz_browser(); error(reason) end
    return #view.names + 1
end
fdk.on('stop', stop_quartz_browser)

-- Save a new JSON observation for the loadout CLI. No game save is opened.
function save_quartz_loadout(character, name, extra_items, include_acquisition)
    assert(include_acquisition == nil or type(include_acquisition) == "boolean", "Expected optional acquisition marks")
    local filename = loadout_filename(name)
    local build = fdk.call("game.build_sha256"):lower()
    local game = assert(builds[build], "Unknown Sky build")
    local scene, player = fdk.engine.scene, fdk.engine.player
    local map, scene_key, player_key = scene.map_id, scene.address, player.address
    assert(scene_key and player_key and type(map) == "string" and map:match("^[%w_-]+$"),
           "Expected a current player and field map")
    assert(assert(fdk.battle_snapshot()).count == 0, "Expected an empty battle roster")
    local read_stock = include_acquisition and fdk.inventory_records or fdk.inventory_counts
    local extra = extra_items ~= nil and assert(read_stock(extra_items), "Inventory unavailable")
    local snapshot = assert(inspect_quartz(character, include_acquisition))
    local again = assert(inspect_quartz(character, include_acquisition))
    assert(#snapshot.slots == (game == "sky1" and 6 or 7) and #again.slots == #snapshot.slots,
           "Character slot count changed")
    local slots, inventory, seen = fdk.json_array(), fdk.json_array(), {}
    local function add_stock(item, count, mark)
        local prior = seen[item]
        if prior then
            assert(prior.count == count and prior.acquisition_mark == mark, "Requested inventory changed")
            return
        end
        local record = {item_id=item, count=count, acquisition_mark=mark}
        inventory[#inventory+1], seen[item] = record, record
    end
    for i, slot in ipairs(snapshot.slots) do
        local other = again.slots[i]
        assert(slot.item_id == other.item_id and slot.level == other.level and
               slot.inventory_count == other.inventory_count and
               slot.acquisition_mark == other.acquisition_mark, "Loadout or inventory changed")
        slots[i] = {index=slot.index, item_id=slot.item_id, level=slot.level}
        if slot.item_id ~= 0 and slot.inventory_count ~= nil then
            add_stock(slot.item_id, slot.inventory_count, slot.acquisition_mark)
        end
    end
    if extra then
        local checked = assert(read_stock(extra_items), "Inventory unavailable")
        for i = 1, rawlen(extra_items) do
            local item = rawget(extra_items, i)
            local before, after
            if include_acquisition then
                before, after = assert(extra.items[item], "Inventory item unavailable"),
                                assert(checked.items[item], "Inventory item unavailable")
            else
                before, after = {count=extra.counts[item]}, {count=checked.counts[item]}
            end
            assert(before.count == after.count and before.acquisition_mark == after.acquisition_mark,
                   "Requested inventory changed")
            add_stock(item, before.count, before.acquisition_mark)
        end
    end
    assert(assert(fdk.battle_snapshot()).count == 0 and scene.map_id == map and
           scene.address == scene_key and player.address == player_key, "Player or field changed")
    local data = {format="fdkss.quartz-loadout", version=1, game=game, build_sha256=build,
                  char_id=character, map_id=map, atomic=false, slots=slots, inventory=inventory}
    return fdk.save_new_data(filename, fdk.encode_json(data) .. "\n")
end
