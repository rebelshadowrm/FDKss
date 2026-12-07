"""Export Sky2 English Orbment slot definitions and Quartz item names from copied tables."""
import argparse
import hashlib
import json
from pathlib import Path

from table_inspect import decode, load_game_schemas

# English tables from the pinned Sky2 release. Identical section names occur in Sky1.
PINS = {
    "t_orbment.tbl": "42b3d374ff7b937e4532428fa334f8c6d6402896c0bb379f20ed0feadc32b434",
    "t_item.tbl": "16a8703a01e02ec9782d2d36dbdf1f3b150ba96982cf141c6a49f301a351abea",
}


def sky2_sections(folder):
    schemas, manifest = load_game_schemas("sky2")
    sections = {}
    for filename, expected in PINS.items():
        with (folder / filename).open("rb") as stream:
            data = stream.read(8 * 1024 * 1024 + 1)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Unrecognized Sky2 English table: " + filename)
        result = decode(data, schemas, "sky2", manifest, strict_schema=False)
        for section in result["headers"]:
            name = section["name"]
            if name in ("ItemTableData", "OrbmentSlotParam", "QuartzParam"):
                if name in sections or section["status"] != "decoded":
                    raise ValueError("Expected one decoded " + name)
                sections[name] = [row["fields"] for row in section["records"]]

    return sections


def catalog(folder):
    sections = sky2_sections(folder)
    names = {item["id"]: item["name"] for item in sections["ItemTableData"]}
    quartz = [dict(item_id=row["item_id"], name=names[row["item_id"]],
                   equip_dupe_restriction=row["equip_dupe_restriction"],
                   slot_level_restriction=row["slot_level_restriction"])
              for row in sections["QuartzParam"]]
    slots = [{key: row[key] for key in ("char_id", "line_id", "slot_number", "slot_restriction")}
             for row in sections["OrbmentSlotParam"]]
    if (len(names) != len(sections["ItemTableData"]) or len({q["item_id"] for q in quartz}) != len(quartz) or
            len({(s["char_id"], s["line_id"], s["slot_number"]) for s in slots}) != len(slots)):
        raise ValueError("Ambiguous table identity")
    return dict(format="fdkss.quartz-catalog", version=1, game="sky2", language="en",
                source_sha256=dict(PINS), slots=slots, quartz=quartz)


def loadout_item_names(folder, game):
    if game == "sky2":
        return {row["item_id"]: row["name"] for row in catalog(folder)["quartz"]}
    return {key:row["name"] for key,row in item_rows(folder,game).items()}


def item_rows(folder, game):
    pins = {"sky1":"d242aac5db85256befd5cadd41770bda5ffabbaf1e2d344f51bb2c108605c3fb",
            "sky2":PINS["t_item.tbl"]}
    if game not in pins:
        raise ValueError("Unknown Sky item table profile")
    with (folder / "t_item.tbl").open("rb") as stream:
        data = stream.read(8 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != pins[game]:
        raise ValueError("Unrecognized English item table for " + game)
    schemas, manifest = load_game_schemas(game)
    sections = decode(data, schemas, game, manifest, strict_schema=False)["headers"]
    items, = [s for s in sections if s["name"] == "ItemTableData" and s["status"] == "decoded"]
    rows = {r["fields"]["id"]:r["fields"] for r in items["records"]}
    if len(rows) != len(items["records"]):
        raise ValueError("Duplicate item ID")
    return rows


def item_stack_limits(folder, game):
    return {item:row["stack_size"] for item,row in item_rows(folder, game).items()}


def slot_definitions(rows):
    """Group in file order, as the original Sky2 character/index lookup does."""
    grouped = {}
    for row in rows:
        grouped.setdefault(row["char_id"], []).append({
            key: row[key] for key in ("line_id", "slot_number", "slot_restriction")
        })
    return grouped


def sky1_orbment_inputs(folder):
    with (folder/"t_orbment.tbl").open("rb") as stream:
        data = stream.read(8*1024*1024+1)
    if hashlib.sha256(data).hexdigest() != "8e6702c87e335fbffa334f00977decae33e72731206cdc6b6082b8d717e4e493":
        raise ValueError("Unrecognized Sky1 English Orbment table")
    headers = decode(data, {}, "sky1", strict_schema=False)["headers"]
    slots, = [s for s in headers if s["name"] == "OrbmentSlotParam"]
    quartz, = [s for s in headers if s["name"] == "QuartzParam"]
    if (slots["record_size"], slots["count"], quartz["record_size"], quartz["count"]) != (28, 60, 40, 84):
        raise ValueError("Unexpected Sky1 Orbment definitions")
    grouped = {}
    for index, row in enumerate(slots["records"]):
        raw = bytes.fromhex(row["raw_hex"])
        char = int.from_bytes(raw[:4], "little")
        grouped.setdefault(char, []).append(dict(table_index=index, line_id=raw[4], slot_restriction=raw[6],
                                                 level_bypass_byte=raw[7]))
    rules = {}
    for row in quartz["records"]:
        raw = bytes.fromhex(row["raw_hex"])
        item = int.from_bytes(raw[:2], "little")
        offset = int.from_bytes(raw[8:16], "little")
        end = data.find(b"\0", offset)
        if not 0 < offset <= end or item in rules:
            raise ValueError("Invalid Sky1 Quartz identity or flag string")
        flags = data[offset:end]
        scope = "character" if b"S" in flags else "line" if b"L" in flags else "none"
        rules[item] = (raw[2], scope)
    return grouped, rules


def sky1_slot_definitions(folder):
    return sky1_orbment_inputs(folder)[0]


def preview_tables(folder, game):
    if game == "sky1":
        return None, sky1_slot_definitions(folder)
    if game != "sky2":
        raise ValueError("Unknown Quartz table adapter")
    data = catalog(folder)
    levels = {row["item_id"]:row["slot_level_restriction"] for row in data["quartz"]}
    return levels, slot_definitions(data["slots"])


def preview_inputs(folder, game, with_stack_limits):
    if game == "sky2":
        sections = sky2_sections(folder)
        quartz = sections["QuartzParam"]
        levels = {r["item_id"]: r["slot_level_restriction"] for r in quartz}
        definitions = slot_definitions(sections["OrbmentSlotParam"])
        # The pinned file stores strings. The loaded comparison reads the low two bits of a DWORD.
        modes = {"": "none", "S": "character", "L": "line"}
        duplicate_rules = {r["item_id"]: (r["equip_dupe_restriction"], modes[r["text1"]]) for r in quartz}
        items = {r["id"]: r for r in sections["ItemTableData"]}
        character_restrictions = {i:tuple(row["character_restrictions"]) for i,row in items.items()
                                  if row["category"]==0x12}
        if len(items) != len(sections["ItemTableData"]) or len(duplicate_rules) != len(quartz):
            raise ValueError("Ambiguous Sky2 item or Quartz ID")
    elif game == "sky1":
        levels = None
        definitions, duplicate_rules = sky1_orbment_inputs(folder)
        items = item_rows(folder, game)
        character_restrictions = {i:(row["character_restriction"],) for i,row in items.items()
                                  if row["category"] == 0x12}
    else:
        raise ValueError("Unknown Quartz table adapter")
    elements = {i: row["element"] for i, row in items.items() if row["category"] == 0x12}
    limits = {i: row["stack_size"] for i, row in items.items()} if with_stack_limits else None
    return dict(level_words=levels, definitions=definitions, stack_limits=limits,
                elements=elements, duplicate_rules=duplicate_rules, character_restrictions=character_restrictions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Directory containing copied t_item.tbl and t_orbment.tbl")
    parser.add_argument("output", type=Path, help="New catalog file")
    args = parser.parse_args()
    result = catalog(args.folder)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
