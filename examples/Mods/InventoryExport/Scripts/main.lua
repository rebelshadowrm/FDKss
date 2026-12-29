local function save_inventory(filename, kind, rows, map_id, selected)
    local build = fdk.call('game.build_sha256'):lower()
    assert(#build == 64 and build:match('^[0-9a-f]+$'), 'Expected a pinned game build')
    local bytes = fdk.encode_json({
        format = kind == 'changes' and 'fdkss.sky-inventory-changes' or 'fdkss.sky-inventory',
        version = 1,
        build_sha256 = build,
        kind = kind,
        atomic = false,
        items = rows,
        map_id = map_id,
        selected = selected
    })
    return fdk.save_new_data(filename, bytes)
end

function export_inventory_stock(filename)
    local stock = assert(fdk.inventory_items(), 'Inventory unavailable')
    local rows = fdk.json_array()
    for index, item in ipairs(stock.items) do
        rows[index] = {item.item_id, item.count}
    end
    return save_inventory(filename, 'stock', rows)
end

function export_inventory_records(filename, ids)
    local records = assert(fdk.inventory_records(ids), 'Inventory unavailable')
    local rows = fdk.json_array()
    for index, id in ipairs(ids) do
        local item = records.items[id]
        rows[index] = {id, item.count, item.acquisition_mark}
    end
    return save_inventory(filename, 'records', rows)
end

-- Bind once in the field. Every export compares with the same starting rows.
function bind_inventory_export(ids, ...)
    local read, first = fdk.bind_player_inventory(ids, ...)
    if not read then return nil, first end
    local selected = fdk.json_array()
    for id in pairs(first.items) do selected[#selected + 1] = id end
    table.sort(selected)
    local function export_changes(filename, ...)
        assert(select('#', ...) == 0 and type(filename) == 'string', 'Expected one filename')
        local current, reason = read()
        if not current then return nil, reason end
        local rows = fdk.json_array()
        for _, id in ipairs(selected) do
            local item = current.items[id]
            if item.count_delta ~= 0 or item.initial_acquisition_mark ~= item.acquisition_mark then
                rows[#rows + 1] = {id, item.initial_count, item.count,
                                  item.initial_acquisition_mark, item.acquisition_mark}
            end
        end
        return save_inventory(filename, 'changes', rows, current.map_id, selected)
    end
    return export_changes, first
end
