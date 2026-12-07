"""Copy and compare Sky Quartz item and level words from fields and copied saves."""
import argparse
from collections import Counter, deque
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import struct
import zlib
from tempfile import NamedTemporaryFile

FORMAT = "fdkss.quartz-loadout"
PRESET = "fdkss.quartz-preset"
Pin = tuple[int, int, str]


@dataclass(frozen=True)
class Layout:
    build: str
    root: int
    table: int
    locator: int
    destructor: int
    records: int
    stride: int
    slots: int
    items: int
    wide_items: int
    slot_bodies: tuple[Pin, ...]
    manager_bodies: tuple[Pin, ...]
    count_body: Pin


LAYOUTS = {
    "sky1": Layout(
        "4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf",
        0x8fefc0, 0x7fa008, 0x83b1a8, 0x357200, 0x1022f8, 0x298, 6, 0x116724, 0x1f38e0,
        ((0x3a29e0,369,"ebdcb07db3cf804dc489aed3181a4322cce640c1133e92e65fa30a4d76a09829"),
         (0x3a2e50,254,"a8106d45bf4859413232fb386f643adcce7b03c9dff8f804f1f664cfae9eead6"),
         (0x35d530,238,"c4dabf223955047e49d7d95dfb42981e3411e8211b1b13116ee31d485133994f")),
        ((0x357070,389,"ff25a2dccf2b037cfb51a0e930673bfbb8bdcfa78c0d63e2ed0b102f00a946d9"),
         (0x2dd40,292,"6af132c9ef53931fdf7b8fe2e3a9e5ba895c947ebf1027fc789af5d0d2bed187")),
        (0x3b2d00,204,"06d3799a2171df39f21f7103705b532f01a560523b28441efee0307eff523789")),
    "sky2": Layout(
        "d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf",
        0xc60e50, 0xb107e0, 0xb5dec0, 0x4377a0, 0x1142f8, 0x2a0, 7, 0x128a4c, 0x20b628,
        ((0x487a70,369,"0b41355f5731044c04e05728f1a0a854646ecb7c0e59c0026b945377c4b5b5f3"),
         (0x487f20,254,"6cd57877421581a2264260d09f16124e42e7e8f1f2ce8f49297ff2162ffd8ea1"),
         (0x43d3a0,238,"ef12fc196a2fabf07da3601fb281cf483540a363f50723d7372559078a0dfe15")),
        ((0x4375e0,445,"1f0f4a4aa7f9569b595507affd7d7ae14e3517f6b08bff9f23ec1ef915b88516"),
         (0x2f8a0,292,"55419ec088e17ae4225c0423794f27a82f9a48224371eb51f14ad3a2bcf74ad8")),
        (0x49af70,204,"0110d7b21a4b2e90e06459ae3cc055b8e1a7e31bb4e51fbd9da0d8eb0594d836")),
}


def manager(process, layout):
    root = process.pointer(process.base + layout.root)
    if not 0x10000 <= root <= 0x7fffffffffff - layout.wide_items - 32 or root % 8:
        raise ValueError("Character storage unavailable")
    if (process.pointer(root) != process.base + layout.table or
            process.read(process.base + layout.table - 8, 16) != struct.pack("<QQ", process.base + layout.locator,
                                                                      process.base + layout.destructor)):
        raise ValueError("Saved character manager identity differs")
    return root


def character_record(read, first, layout, character):
    if type(character) is not int or not 0 <= character < 65535:
        raise ValueError("Expected a character ID from 0 through 65534")
    # The original resolver scans these embedded records before its fallback.
    # Only accept an existing unique record. Never enter the fallback path.
    selected = None
    for i in range(100):
        record = first + layout.stride*i
        if int.from_bytes(read(record, 4), "little") == character:
            if selected is not None:
                raise ValueError("Character has duplicate materialized records")
            selected = record
    if selected is None:
        raise ValueError("Character has no materialized record")
    return selected


def read_slots(process, layout, character):
    root = manager(process, layout)
    selected = character_record(process.read, root+layout.records, layout, character)
    raw = process.read(selected + 0x22c, layout.slots*8)
    if (manager(process, layout) != root or
            process.read(selected, 4) != struct.pack("<I", character)):
        raise ValueError("Character storage changed")
    return root, selected, struct.unpack(f"<{2*layout.slots}I", raw)


def read_counts(read, layout, root, item_ids):
    counts = {}
    for item in item_ids:
        if 310 <= item <= 317:
            address, size = root + layout.wide_items + 4*(item-310), 4
        else:
            address, size = root + layout.items + 4*item, 2
        raw = read(address, size)
        if len(raw) != size:
            raise ValueError("Incomplete inventory count")
        value = int.from_bytes(raw, "little")
        if value > 0x1fffffff:
            raise ValueError("Inventory count outside script integer range")
        counts[item] = value
    return counts


def capture(process, profile, character, field_reader, item_ids=(), *, include_equipped=False):
    game = profile.get("id")
    layout = LAYOUTS.get(game)
    if layout is None or profile.get("sha256") != layout.build:
        raise ValueError("Unsupported Quartz profile")
    if (len(item_ids) > 64 or any(type(i) is not int or not 0 <= i < 5000 for i in item_ids)
            or len(set(item_ids)) != len(item_ids)):
        raise ValueError("Expected at most 64 distinct inventory IDs in range")
    for offset, size, digest in layout.slot_bodies + layout.manager_bodies + ((layout.count_body,) if item_ids or include_equipped else ()):
        if hashlib.sha256(process.read(process.base + offset, size)).hexdigest() != digest:
            raise ValueError("Original Quartz reader body differs")
    before = field_reader(process, profile)
    if not before or before["battle_count"] != 0:
        raise ValueError("Expected a current field with empty battle roster")
    first = read_slots(process, layout, character)
    if include_equipped:
        item_ids = sorted(set(item_ids).union(item for item in first[2][:layout.slots] if 0 < item < 5000))
    counts = read_counts(process.read, layout, first[0], item_ids)
    second = read_slots(process, layout, character)
    again = read_counts(process.read, layout, second[0], item_ids)
    after = field_reader(process, profile)
    if (first != second or counts != again or manager(process, layout) != first[0] or not after or
            any(before[k] != after[k] for k in ("battle_count","map_id","scene_address","player_address"))):
        raise ValueError("Field or loadout changed during snapshot")
    words = first[2]
    result = dict(format=FORMAT, version=1, game=game, build_sha256=layout.build, char_id=character,
                map_id=before["map_id"], atomic=False,
                slots=[dict(index=i, item_id=words[i], level=words[i+layout.slots]) for i in range(layout.slots)])
    if item_ids:
        result["inventory"] = [dict(item_id=i, count=counts[i]) for i in item_ids]
    return result


def validate(snapshot, *, allow_preset=False):
    game = snapshot.get("game") if isinstance(snapshot, dict) else None
    layout = LAYOUTS.get(game) if isinstance(game, str) else None
    planned = allow_preset and isinstance(snapshot, dict) and snapshot.get("format") == PRESET
    if (not isinstance(snapshot, dict) or (not planned and snapshot.get("format") != FORMAT) or
            type(snapshot.get("version")) is not int or snapshot["version"] != 1 or
            layout is None or snapshot.get("build_sha256") != layout.build or
            type(snapshot.get("char_id")) is not int or not 0 <= snapshot["char_id"] < 65535 or
            (not planned and snapshot.get("atomic") is not False) or not isinstance(snapshot.get("slots"), list) or
            len(snapshot["slots"]) != layout.slots):
        raise ValueError("Invalid pinned Sky loadout snapshot")
    if planned:
        source = snapshot.get("base_sha256")
        if (not isinstance(source, str) or len(source) != 64 or any(c not in "0123456789abcdef" for c in source)
                or any(k in snapshot for k in ("process", "inventory", "atomic", "map_id"))):
            raise ValueError("Invalid planned Quartz preset")
    for i, slot in enumerate(snapshot["slots"]):
        words = ("item_id",) if planned else ("item_id", "level")
        if (not isinstance(slot, dict) or type(slot.get("index")) is not int or slot["index"] != i or
                (planned and "level" in slot) or
                any(type(slot.get(k)) is not int or not 0 <= slot[k] <= 0xffffffff for k in words)):
            raise ValueError("Invalid stored Quartz slot")


def compare(previous, current):
    validate(previous, allow_preset=True)
    validate(current, allow_preset=True)
    if previous["game"] != current["game"]:
        raise ValueError("Select snapshots for the same game/build")
    if previous["char_id"] != current["char_id"]:
        raise ValueError("Select snapshots for the same character")
    changes = []
    for a,b in zip(previous["slots"],current["slots"]):
        compare_levels = "level" in a and "level" in b
        if a["item_id"] != b["item_id"] or (compare_levels and a["level"] != b["level"]):
            changes.append(dict(index=a["index"], before_item=a["item_id"], after_item=b["item_id"],
                                before_level=a.get("level"), after_level=b.get("level")))
    return dict(format="fdkss.quartz-comparison",version=1,game=current["game"],build_sha256=current["build_sha256"],
                char_id=current["char_id"],changes=changes)


def read_loadout_file(path):
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError("Loadout file exceeds 64 KiB")
    return data


def load(path):
    return json.loads(read_loadout_file(path))


def sky1_saved_loadout(packed, character, *, quartz_ids=()):
    return saved_loadout(packed, "sky1", character, quartz_ids=quartz_ids)


def saved_payload(packed, game):
    import zstandard
    frame_data = packed
    if game == "sky1":
        size, header, map_offset = 0x1f4008, (5, 2), 0x4140c
    elif game == "sky2":
        size, header, map_offset = 0x20bd50, (2, 2), 0x5140c
        if len(packed) < 40:
            raise ValueError("Truncated Sky2 save container")
        start, length, image, image_length, metadata = struct.unpack_from("<5Q", packed)
        if (start != 40 or length == 0 or start+length != image or image+image_length != metadata
                or metadata >= len(packed)):
            raise ValueError("Invalid Sky2 save container bounds")
        frame_data = packed[start:image]
    else:
        raise ValueError("Unknown saved character layout")
    try:
        frame = zstandard.get_frame_parameters(frame_data)
        if frame.content_size != size or frame.window_size > size or frame.dict_id:
            raise ValueError("Unsupported saved loadout frame")
        data = zstandard.ZstdDecompressor().decompress(frame_data, max_output_size=size, allow_extra_data=False)
    except zstandard.ZstdError as error:
        raise ValueError("Invalid saved loadout frame") from error
    if len(data) != size or struct.unpack_from("<II", data) != header:
        raise ValueError(f"Expected the {game} save header {header}")
    # The game's CRC starts with the payload length and returns the uncomplemented accumulator.
    payload = memoryview(data)[12:]
    checksum = zlib.crc32(payload, len(payload) ^ 0xffffffff) ^ 0xffffffff
    if checksum != struct.unpack_from("<I", data, 8)[0]:
        raise ValueError("Saved loadout checksum differs")
    raw_map, terminator, _ = data[map_offset:map_offset+32].partition(b"\0")
    if not terminator or not raw_map or any(c < 32 or c > 126 for c in raw_map):
        raise ValueError("Saved field map is missing or invalid")
    source = dict(kind="copied_save",header_words=list(header),sha256=hashlib.sha256(packed).hexdigest())
    return data, raw_map.decode("ascii"), source


def saved_characters(packed, game):
    data, map_id, source = saved_payload(packed, game)
    layout = LAYOUTS[game]
    counts = _saved_character_counts(data, layout)
    return dict(format="fdkss.stored-characters",version=1,game=game,build_sha256=layout.build,
                map_id=map_id,source=source,excluded_records=100-sum(counts.values()),
                characters=[dict(char_id=key,records=n) for key,n in counts.items()])


def _saved_character_counts(data, layout):
    counts = Counter()
    for index in range(100):
        character, = struct.unpack_from("<I",data,layout.records-8+index*layout.stride)
        if character < 65535:
            counts[character] += 1
    return counts


def saved_loadout(packed, game, character, *, quartz_ids=()):
    return _loadout_from_payload(*saved_payload(packed, game), game, character, quartz_ids=quartz_ids)


def _loadout_from_payload(data, map_id, source, game, character, *, quartz_ids=()):
    layout = LAYOUTS[game]
    # The normal load branch copies the payload to the manager at offset eight.
    def read(offset, n):
        return data[offset:offset+n]
    record = character_record(read, layout.records-8, layout, character)
    words = struct.unpack_from(f"<{2*layout.slots}I", data, record+0x22c)
    snapshot = dict(format=FORMAT, version=1, game=game, build_sha256=layout.build, char_id=character,
                map_id=map_id, atomic=False, source=source,
                slots=[dict(index=i, item_id=words[i], level=words[layout.slots+i]) for i in range(layout.slots)])
    if quartz_ids:
        stock_limit = 84 if game == "sky1" else 128
        if (len(quartz_ids) > stock_limit or any(type(i) is not int or not 0 < i < 5000 for i in quartz_ids)
                or len(set(quartz_ids)) != len(quartz_ids)):
            raise ValueError("Invalid saved Quartz inventory selection")
        counts = read_counts(read, layout, -8, sorted(quartz_ids))
        snapshot["inventory"] = [dict(item_id=i, count=count) for i, count in counts.items()]
    return snapshot


def has_acquisition_mark(item):
    return type(item) is int and 0 < item < 5000 and not 310 <= item <= 318


def _saved_inventory_records(data, layout, item_ids):
    counts = read_counts(lambda offset, size: data[offset:offset+size], layout, -8, item_ids)
    records = {}
    for item, count in counts.items():
        record = dict(count=count)
        if has_acquisition_mark(item):
            record['acquisition_mark'] = bool(data[layout.items-8 + 4*item + 2] & 1)
        records[item] = record
    return records


def compare_saved_loadouts(before, after, game, *, stock_ids=()):
    stock_ids = tuple(stock_ids)
    if (len(stock_ids) > 64 or any(type(item) is not int or not 0 <= item < 5000 for item in stock_ids)
            or len(set(stock_ids)) != len(stock_ids)):
        raise ValueError('Expected at most 64 distinct saved inventory IDs in range')
    previous_data, previous_map, previous_source = saved_payload(before, game)
    current_data, current_map, current_source = saved_payload(after, game)
    layout = LAYOUTS[game]
    before_counts = _saved_character_counts(previous_data, layout)
    after_counts = _saved_character_counts(current_data, layout)
    characters = []
    for character in dict.fromkeys((*before_counts, *after_counts)):
        previous_count, current_count = before_counts[character], after_counts[character]
        row = dict(char_id=character, before_records=previous_count, after_records=current_count)
        if previous_count > 1 or current_count > 1:
            row['state'] = 'ambiguous'
        elif previous_count == 0:
            row['state'] = 'added'
        elif current_count == 0:
            row['state'] = 'removed'
        else:
            previous = _loadout_from_payload(previous_data, previous_map, previous_source, game, character)
            current = _loadout_from_payload(current_data, current_map, current_source, game, character)
            changes = compare(previous, current)['changes']
            row.update(state='changed' if changes else 'unchanged', changes=changes)
        characters.append(row)
    result = dict(format='fdkss.saved-quartz-comparison', version=1, game=game, build_sha256=layout.build,
                  before=dict(map_id=previous_map, source=previous_source, excluded_records=100-sum(before_counts.values())),
                  after=dict(map_id=current_map, source=current_source, excluded_records=100-sum(after_counts.values())),
                  characters=characters)
    if stock_ids:
        previous = _saved_inventory_records(previous_data, layout, stock_ids)
        current = _saved_inventory_records(current_data, layout, stock_ids)
        result['inventory'] = [dict(item_id=item, before=previous[item], after=current[item],
                                    changed=previous[item] != current[item]) for item in stock_ids]
    return result


def read_copied_save(path):
    with path.open('rb') as stream:
        packed = stream.read(3 * 1024 * 1024 + 1)
    if len(packed) > 3 * 1024 * 1024:
        raise ValueError('Sky save exceeds the compressed size bound')
    return packed


def plan_preset(base, assignments, names):
    validate(base, allow_preset=True)
    if not assignments:
        raise ValueError("Select at least one slot to edit")
    ids = [slot["item_id"] for slot in base["slots"]]
    changed = set()
    for assignment in assignments:
        index_text, separator, value = assignment.partition("=")
        value = value.strip()
        if separator != "=" or not index_text.isascii() or not index_text.isdecimal() or not value:
            raise ValueError("Use a zero-based slot and Quartz name, item ID or 'empty', e.g. 0=Defense 1")
        index = int(index_text)
        if index >= len(ids) or index in changed:
            raise ValueError("Slot index outside this game or assigned more than once")
        changed.add(index)
        if value.casefold() == "empty" or value == "0":
            item = 0
        elif value.isascii() and value.isdecimal():
            item = int(value)
            if item not in names:
                raise ValueError("Item ID absent from this game's Quartz catalog: " + value)
        else:
            matches = [i for i, name in names.items() if name.casefold() == value.casefold()]
            if len(matches) != 1:
                raise ValueError("Expected one matching Quartz name; check spelling or select by item ID: " + value)
            item = matches[0]
        ids[index] = item
    canonical = json.dumps(base, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return dict(format=PRESET, version=1, game=base["game"], build_sha256=base["build_sha256"],
                char_id=base["char_id"], base_sha256=hashlib.sha256(canonical).hexdigest(),
                slots=[dict(index=i, item_id=item, item_name=names.get(item)) for i,item in enumerate(ids)])


def save_new(path, value):
    data = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf8")
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(data)
            file.close()
            if os.name == "nt":
                os.rename(temp, path)
            else:
                os.link(temp, path)
        finally:
            file.close()
            temp.unlink(missing_ok=True)


def minimum_slot_level(table_word):
    # Sky2's compatibility branch widens the uint16, then decrements as uint32.
    return (table_word - 1) & 0xffffffff


def return_limit(item, stack_limits):
    if item not in stack_limits:
        return None
    return 99999 if 310 <= item <= 317 else stack_limits[item]


def ordinary_quartz_stack(item, elements, count):
    return (elements is not None and item in elements and 0 < item < 5000 and not 310 <= item <= 318
            and count is not None and 0 <= count <= 65535)


def combined_quartz_returns(checks, elements):
    """Space needed if every changed occupied slot is emptied before equipping."""
    by_item = {}
    for check in checks:
        item = check["item_id"]
        by_item.setdefault(item, []).append(check)
    stacks = []
    for item, rows in sorted(by_item.items()):
        slots = [row["index"] for row in rows]
        stock, capacity = rows[0]["observed_inventory"], rows[0]["capacity"]
        # A normal Quartz adds to its own stack. Other stored words may have
        # special inventory effects, including crediting several counters.
        known = ordinary_quartz_stack(item, elements, stock) and capacity is not None and 0 <= capacity <= 65535
        room = max(0, capacity-stock) if known else None
        stacks.append(dict(item_id=item, slots=slots, observed_inventory=stock, capacity=capacity,
                           copies_to_return=len(slots), room=room, fits=None if room is None else len(slots)<=room,
                           overflow_slots=None if room is None else slots[room:]))
    fits = [r["fits"] for r in stacks]
    return dict(fits=False if False in fits else None if None in fits else True, stacks=stacks)


def project_replacement(change, stock, capacities, elements):
    """Update the projected ordinary stacks only when both checks pass."""
    old, new = change["before_item"], change["after_item"]
    step = dict(index=change["index"], outgoing=old, incoming=new)
    if new:
        if not ordinary_quartz_stack(new, elements, stock.get(new)):
            return None, dict(step, reason="unknown_stack", item_id=new)
        if stock[new] == 0:
            return False, dict(step, reason="incoming_unavailable", item_id=new, inventory=0)
    if old:
        if not ordinary_quartz_stack(old, elements, stock.get(old)):
            return None, dict(step, reason="unknown_stack", item_id=old)
        capacity = capacities.get(old)
        if capacity is None or not 0 <= capacity <= 65535:
            return None, dict(step, reason="unknown_capacity", item_id=old)
        if stock[old] >= capacity:
            return False, dict(step, reason="outgoing_stack_full", item_id=old, inventory=stock[old], capacity=capacity)
        stock[old] += 1
        step["outgoing_inventory_after"] = stock[old]
    if new:
        stock[new] -= 1
        step["incoming_inventory_after"] = stock[new]
    return True, dict(step, reason="inventory_fits")


def slot_order_inventory(changes, counts, capacities, elements):
    """Project ordinary stack counts for direct replacements in ascending slot order."""
    stock = counts.copy()
    steps = []
    for change in changes:
        if change["before_item"] == change["after_item"]:
            continue
        fits, step = project_replacement(change, stock, capacities, elements)
        steps.append(step)
        if fits is not True:
            return dict(fits=fits, steps=steps)
    return dict(fits=True, steps=steps)


def direct_inventory_order(changes, counts, capacities, elements, *, check_install=None):
    """Find a direct order for at most seven slots. Inventory is fixed by the subset already replaced."""
    by_slot = {row["index"]:row for row in changes if row["before_item"] != row["after_item"]}
    exhausted = {}

    def search(remaining, stock):
        if not remaining:
            return True, []
        if remaining in exhausted:
            return exhausted[remaining], None
        possible = False
        for slot in remaining:
            next_stock = stock.copy()
            fits, _ = project_replacement(by_slot[slot], next_stock, capacities, elements)
            if fits is not False and check_install is not None:
                duplicate_ok = check_install(slot, remaining)
                if duplicate_ok is False or (fits is True and duplicate_ok is None):
                    fits = duplicate_ok
            if fits is True:
                fits, tail = search(tuple(other for other in remaining if other != slot), next_stock)
                if fits is True:
                    return True, [slot, *tail]
            if fits is None:
                possible = None
        exhausted[remaining] = possible
        return possible, None

    fits, slots = search(tuple(sorted(by_slot)), counts)
    return dict(fits=fits, slots=slots)


def duplicate_check(index, items, lines, rules):
    item = items[index]
    group, scope = rules.get(item, (None, None))
    conflicts, unknown = [], []
    if scope in ("character", "line"):
        for other, equipped in enumerate(items):
            if other == index or equipped == 0:
                continue
            if scope == "line" and None not in (lines[index], lines[other]) and lines[index] != lines[other]:
                continue
            rule = rules.get(equipped)
            if rule is None:
                unknown.append(other)
            elif rule[0] == group:
                if scope == "line" and None in (lines[index], lines[other]):
                    unknown.append(other)
                else:
                    conflicts.append(other)
    passes = False if conflicts else None if scope is None or unknown else True
    return dict(index=index, item_id=item, group=group, scope=scope, line_id=lines[index],
                conflicting_slots=conflicts, unverified_slots=unknown, passes_duplicate_check=passes)


def slot_lines(slots, definitions):
    return [definitions[i]["line_id"] if i < len(definitions) else None for i in range(len(slots))]


def preset_duplicate_checks(slots, definitions, rules):
    """Check each desired item with all other desired slots in place."""
    items = [slot["item_id"] for slot in slots]
    lines = slot_lines(slots, definitions)
    return [duplicate_check(i, items, lines, rules) for i in range(len(items))]


def direct_inventory_duplicate_order(changes, counts, capacities, elements, desired_slots, definitions, rules):
    desired = [slot["item_id"] for slot in desired_slots]
    previous = {row["index"]:row["before_item"] for row in changes}
    lines = slot_lines(desired_slots, definitions)

    def can_install(index, remaining):
        if desired[index] == 0:
            return True
        items = desired.copy()
        for other in remaining:
            if other != index:
                items[other] = previous[other]
        return duplicate_check(index, items, lines, rules)["passes_duplicate_check"]

    return direct_inventory_order(changes, counts, capacities, elements, check_install=can_install)


def quartz_rearrangement(current, desired, counts, capacities, elements, definitions, rules):
    """Shortest sequence using the initial item, an empty slot, or the desired item in each changed slot."""
    initial = tuple(slot["item_id"] for slot in current)
    target = tuple(slot["item_id"] for slot in desired)
    lines = slot_lines(desired, definitions)

    def can_install(index, incoming, equipped):
        after = equipped[:index] + (incoming,) + equipped[index+1:]
        return duplicate_check(index, after, lines, rules)["passes_duplicate_check"]

    return search_quartz_rearrangement(initial, target, counts, capacities, elements, can_install)


def search_quartz_rearrangement(initial, target, counts, capacities, elements, can_install, *, max_states=None,
                               buffers=(), buffer_items=()):
    def project(change, stock):
        return project_replacement(change, stock, capacities, elements)

    return search_equipment_rearrangement(initial, target, counts, can_install, project, max_states=max_states,
                                          buffers=buffers, buffer_items=buffer_items)


def search_equipment_rearrangement(initial, target, counts, can_install, project, *, max_states=None, buffers=(),
                                   buffer_items=()):
    """Search shorter routes first for a single loadout or routes with buffer slots."""
    pending = deque([(initial, counts)])
    parents = {initial: None}
    uncertain = False
    limited = False
    shortest_first = max_states is None or bool(buffers)
    indices = range(len(initial)) if shortest_first else range(len(initial) - 1, -1, -1)
    while pending:
        state, stock = pending.popleft() if shortest_first else pending.pop()
        if state == target:
            steps = []
            while parents[state] is not None:
                state, step = parents[state]
                steps.append(step)
            return dict(fits=True, steps=steps[::-1])
        for index in indices:
            old, wanted = state[index], target[index]
            if index in buffers:
                options = (0,) if old else buffer_items
            elif old == wanted:
                continue
            else:
                options = (wanted, 0) if old and wanted else (wanted,)
            for incoming in options if shortest_first else reversed(options):
                after = state[:index] + (incoming,) + state[index+1:]
                if after in parents:
                    continue
                installable = can_install(index, incoming, state) if incoming else True
                if installable is False:
                    continue
                next_stock = stock.copy()
                change = dict(index=index,before_item=old,after_item=incoming)
                fits, step = project(change, next_stock)
                if fits is False:
                    continue
                if fits is None or installable is None:
                    uncertain = True
                    continue
                if max_states is not None and len(parents) >= max_states and after != target:
                    limited = True
                    continue
                # The slot contents determine the net change to each supported stack.
                step["temporary"] = incoming != wanted
                parents[after] = (state, step)
                pending.append((after,next_stock))
    result = dict(fits=None if uncertain or limited else False, steps=None)
    if limited:
        result["search_limit_reached"] = True
    return result


def install_check(game, character, index, incoming, equipped, level, labels, levels, elements, rules, restrictions):
    """Project one compatibility check against the occupied slots before an install."""
    if game not in LAYOUTS:
        raise ValueError("Unknown Quartz compatibility profile")
    def result(code, reason):
        return dict(index=index, item_id=incoming, code=code, reason=reason)
    if not incoming:
        return result(None,"removal")
    allowed = restrictions.get(incoming)
    sky2 = game == "sky2"
    if (not allowed or not 0 <= index < len(labels) or incoming not in elements or incoming not in rules or
            (sky2 and incoming not in levels)):
        return result(None,"missing_input")
    if allowed[0]!=65535 and character not in allowed:
        return result(8 if sky2 else 3,"character_restriction")
    if labels[index]["slot_restriction"] not in (0,elements[incoming]):
        return result(5 if sky2 else 3,"slot_element")
    level_ok = level >= minimum_slot_level(levels[incoming]) if sky2 else level != 0 or labels[index]["level_bypass_byte"] != 0
    if not level_ok:
        return result(3,"slot_level")
    projected = list(equipped)
    projected[index] = incoming
    check = duplicate_check(index, projected, slot_lines(projected,labels), rules)
    if check["passes_duplicate_check"] is None:
        return result(None,"missing_duplicate_input")
    if check["conflicting_slots"]:
        return result(1,"character_duplicate") if check["scope"]=="character" else result(2,"line_duplicate")
    if equipped[index]==incoming:
        return result(4 if sky2 else 3,"already_equipped")
    return result(0,"compatible")


def sky2_install_check(character, index, incoming, equipped, level, labels, levels, elements, rules, restrictions):
    return install_check("sky2", character, index, incoming, equipped, level, labels, levels, elements, rules, restrictions)


def plan_quartz_party(game, current, desired, counts, *, level_words, definitions, stack_limits, elements,
                      duplicate_rules, character_restrictions, max_states=8192, buffer_slots=()):
    """Plan ordinary Quartz transfers across captured characters sharing one inventory."""
    initial, target, coordinates = [], [], []
    for character, slots in current.items():
        coordinates.extend((character, index, len(initial)) for index in range(len(slots)))
        initial.extend(slot["item_id"] for slot in slots)
        target.extend(slot["item_id"] for slot in desired[character])
    initial, target = tuple(initial), tuple(target)
    allowed = set(buffer_slots)
    buffers = {index for index, (character, slot, _) in enumerate(coordinates) if (character, slot) in allowed}
    if len(buffers) != len(allowed) or any(initial[index] or target[index] for index in buffers):
        raise ValueError("Quartz party buffer slots must be empty in the initial and desired loadouts")
    changes = [(index, old, new) for index, (old, new) in enumerate(zip(initial, target, strict=True)) if old != new]
    returned = {old for _, old, _ in changes if old}
    affected = sorted(({new for _, _, new in changes} | returned) - {0})
    before_equipped, after_equipped = Counter(initial), Counter(target)

    def check(index, item, state):
        character, slot, start = coordinates[index]
        slots = current[character]
        return install_check(game, character, slot, item, state[start:start+len(slots)], slots[slot]["level"],
                             definitions.get(character, []), level_words, elements, duplicate_rules, character_restrictions)

    blocked = []
    for index, _, incoming in changes:
        if incoming:
            result = check(index, incoming, initial)
            if result["reason"] in ("character_restriction", "slot_element", "slot_level"):
                blocked.append(dict(result, char_id=coordinates[index][0]))

    stock = []
    for item in affected:
        observed = counts.get(item)
        ordinary = ordinary_quartz_stack(item, elements, observed)
        capacity = stack_limits.get(item)
        known = ordinary and (item not in returned or capacity is not None and 0 <= capacity <= 65535)
        final_count = observed + before_equipped[item] - after_equipped[item] if ordinary else None
        stock.append(dict(item_id=item, observed_inventory=observed, projected_inventory=final_count,
                          return_capacity=capacity, known=known))
    result = {"stock": stock, "blocked_installs": blocked, "steps": None}
    if blocked or any(row["projected_inventory"] is not None and row["projected_inventory"] < 0 for row in stock):
        return {**result, "fits": False, "reason": "incompatible_slot_or_insufficient_stock"}
    if any(not row["known"] for row in stock):
        return {**result, "fits": None, "reason": "missing_ordinary_stock_or_capacity"}

    def can_install(index, incoming, state):
        code = check(index, incoming, state)["code"]
        return None if code is None else code == 0

    route_stock = {item: counts[item] for item in affected}
    plan = search_quartz_rearrangement(initial, target, route_stock, stack_limits, elements, can_install,
                                      max_states=max_states)
    if not plan["fits"] and buffers:
        plan = search_quartz_rearrangement(initial, target, route_stock, stack_limits, elements, can_install,
                                          max_states=max_states, buffers=buffers, buffer_items=affected)
    if plan["steps"] is not None:
        if len(plan["steps"]) > 2 * len(initial):
            return {**result, "fits": None, "reason": "route_step_limit_reached"}
        steps = []
        for step in plan["steps"]:
            character, slot, _ = coordinates[step["index"]]
            steps.append(dict(step, index=slot, char_id=character))
        return {**result, "fits": True, "steps": steps}
    reason = ("search_limit_reached" if plan.get("search_limit_reached") else
              "missing_install_evidence" if plan["fits"] is None else "no_supported_sequence")
    return {**result, "fits": plan["fits"], "reason": reason}


def compatible_rearrangement(plan, initial_checks, current_slots):
    """Combine static slot gates with the shortest stock and duplicate-checked path."""
    # The search installs only the desired item in each changed slot. Clearing a
    # slot cannot change its level, element restriction or the selected character.
    changed = [check for check in initial_checks
               if check["item_id"] and check["item_id"] != current_slots[check["index"]]["item_id"]]
    blocked = [check for check in changed if check["reason"] in ("slot_element", "slot_level", "character_restriction")]
    unknown = [check for check in changed if check["reason"] == "missing_input"]
    fits = plan["fits"]
    if blocked:
        fits = False
    elif fits is True and (unknown or any(step["incoming"] and step["install_check"]["code"] != 0
                                          for step in plan["steps"])):
        fits = None
    return dict(fits=fits, blocked_installs=blocked, missing_install_inputs=unknown,
                steps=plan["steps"] if fits is True else None)


def observed_inventory(current):
    counts = {}
    inventory = current.get("inventory", [])
    if not isinstance(inventory, list):
        raise ValueError("Invalid inventory observation")
    for row in inventory:
        if not isinstance(row, dict):
            raise ValueError("Invalid inventory observation")
        item, count = row.get("item_id"), row.get("count")
        if (type(item) is not int or not 0 <= item < 5000 or item in counts or
                type(count) is not int or not 0 <= count <= 0x1fffffff):
            raise ValueError("Invalid inventory observation")
        counts[item] = count
    return counts


def observed_acquisition_marks(snapshot):
    marks = {}
    for row in snapshot.get('inventory', ()):
        if 'acquisition_mark' not in row:
            continue
        mark = row['acquisition_mark']
        if type(mark) is not bool or not has_acquisition_mark(row['item_id']):
            raise ValueError('Invalid ordinary inventory acquisition mark')
        marks[row['item_id']] = mark
    return marks


def slot_options(current, index, names, tables):
    validate(current)
    if type(index) is not int or not 0 <= index < len(current["slots"]):
        raise ValueError("Slot index outside the captured loadout")
    counts = observed_inventory(current)
    character = current["char_id"]
    slot = current["slots"][index]
    equipped = [row["item_id"] for row in current["slots"]]
    labels = tables["definitions"].get(character, [])
    options = []
    for item, name in sorted(names.items(), key=lambda pair: (pair[1].casefold(), pair[0])):
        check = install_check(current["game"], character, index, item, equipped, slot["level"], labels,
                                   tables["level_words"], tables["elements"], tables["duplicate_rules"],
                                   tables["character_restrictions"])
        options.append(dict(item_id=item, name=name, code=check["code"], reason=check["reason"],
                            observed_inventory=counts.get(item)))
    return dict(format="fdkss.quartz-options", version=1, game=current["game"], build_sha256=current["build_sha256"],
                char_id=character, index=index, current_item=slot["item_id"], current_level=slot["level"],
                counts_by_reason=dict(Counter(row["reason"] for row in options)), options=options)


def capture_scope(before, after):
    validate(before)
    validate(after)
    if (before["game"], before["char_id"]) != (after["game"], after["char_id"]):
        raise ValueError("Select captures for the same game, build and character")
    if not isinstance(before.get("map_id"), str) or not before["map_id"] or before["map_id"] != after.get("map_id"):
        raise ValueError("Select captures with the same observed field map")
    identities = [s.get("process") for s in (before, after)]
    for identity in identities:
        if identity is not None and (not isinstance(identity, dict) or any(
                type(identity.get(k)) is not int or identity[k] <= 0 for k in ("pid", "creation_filetime"))):
            raise ValueError("Invalid capture process identity")
    same_process = None
    if all(p is not None for p in identities):
        same_process = all(identities[0][k] == identities[1][k] for k in ("pid", "creation_filetime"))
        if not same_process:
            raise ValueError("Captures belong to different game processes")
    return same_process


def verify_restoration(before, after, stock_items=()):
    """Compare captured slot, stock and ordinary acquisition values with the initial capture."""
    same_process = capture_scope(before, after)
    initial_counts, final_counts = observed_inventory(before), observed_inventory(after)

    if (len(stock_items) > 64 or not all(map(has_acquisition_mark, stock_items)) or
            len(set(stock_items)) != len(stock_items)):
        raise ValueError('Expected up to 64 distinct ordinary inventory IDs')
    items = sorted(stock_items or filter(has_acquisition_mark, initial_counts.keys() | final_counts.keys()))
    initial_marks, final_marks = observed_acquisition_marks(before), observed_acquisition_marks(after)
    changes = compare(before, after)['changes']
    inventory = []
    for item in items:
        first_count, last_count = initial_counts.get(item), final_counts.get(item)
        if any(count is not None and count > 65535 for count in (first_count, last_count)):
            raise ValueError('Ordinary inventory count exceeds its stored width')
        first_mark, last_mark = initial_marks.get(item), final_marks.get(item)
        inventory.append(dict(item_id=item, count_before=first_count, count_after=last_count,
                              acquisition_before=first_mark, acquisition_after=last_mark,
                              count_matches=None if first_count is None or last_count is None else first_count == last_count,
                              acquisition_matches=None if first_mark is None or last_mark is None else first_mark == last_mark))
    matches = [row[key] for row in inventory for key in ('count_matches', 'acquisition_matches')]
    state = 'mismatched' if changes or False in matches else 'incomplete' if not matches or None in matches else 'matched'
    return dict(format='fdkss.quartz-restoration-check', version=1, game=before['game'],
                build_sha256=before['build_sha256'], char_id=before['char_id'], map_id=before['map_id'],
                same_process=same_process, state=state, changed_slots=changes, inventory=inventory, atomic=False)


def compare_step_inventory(first, second, outgoing, incoming):
    affected = {item for item in (outgoing, incoming) if item}
    unexpected = [item for item in sorted((first.keys() & second.keys()) - affected) if first[item] != second[item]]
    stacks = []
    for item in sorted(affected):
        old, new = first.get(item), second.get(item)
        if any(count is not None and count > 65535 for count in (old, new)):
            raise ValueError("Ordinary Quartz count exceeds its stored width")
        delta = 1 if item == outgoing else -1
        matches = None if old is None or new is None else new == old + delta
        stacks.append(dict(item_id=item, before=old, after=new, expected_delta=delta, matches=matches))
    return stacks, unexpected


def verify_step(before, after, index, incoming, elements):
    """Compare observed postconditions for one ordinary inventory-backed Quartz change."""
    same_process = capture_scope(before, after)
    if type(index) is not int or not 0 <= index < len(before["slots"]):
        raise ValueError("Slot index outside the captured loadout")
    outgoing = before["slots"][index]["item_id"]
    if type(incoming) is not int or incoming == outgoing:
        raise ValueError("Expected a different incoming Quartz ID or zero to clear the slot")
    affected = {i for i in (outgoing, incoming) if i != 0}
    if not all(ordinary_quartz_stack(i, elements, 0) for i in affected):
        raise ValueError("Step involves an item outside the ordinary Quartz profile")
    first, second = observed_inventory(before), observed_inventory(after)
    changes = compare(before, after)["changes"]
    slot_matches = after["slots"][index]["item_id"] == incoming
    other_changes = [r["index"] for r in changes if r["index"] != index and r["before_item"] != r["after_item"]]
    level_changes = [r["index"] for r in changes if r["before_level"] != r["after_level"]]
    stacks, unexpected = compare_step_inventory(first, second, outgoing, incoming)
    matches = [r["matches"] for r in stacks]
    mismatch = not slot_matches or other_changes or level_changes or unexpected or False in matches
    state = "mismatched" if mismatch else "incomplete" if None in matches else "matched"
    return dict(format="fdkss.quartz-step-check", version=1, game=before["game"], build_sha256=before["build_sha256"],
                char_id=before["char_id"], map_id=before["map_id"], same_process=same_process, index=index,
                outgoing=outgoing, incoming=incoming, observed_item=after["slots"][index]["item_id"], state=state,
                slot_matches=slot_matches, changed_other_slots=other_changes, changed_levels=level_changes,
                inventory=stacks, unexpected_inventory_changes=unexpected, atomic=False)


def preview(desired, current, level_words=None, definitions=None, stack_limits=None, elements=None, duplicate_rules=None,
            character_restrictions=None):
    validate(current)
    changes = compare(current, desired)["changes"]
    wanted = Counter(slot["item_id"] for slot in desired["slots"] if slot["item_id"] != 0)
    equipped = Counter(slot["item_id"] for slot in current["slots"] if slot["item_id"] != 0)
    counts = observed_inventory(current)
    items = []
    for item, quantity in sorted(wanted.items()):
        extra = max(0, quantity - equipped[item])
        stock = counts.get(item)
        items.append(dict(item_id=item, desired_slots=quantity, currently_slotted=equipped[item],
                          additional_copies=extra, observed_inventory=stock,
                          shortfall_against_observed_count=None if stock is None else max(0, extra-stock)))
    report = dict(format="fdkss.quartz-preview", version=1, game=current["game"], build_sha256=current["build_sha256"],
                char_id=desired["char_id"], changes=changes, items=items, legality="unverified", atomic=False)
    if stack_limits is not None:
        checks = []
        for change in changes:
            item = change["before_item"]
            if item == 0 or item == change["after_item"]:
                continue
            stock = counts.get(item)
            limit = return_limit(item, stack_limits)
            checks.append(dict(index=change["index"], item_id=item, observed_inventory=stock, capacity=limit,
                               can_return_one=None if stock is None or limit is None else stock + 1 <= limit))
        report["return_capacity_checks"] = checks
        report["combined_quartz_returns"] = combined_quartz_returns(checks, elements)
        report["slot_order_inventory"] = slot_order_inventory(changes, counts, stack_limits, elements)
        report["direct_inventory_order"] = direct_inventory_order(changes, counts, stack_limits, elements)
    if level_words is not None:
        if current["game"] != "sky2":
            raise ValueError("Quartz table level check requires the pinned Sky2 build")
        checks = []
        for target, slot in zip(desired["slots"], current["slots"]):
            word = level_words.get(target["item_id"])
            minimum = None if word is None else minimum_slot_level(word)
            checks.append(dict(index=slot["index"], item_id=target["item_id"], current_level=slot["level"],
                               table_word=word, minimum_level=minimum,
                               meets_level=None if minimum is None else slot["level"] >= minimum))
        report["slot_level_checks"] = checks
        if definitions is not None:
            labels = definitions.get(current["char_id"], [])
            for row in checks:
                i = row["index"]
                row["slot_definition"] = dict(labels[i]) if i < len(labels) else None
    elif current["game"] == "sky1" and definitions is not None:
        labels = definitions.get(current["char_id"], [])
        checks = []
        for slot in current["slots"]:
            i = slot["index"]
            label = labels[i] if i < len(labels) else None
            passes = None if label is None else label["level_bypass_byte"] != 0 or slot["level"] != 0
            checks.append(dict(index=i, current_level=slot["level"], slot_definition=label,
                               passes_slot_level_gate=passes))
        report["slot_level_checks"] = checks
    if elements is not None:
        checks = []
        labels = definitions.get(current["char_id"], []) if definitions is not None else []
        for slot in desired["slots"]:
            index, item = slot["index"], slot["item_id"]
            restriction = labels[index].get("slot_restriction") if index < len(labels) else None
            element = elements.get(item)
            matches = None if element is None or restriction is None else restriction in (0, element)
            checks.append(dict(index=index, item_id=item, slot_restriction=restriction,
                               item_element=element, passes_element_check=matches))
        report["slot_element_checks"] = checks
    if duplicate_rules is not None:
        labels = definitions.get(current["char_id"], []) if definitions is not None else []
        report["preset_duplicate_checks"] = preset_duplicate_checks(desired["slots"], labels, duplicate_rules)
        if stack_limits is not None:
            report["direct_inventory_duplicate_order"] = direct_inventory_duplicate_order(
                changes, counts, stack_limits, elements, desired["slots"], labels, duplicate_rules)
            report["inventory_duplicate_rearrangement"] = quartz_rearrangement(
                current["slots"], desired["slots"], counts, stack_limits, elements, labels, duplicate_rules)
    if character_restrictions is not None:
        if any(data is None for data in (definitions,elements,duplicate_rules)) or (current["game"]=="sky2" and level_words is None):
            raise ValueError("Install compatibility requires this game's pinned tables")
        character = current["char_id"]
        labels = definitions.get(character,[])
        equipped = [s["item_id"] for s in current["slots"]]
        def installation(index, item):
            return install_check(current["game"],character,index,item,equipped,current["slots"][index]["level"],
                                      labels,level_words,elements,duplicate_rules,character_restrictions)
        report["install_checks_now"] = [installation(s["index"],s["item_id"]) for s in desired["slots"]]
        plan = report.get("inventory_duplicate_rearrangement")
        if plan and plan["fits"] is True:
            for step in plan["steps"]:
                i, item = step["index"], step["incoming"]
                step["install_check"] = installation(i,item)
                equipped[i] = item
        if plan is not None:
            report["compatible_rearrangement"] = compatible_rearrangement(
                plan, report["install_checks_now"], current["slots"])
    return report


def list_presets(directory, current=None, level_words=None, definitions=None, stack_limits=None, elements=None,
                 duplicate_rules=None, character_restrictions=None):
    if current is not None:
        validate(current)
    presets, invalid = [], []
    for path in sorted(directory.iterdir(), key=lambda entry: (entry.name.casefold(), entry.name)):
        if path.suffix.lower() != ".json" or not path.is_file():
            continue
        try:
            desired = load(path)
            validate(desired, allow_preset=True)
        except (ValueError, OSError, RecursionError) as error:
            invalid.append(dict(file=path.name, error=str(error)))
            continue
        if current is not None and (desired["game"], desired["char_id"]) != (current["game"], current["char_id"]):
            continue
        row = dict(name=path.stem, file=path.name, game=desired["game"], build_sha256=desired["build_sha256"],
                   char_id=desired["char_id"], slot_count=len(desired["slots"]))
        if current is not None:
            row["preview"] = preview(desired, current, level_words, definitions, stack_limits, elements, duplicate_rules,
                                     character_restrictions)
        presets.append(row)
    return dict(format="fdkss.quartz-presets", version=1, presets=presets, invalid=invalid)


def preset_items(presets, game, character):
    items = set()
    for desired in presets:
        validate(desired, allow_preset=True)
        if desired["game"] != game or desired["char_id"] != character:
            raise ValueError("Inventory preset must match the selected game and character")
        items.update(slot["item_id"] for slot in desired["slots"] if 0 < slot["item_id"] < 5000)
    if len(items) > 64:
        raise ValueError("Inventory presets exceed 64 distinct item IDs")
    return sorted(items)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    save = commands.add_parser("capture")
    save.add_argument("--game", choices=sorted(LAYOUTS), default="sky2")
    save.add_argument("--pid", required=True, type=int)
    save.add_argument("--character", required=True, type=int)
    save.add_argument("--tables", type=Path, help="Copied English table folder for optional item names")
    save.add_argument("--inventory-for", action="append", type=Path, default=[], metavar="PRESET",
                      help="Include inventory counts for this preset's items (repeatable)")
    save.add_argument("output", type=Path, help="New named loadout file")
    saved = commands.add_parser("from-save", help="Read a Sky loadout from a copied save")
    characters = commands.add_parser("characters", help="List stored character IDs from a copied Sky save")
    for command in (saved, characters):
        command.add_argument("save", type=Path)
    compare_saves = commands.add_parser('compare-saves', help='Compare stored Quartz slots in two copied Sky saves')
    compare_saves.add_argument('previous', type=Path)
    compare_saves.add_argument('current', type=Path)
    compare_saves.add_argument('--stock-item', action='append', type=int, default=[], metavar='ID',
                               help='Compare stored count and available acquisition mark for this item (repeatable)')
    for command in (saved, characters, compare_saves):
        command.add_argument("--executable", required=True, type=Path, help="Pinned Sky executable for layout verification")
    saved.add_argument("output", type=Path, help="New named loadout file")
    saved.add_argument("--character", required=True, type=int)
    saved.add_argument("--tables", type=Path, help="Copied English tables for item names")
    saved.add_argument("--quartz-stock", action="store_true", help="Read stock for every Quartz in the pinned Orbment table")
    diff = commands.add_parser("compare")
    diff.add_argument("previous", type=Path)
    diff.add_argument("current", type=Path)
    options = commands.add_parser("options", help="Inspect named Quartz choices for one captured Sky slot")
    options.add_argument("current", type=Path)
    options.add_argument("--slot", required=True, type=int, metavar="INDEX")
    options.add_argument("--tables", required=True, type=Path, help="Pinned English tables for the captured game")
    step = commands.add_parser("verify-step", help="Check two Sky field observations around one Quartz change")
    step.add_argument("before", type=Path)
    step.add_argument("after", type=Path)
    step.add_argument("--slot", required=True, type=int, metavar="INDEX")
    step.add_argument("--item", required=True, type=int, help="Expected incoming Quartz ID, or 0 for removal")
    step.add_argument("--tables", required=True, type=Path, help="Pinned English item table directory")
    route = commands.add_parser('verify-route', help='Check ordered captures against a compatible Quartz preview')
    route.add_argument('preview', type=Path)
    route.add_argument('captures', type=Path, nargs='+', help='Initial capture and one after each planned step')
    route.add_argument('--tables', required=True, type=Path, help='Pinned English item table directory')
    restore = commands.add_parser('verify-restoration', help='Check slot, stock and acquisition values against the initial capture')
    restore.add_argument('initial', type=Path)
    restore.add_argument('restored', type=Path)
    restore.add_argument('--stock-item', action='append', type=int, default=[], metavar='ID',
                         help='Check this ordinary inventory ID (repeatable)')
    plan = commands.add_parser("plan", help="Create a named preset by editing slots offline")
    plan.add_argument("base", type=Path, help="Field capture or existing preset")
    plan.add_argument("output", type=Path, help="New JSON preset file")
    plan.add_argument("--slot", required=True, action="append", metavar="INDEX=ITEM",
                      help="Zero-based slot and English Quartz name, item ID or empty (repeatable)")
    plan.add_argument("--tables", required=True, type=Path, help="Pinned English item table directory")
    inspect = commands.add_parser("preview", help="Compare a preset with a live field or a captured loadout")
    source = inspect.add_mutually_exclusive_group(required=True)
    source.add_argument("--pid", type=int, help="Process ID for a fresh field observation")
    source.add_argument("--current", type=Path, help="Saved loadout observation with optional inventory counts")
    inspect.add_argument("preset", type=Path)
    inspect.add_argument("--tables", type=Path, help="Pinned English tables for this game's slot level checks")
    presets = commands.add_parser("presets", help="List named JSON presets saved in a folder")
    presets.add_argument("directory", type=Path)
    presets.add_argument("--current", type=Path, help="Compare every matching preset with this saved observation")
    presets.add_argument("--tables", type=Path, help="Pinned English tables for this game's slot level checks")
    for command in (inspect, presets):
        command.add_argument("--return-capacity", action="store_true",
                             help="Check outgoing stack capacity and project stock during replacements in slot order")
    args = parser.parse_args()
    checks = {}
    if args.command in ("from-save", "characters", "compare-saves"):
        with args.executable.open("rb") as stream:
            digest = hashlib.file_digest(stream,"sha256").hexdigest()
            game = next((key for key, layout in LAYOUTS.items() if layout.build == digest), None)
            if game is None:
                raise ValueError("Unrecognized Sky executable for the saved loadout")
        if args.command == 'compare-saves':
            result = compare_saved_loadouts(read_copied_save(args.previous), read_copied_save(args.current), game,
                                            stock_ids=args.stock_item)
            print(json.dumps(result, indent=2))
            return
        packed = read_copied_save(args.save)
        if args.command == "characters":
            print(json.dumps(saved_characters(packed,game),indent=2))
            return
        quartz_ids = ()
        if args.quartz_stock:
            if not args.tables:
                parser.error("--quartz-stock requires --tables with the pinned English tables")
            from quartz_catalog import preview_inputs
            quartz_ids = preview_inputs(args.tables, game, False)["duplicate_rules"].keys()
        snapshot = saved_loadout(packed,game,args.character,quartz_ids=quartz_ids)
        if args.tables:
            from quartz_catalog import loadout_item_names
            names = loadout_item_names(args.tables,game)
            for slot in snapshot["slots"]:
                slot["item_name"] = names.get(slot["item_id"])
        validate(snapshot)
        save_new(args.output,snapshot)
        return
    if args.command == 'verify-restoration':
        result = verify_restoration(load(args.initial), load(args.restored), args.stock_item)
        print(json.dumps(result, indent=2))
        if result['state'] != 'matched':
            raise SystemExit(1)
        return
    if args.command == "verify-step":
        from quartz_catalog import ordinary_quartz_elements
        before, after = load(args.before), load(args.after)
        validate(before)
        elements = ordinary_quartz_elements(args.tables, before["game"])
        result = verify_step(before, after, args.slot, args.item, elements)
        print(json.dumps(result, indent=2))
        if result["state"] != "matched":
            raise SystemExit(1)
        return
    if args.command == 'verify-route':
        from quartz_catalog import ordinary_quartz_elements
        from quartz_route import verify_route
        plan_data = read_loadout_file(args.preview)
        captures_data = [read_loadout_file(path) for path in args.captures]
        captures = [json.loads(data) for data in captures_data]
        validate(captures[0])
        elements = ordinary_quartz_elements(args.tables, captures[0]["game"])
        result = verify_route(json.loads(plan_data), captures, elements)
        result['preview_sha256'] = hashlib.sha256(plan_data).hexdigest()
        result['capture_sha256'] = [hashlib.sha256(data).hexdigest() for data in captures_data]
        print(json.dumps(result, indent=2))
        if result['state'] != 'matched':
            raise SystemExit(1)
        return
    if args.command == "options":
        from quartz_catalog import loadout_item_names, preview_inputs
        current = load(args.current)
        validate(current)
        game = current["game"]
        tables = preview_inputs(args.tables, game, False)
        names = loadout_item_names(args.tables, game)
        names = {item:names[item] for item in tables["duplicate_rules"]}
        print(json.dumps(slot_options(current, args.slot, names, tables), indent=2))
        return
    if getattr(args, "return_capacity", False) and not args.tables:
        parser.error("--return-capacity requires --tables with the game's pinned English item table")
    if args.command == "presets":
        current = None if args.current is None else load(args.current)
        if args.tables:
            if current is None:
                parser.error("Preset level checks require --current")
            validate(current)
            from quartz_catalog import preview_inputs
            checks = preview_inputs(args.tables, current["game"], args.return_capacity)
        print(json.dumps(list_presets(args.directory, current, **checks), indent=2))
        return
    if args.command == "compare":
        print(json.dumps(compare(load(args.previous), load(args.current)), indent=2))
        return
    if args.command == "plan":
        from quartz_catalog import item_rows
        base = load(args.base)
        validate(base, allow_preset=True)
        names = {item: row["name"] for item, row in item_rows(args.tables, base["game"]).items()
                 if row["category"] == 0x12}
        save_new(args.output, plan_preset(base, args.slot, names))
        return
    desired = None
    if args.command == "preview":
        desired = load(args.preset)
        validate(desired, allow_preset=True)
        if args.tables:
            from quartz_catalog import preview_inputs
            checks = preview_inputs(args.tables, desired["game"], args.return_capacity)
        if args.current is not None:
            print(json.dumps(preview(desired, load(args.current), **checks), indent=2))
            return
    if not 0 < args.pid <= 0xffffffff:
        parser.error("Expected a positive Windows process ID")
    from game_live_backend import ProfileProcess
    from run_game_tests import select_profile
    from known_field import capture_from
    from runtime_status import opened_process_identity
    character = desired["char_id"] if desired is not None else args.character
    game = desired["game"] if desired is not None else args.game
    presets = [desired] if desired is not None else (load(path) for path in args.inventory_for)
    item_ids = preset_items(presets, game, character)
    profile = select_profile(game,"core-lifecycle")
    with ProfileProcess(args.pid, profile) as process:
        identity = opened_process_identity(process, profile)
        with_equipped = args.return_capacity if desired is not None else bool(args.inventory_for)
        snapshot = capture(process, profile, character, capture_from, item_ids, include_equipped=with_equipped)
        snapshot["process"] = {key:identity[key] for key in ("pid", "creation_filetime")}
    if desired is not None:
        report = preview(desired, snapshot, **checks)
        report["process"] = snapshot["process"]
        print(json.dumps(report, indent=2))
        return
    if args.tables:
        if game == "sky2":
            from quartz_catalog import catalog, slot_definitions
            data = catalog(args.tables)
            names = {row["item_id"]:row["name"] for row in data["quartz"]}
            labels = slot_definitions(data["slots"]).get(character, [])
            for slot in snapshot["slots"]:
                i = slot["index"]
                slot["slot_definition"] = labels[i] if i < len(labels) else None
        else:
            from quartz_catalog import loadout_item_names
            names = loadout_item_names(args.tables, game)
        for slot in snapshot["slots"]:
            slot["item_name"] = names.get(slot["item_id"])
    validate(snapshot)
    save_new(args.output, snapshot)


if __name__ == "__main__":
    main()
