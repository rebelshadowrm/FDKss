local function save_inventory(filename, kind, rows)
    local build = fdk.call('game.build_sha256'):lower()
    assert(#build == 64 and build:match('^[0-9a-f]+$'), 'Expected a pinned game build')
    local bytes = fdk.encode_json({
        format = 'fdkss.sky-inventory',
        version = 1,
        build_sha256 = build,
        kind = kind,
        atomic = false,
        items = rows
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
