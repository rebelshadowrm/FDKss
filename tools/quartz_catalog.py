"""Export read-only Orbment, Quartz, and Shard Skill catalogs from pinned tables."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from table_inspect import decode, load_game_schemas

# English tables from the pinned Sky2 release. Identical section names occur in Sky1.
PINS = {
    "t_orbment.tbl": "42b3d374ff7b937e4532428fa334f8c6d6402896c0bb379f20ed0feadc32b434",
    "t_item.tbl": "16a8703a01e02ec9782d2d36dbdf1f3b150ba96982cf141c6a49f301a351abea",
}
ITEM_TABLE_PINS = {
    "sky1": "d242aac5db85256befd5cadd41770bda5ffabbaf1e2d344f51bb2c108605c3fb",
    "sky2": PINS["t_item.tbl"],
}
SKY1_ORBMENT_PIN = "8e6702c87e335fbffa334f00977decae33e72731206cdc6b6082b8d717e4e493"
DAYBREAK_ITEM_TABLE_PINS = {
    "daybreak1": "cbae3ff6c542a34a975e2d41232bf9fb7acedc346c4c1425717483f97417c33d",
    "daybreak2": "d259ac911bbb70d03d40c72cf344241809b6d7906e9d65c56abe402e4f8e8ec3",
}
SHARD_SKILL_TABLE = "t_shard_skill.tbl"
DAYBREAK_SHARD_TABLE_PINS = {
    "daybreak1": "860a93a489f1091bc5a47140c6f85f654f05401d691a7b04d80f2183c3500804",
    "daybreak2": "a062048073665f662ed84f632392195722231ca23ddba8d7b4ba24997efc12f5",
}
HORIZON_SHARD_TABLE_PIN = "a564858685eb9b0adf17ed2aad8c017bbfc2acfb3f805ce4738b1be0df12fa22"
HORIZON_ITEM_TABLE_PIN = "99fd16495c7773d5abdba164b09c3cab100d62f5ec53346c45aede0a59fe9c80"
HORIZON_JAPANESE_ITEM_TABLE_PIN = "c66937ee793356c244c613c84cee3174829c9f7a5ed001cd35a3128e178c644e"
XIPHA_LINE_TABLE = "t_quartz_line.tbl"
XIPHA_LINE_TABLE_PINS = {
    "daybreak1": "1d3e273094d0cc501647c4b1330547ad99614a59d0c6c6c6ceadbeea94e823f3",
    "daybreak2": "41d085f66de09fcf3d2cc596c918d1f3da663bf3ba045e58092a38042c9d4227",
    "horizon": "f9cb7c7ffaffeca1fa06ffee97fa66c75ab077ec83fa96295c565cadbbc49d4a",
}
ELEMENTS = ("earth", "water", "fire", "wind", "time", "space", "mirage")
XIPHA_LINES = ("weapon", "shield", "drive", "extra")
XIPHA_JAPANESE_LINE_NAMES = ("ウェポン", "シールド", "ドライブ")
HORIZON_ITEM_FIELDS = {"id": "u32", "untested_before_category": "d20", "category": "u8", "untested_before_text": "d191",
                       "name": "ptr_str_utf8", "description": "ptr_str_utf8", "untested_tail": "d16"}
HORIZON_QUARTZ_FIELDS = {"quartz_id": "u16", "untested_before_amounts": "d14",
                         **{element: "u8" for element in ELEMENTS}, "untested_tail": "d5"}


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


def require_section(headers, name):
    matches = [row for row in headers if row["name"] == name]
    if len(matches) != 1 or matches[0]["status"] != "decoded" or not matches[0]["records"]:
        raise ValueError("Expected one nonempty decoded " + name)
    return matches[0]


def xipha_line_restriction(description, raw_hex, *, japanese=False):
    """Corroborate the serialized item line codes with the title's item text."""
    codes = tuple(bytes.fromhex(raw_hex)[23:25])
    first_line = (description or "").split("\n", 1)[0]
    heading, has_marker, marker = first_line.partition("<C2>")
    marker = marker.removesuffix("</C>").strip()
    result = {"status": "unavailable", "serialized_codes": list(codes), "description_marker": marker or None}
    has_elements = "属性値：" in heading if japanese else heading.startswith("Element Value:")
    if not has_elements:
        return result
    if codes == (0, 0) and not has_marker and not first_line.endswith(("Line Only", "ライン専用")):
        return {**result, "status": "passed", "allowed_lines": list(XIPHA_LINES)}
    if len(codes) != 2 or codes[0] not in (1, 2, 3) or codes[1] != 4:
        return result
    index = codes[0] - 1
    line = XIPHA_LINES[index]
    expected = (XIPHA_JAPANESE_LINE_NAMES[index] + "・EXTRAライン専用" if japanese else
                line.capitalize() + "/Extra Line Only")
    if marker.replace("･", "・") != expected:
        return result
    return {**result, "status": "passed", "allowed_lines": [line, "extra"]}


def xipha_item_affinity(item_row):
    code = bytes.fromhex(item_row["raw_hex"])[30]
    return ELEMENTS[code - 1] if 1 <= code <= len(ELEMENTS) else None


def xipha_slot_rate(folder, game):
    """Read the corroborated elemental-slot multiplier for an exact Xipha profile."""
    expected = XIPHA_LINE_TABLE_PINS.get(game)
    if expected is None:
        raise ValueError("Unknown Xipha Quartz line profile")
    try:
        with (folder / XIPHA_LINE_TABLE).open("rb") as stream:
            data = stream.read(65537)
    except FileNotFoundError:
        return None
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Unrecognized Quartz line table for " + game)
    section_name = "ElementSlotRate"
    schema = {"version": 1, "schema": {"element_slot_rate": "f32"}}
    identity = {"source": "FDKss Xipha slot multiplier", "explicit_game": game,
                "sha256": hashlib.sha256(json.dumps(schema, separators=(",", ":")).encode()).hexdigest()}
    headers = decode(data, {section_name: [(schema, identity)]}, game, strict_schema=False)["headers"]
    section = require_section(headers, section_name)
    rows = section["records"]
    if len(rows) != 1 or rows[0]["fields"]["element_slot_rate"] != 2.0:
        raise ValueError("Quartz line table differs from the corroborated Xipha slot multiplier")
    return {"multiplier": 2, "source_sha256": {XIPHA_LINE_TABLE: expected}, "schema": section["schema"]}


def daybreak_catalog(folder, game):
    """Join serialized Quartz parameters to same-table item text by numeric ID."""
    expected = DAYBREAK_ITEM_TABLE_PINS.get(game)
    if expected is None:
        raise ValueError("Unknown Daybreak Quartz profile")
    with (folder / "t_item.tbl").open("rb") as stream:
        data = stream.read(8 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Unrecognized English item table for " + game)
    schemas, manifest = load_game_schemas(game)
    headers = decode(data, schemas, game, manifest, strict_schema=False)["headers"]
    sections = {name: require_section(headers, name) for name in ("ItemTableData", "QuartzParam")}

    items = {}
    for index, row in enumerate(sections["ItemTableData"]["records"]):
        item_id = row["fields"]["id"]
        if item_id in items:
            raise ValueError("Duplicate Daybreak item ID")
        items[item_id] = index, row
    entries, joined = [], set()
    for index, row in enumerate(sections["QuartzParam"]["records"]):
        fields = row["fields"]
        item_id = fields["quartz_id"]
        if item_id in joined or item_id not in items:
            raise ValueError(f"Duplicate or unmatched Daybreak Quartz ID {item_id}")
        item_index, item_row = items[item_id]
        item = item_row["fields"]
        if not isinstance(item["name"], str) or not item["name"].strip():
            raise ValueError(f"Missing Daybreak Quartz name for ID {item_id}")
        joined.add(item_id)
        entries.append(dict(item_id=item_id, name=item["name"], description=item["description"],
                            affinity=xipha_item_affinity(item_row),
                            quartz_row=index, item_row=item_index,
                            sepith_cost={key: fields[key + "_sepith_cost"] for key in ELEMENTS},
                            elemental_amount={key: fields[key + "_elemental_amount"] for key in ELEMENTS},
                            unknown_fields={key: fields[key] for key in ("byte1", "int1")},
                            line_restriction=xipha_line_restriction(item["description"], row["raw_hex"]),
                            quartz_raw_hex=row["raw_hex"]))

    return dict(format="fdkss.daybreak-quartz-catalog", version=1, game=game, language="en",
                source_sha256={"t_item.tbl": expected},
                sections={name: {key: row[key] for key in ("directory_index", "record_size", "count", "schema")}
                          for name, row in sections.items()},
                quartz=entries)


def daybreak_shard_skills(folder, game):
    """Read the selected game's stored Shard Skill elemental requirements, if supplied."""
    expected = DAYBREAK_SHARD_TABLE_PINS.get(game)
    if expected is None:
        raise ValueError("Unknown Daybreak Shard Skill profile")
    return read_shard_skills(folder, game, expected)


def read_shard_skills(folder, game, expected):
    try:
        with (folder / SHARD_SKILL_TABLE).open("rb") as stream:
            data = stream.read(8 * 1024 * 1024 + 1)
    except FileNotFoundError:
        return None
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Unrecognized English Shard Skill table for " + game)
    schemas, manifest = load_game_schemas(game)
    headers = decode(data, schemas, game, manifest, strict_schema=False)["headers"]
    section = require_section(headers, "ShardSkillParam")
    skills = {}
    for index, row in enumerate(section["records"]):
        fields = row["fields"]
        skill_id, name = fields["id"], fields["name"]
        if skill_id in skills or not isinstance(name, str) or not name.strip():
            raise ValueError(f"Duplicate or unnamed Shard Skill ID {skill_id}")
        skills[skill_id] = {"name": name, "record_index": index,
                            "requirements": {key: fields["element_" + key] for key in ELEMENTS}}
    return {"sha256": expected, "schema": section["schema"], "skills": skills}


def horizon_shard_catalog(folder):
    table = horizon_shard_skills(folder)
    if table is None:
        raise ValueError(f"Horizon requires the copied English {SHARD_SKILL_TABLE}")
    return {"format": "fdkss.horizon-shard-skill-catalog", "version": 1, "game": "horizon", "language": "en",
            "source_sha256": {SHARD_SKILL_TABLE: table["sha256"]}, "schema": table["schema"],
            "coverage": {"shard_skill_requirements": "available", "quartz_items": "unavailable",
                         "slot_eligibility": "unavailable"},
            "skills": [{"skill_id": skill_id, **row} for skill_id, row in table["skills"].items()]}


def horizon_shard_skills(folder):
    return read_shard_skills(folder, "horizon", HORIZON_SHARD_TABLE_PIN)


def horizon_description_elements(description, *, japanese=False):
    line = description.split("\n", 1)[0] if description else ""
    if japanese:
        _, marker, line = line.partition("属性値：")
        if not marker:
            return None
    elif not line.startswith("Element Value:"):
        return None
    matches = re.findall(r"<I(\d+)>(?:\s*<[^>]+>)*\s*[x\u00d7](\d+)", line)
    if not matches or len(matches) != line.count("<I"):
        return None
    values = dict.fromkeys(ELEMENTS, 0)
    for icon, amount in matches:
        index, value = int(icon) - 42, int(amount)
        if not 0 <= index < len(ELEMENTS) or not 1 <= value <= 255 or values[ELEMENTS[index]]:
            return None
        values[ELEMENTS[index]] = value
    return values


def read_horizon_quartz_table(path, *, japanese=False):
    with path.open("rb") as stream:
        data = stream.read(8 * 1024 * 1024 + 1)
    pin = HORIZON_JAPANESE_ITEM_TABLE_PIN if japanese else HORIZON_ITEM_TABLE_PIN
    if hashlib.sha256(data).hexdigest() != pin:
        raise ValueError(f"Unrecognized {'Japanese' if japanese else 'English'} item table for horizon")
    layouts = {"ItemTableData": HORIZON_ITEM_FIELDS, "QuartzParam": HORIZON_QUARTZ_FIELDS}
    schemas = {}
    for section, fields in layouts.items():
        schema = {"version": 1, "schema": fields}
        identity = {"source": "FDKss Horizon Quartz catalog", "explicit_game": "horizon",
                    "sha256": hashlib.sha256(json.dumps(schema, separators=(",", ":")).encode()).hexdigest()}
        schemas[section] = [(schema, identity)]
    headers = decode(data, schemas, "horizon")["headers"]
    items, quartz = (require_section(headers, section) for section in layouts)
    item_map = {row["fields"]["id"]: (index, row) for index, row in enumerate(items["records"])}
    if len(item_map) != items["count"]:
        raise ValueError("Duplicate Horizon item IDs")
    joined, entries = set(), []
    for index, row in enumerate(quartz["records"]):
        fields = row["fields"]
        item_id = fields["quartz_id"]
        item_index, item_row = item_map.get(item_id, (None, {}))
        item = item_row.get("fields", {})
        if item_id in joined or item.get("category") != 22 or not (item["name"] or "").strip():
            raise ValueError(f"Invalid Horizon Quartz item join for ID {item_id}")
        joined.add(item_id)
        stored = {element: fields[element] for element in ELEMENTS}
        described = horizon_description_elements(item["description"], japanese=japanese)
        entries.append({"item_id": item_id, "name": item["name"], "description": item["description"],
                        "affinity": xipha_item_affinity(item_row),
                        "item_row": item_index, "quartz_row": index, "quartz_raw_hex": row["raw_hex"],
                        "line_restriction": xipha_line_restriction(item["description"], row["raw_hex"], japanese=japanese),
                        "elemental_amount": stored, "described_elemental_amount": described,
                        "elemental_values_status": "corroborated" if stored == described else
                        "unavailable" if described is None else "conflicting"})
    if joined != {item for item, (_, row) in item_map.items() if row["fields"]["category"] == 22}:
        raise ValueError("Horizon Quartz and item sections have different Quartz inventories")
    return {"format": "fdkss.horizon-quartz-catalog", "version": 1, "game": "horizon", "language": "ja" if japanese else "en",
            "source_sha256": {"t_item.tbl": pin},
            "sections": {row["name"]: {key: row[key] for key in ("record_size", "count", "schema")} for row in (items, quartz)},
            "coverage": {"slot_eligibility": "unavailable"}, "quartz": entries}


def horizon_quartz_catalog(folder, japanese_item_table=None):
    english = read_horizon_quartz_table(folder / "t_item.tbl")
    if japanese_item_table is None:
        return english
    japanese = read_horizon_quartz_table(japanese_item_table, japanese=True)
    by_id = {row["item_id"]: row for row in japanese["quartz"]}
    if ({row["item_id"]: row["quartz_raw_hex"] for row in english["quartz"]}
            != {item: row["quartz_raw_hex"] for item, row in by_id.items()}):
        raise ValueError("English and Japanese Horizon Quartz records differ")
    english["source_sha256"]["ja/t_item.tbl"] = japanese["source_sha256"]["t_item.tbl"]
    for row in english["quartz"]:
        japanese_row = by_id[row["item_id"]]
        ja = japanese_row["described_elemental_amount"]
        line = row["line_restriction"]
        japanese_line = japanese_row["line_restriction"]
        line["japanese_description_marker"] = japanese_line["description_marker"]
        if japanese_line.get("allowed_lines") != line.get("allowed_lines"):
            line["status"] = "unavailable"
            line.pop("allowed_lines", None)
        descriptions = {"en": row["described_elemental_amount"], "ja": ja}
        supporting = [language for language, amounts in descriptions.items() if amounts == row["elemental_amount"]]
        row.update(japanese_described_elemental_amount=ja, elemental_corroboration=supporting,
                   elemental_values_status="corroborated" if supporting else
                   "conflicting" if any(amounts is not None for amounts in descriptions.values()) else "unavailable")
    return english


def loadout_item_names(folder, game):
    if game == "sky2":
        return {row["item_id"]: row["name"] for row in catalog(folder)["quartz"]}
    return {key:row["name"] for key,row in item_rows(folder,game).items()}


def item_rows(folder, game):
    if game not in ITEM_TABLE_PINS:
        raise ValueError("Unknown Sky item table profile")
    with (folder / "t_item.tbl").open("rb") as stream:
        data = stream.read(8 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != ITEM_TABLE_PINS[game]:
        raise ValueError("Unrecognized English item table for " + game)
    schemas, manifest = load_game_schemas(game)
    sections = decode(data, schemas, game, manifest, strict_schema=False)["headers"]
    items, = [s for s in sections if s["name"] == "ItemTableData" and s["status"] == "decoded"]
    rows = {r["fields"]["id"]:r["fields"] for r in items["records"]}
    if len(rows) != len(items["records"]):
        raise ValueError("Duplicate item ID")
    return rows


def ordinary_quartz_elements(folder, game):
    return {item: row["element"] for item, row in item_rows(folder, game).items()
            if row["category"] == 0x12}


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
    if hashlib.sha256(data).hexdigest() != SKY1_ORBMENT_PIN:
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
    parser.add_argument("folder", type=Path, help="Directory containing copied English tables")
    parser.add_argument("output", type=Path, help="New catalog file")
    parser.add_argument("--game", choices=("sky2", *DAYBREAK_ITEM_TABLE_PINS, "horizon"), default="sky2")
    parser.add_argument("--quartz-items", action="store_true", help="Read Horizon's Quartz items and description evidence")
    parser.add_argument("--japanese-item-table", type=Path, help="Pinned Japanese Horizon t_item.tbl for additional description evidence")
    args = parser.parse_args()
    if args.quartz_items and args.game != "horizon":
        parser.error("--quartz-items requires --game horizon")
    if args.japanese_item_table and not args.quartz_items:
        parser.error("--japanese-item-table requires --quartz-items")
    if args.game == "sky2":
        result = catalog(args.folder)
    elif args.game == "horizon":
        result = horizon_quartz_catalog(args.folder, args.japanese_item_table) if args.quartz_items else horizon_shard_catalog(args.folder)
    else:
        result = daybreak_catalog(args.folder, args.game)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
