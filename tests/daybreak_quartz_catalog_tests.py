"""Test catalog joins and optionally verify all records in the pinned copied tables."""
import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from quartz_catalog import (
    DAYBREAK_ITEM_TABLE_PINS, DAYBREAK_SHARD_TABLE_PINS,
    daybreak_catalog, daybreak_shard_skills, horizon_quartz_catalog, horizon_shard_catalog, xipha_line_restriction,
    xipha_slot_rate,
)
from table_edit import edit
from table_inspect import decode, load_game_schemas


def fixture_table(item_ids=(17, 102), quartz_ids=(102, 17), duplicate_section=False):
    item_width, quartz_width = 248, 28
    item_data = bytearray(item_width * len(item_ids))
    quartz_data = b"".join(struct.pack("<8H7Bbi", item_id, 1, 3, 5, 7, 9, 11, 13,
                                      20, 30, 40, 50, 60, 70, 80, -6, -12345)
                          for item_id in quartz_ids)
    sections = [("ItemTableData", item_width, item_data), ("QuartzParam", quartz_width, quartz_data)]
    if duplicate_section:
        sections.append(sections[-1])
    start = 8 + 80 * len(sections)
    text_offset = start + sum(len(data) for _, _, data in sections)
    strings = bytearray()
    for i, item_id in enumerate(item_ids):
        label, description = f"Quartz {item_id}".encode(), f"Description {item_id}".encode()
        name_ptr = text_offset + len(strings)
        strings.extend(label + b"\0")
        description_ptr = text_offset + len(strings)
        strings.extend(description + b"\0")
        struct.pack_into("<I", item_data, i * item_width, item_id)
        struct.pack_into("<QQ", item_data, i * item_width + 216, name_ptr, description_ptr)
    header = bytearray(struct.pack("<4sI", b"#TBL", len(sections)))
    for name, width, data in sections:
        header.extend(struct.pack("<64s4I", name.encode(), 0, start, width, len(data) // width))
        start += len(data)
    return bytes(header) + b"".join(data for _, _, data in sections) + strings


def packed_catalog(path):
    """Check on-wire values independently of the selected schema decoder."""
    data = path.read_bytes()
    count, = struct.unpack_from("<I", data, 4)
    ranges = {}
    for index in range(count):
        name, _, start, width, rows = struct.unpack_from("<64s4I", data, 8 + 80 * index)
        name = name.partition(b"\0")[0]
        if name in (b"ItemTableData", b"QuartzParam"):
            assert name not in ranges
            ranges[name] = start, width, rows
    item_start, item_width, item_count = ranges[b"ItemTableData"]
    quartz_start, quartz_width, quartz_count = ranges[b"QuartzParam"]
    assert item_width == 248 and quartz_width == 28

    def text(pointer):
        return None if not pointer else data[pointer:data.index(b"\0", pointer)].decode("utf-8")

    items = {}
    for index in range(item_count):
        offset = item_start + index * item_width
        item_id, = struct.unpack_from("<I", data, offset)
        name, description = struct.unpack_from("<QQ", data, offset + 216)
        assert item_id not in items
        items[item_id] = index, text(name), text(description)
    rows = []
    for index in range(quartz_count):
        offset = quartz_start + index * quartz_width
        item_id, *values = struct.unpack_from("<8H7Bbi", data, offset)
        item_index, name, description = items[item_id]
        rows.append((item_id, name, description, index, item_index, values[:7], values[7:14],
                     values[14:], data[offset:offset + quartz_width].hex()))
    return rows


def project(catalog):
    order = ("earth", "water", "fire", "wind", "time", "space", "mirage")
    return [(q["item_id"], q["name"], q["description"], q["quartz_row"], q["item_row"],
             [q["sepith_cost"][key] for key in order], [q["elemental_amount"][key] for key in order],
             [q["unknown_fields"]["byte1"], q["unknown_fields"]["int1"]], q["quartz_raw_hex"])
            for q in catalog["quartz"]]


def packed_shard_skills(path, record_width=144):
    data = path.read_bytes()
    start, width, rows = struct.unpack_from("<III", data, 76)
    assert data[:8] == b"#TBL\x01\0\0\0"
    assert data[8:72].partition(b"\0")[0] == b"ShardSkillParam" and width == record_width
    elements = ("earth", "water", "fire", "wind", "time", "space", "mirage")
    skills = {}
    for index in range(rows):
        offset = start + index * width
        skill_id, *amounts = struct.unpack_from("<H2x7B", data, offset)
        name, = struct.unpack_from("<Q", data, offset + 120)
        assert skill_id not in skills
        skills[skill_id] = {"name": data[name:data.index(b"\0", name)].decode(), "record_index": index,
                            "requirements": dict(zip(elements, amounts))}
    return skills


def fixture_shard_table(width, skill_ids=(101, 105)):
    start, count = 88, len(skill_ids)
    records = bytearray(width * count)
    names = b"Guard\0Focus\0"
    text = start + len(records)
    for index, (skill, values, name) in enumerate(zip(skill_ids, ((2, 0, 3, 0, 0, 4, 0), (0, 2, 0, 0, 0, 0, 6)),
                                                      (text, text + 6))):
        struct.pack_into("<H2x7B", records, index * width, skill, *values)
        struct.pack_into("<Q", records, index * width + 120, name)
    header = struct.pack("<4sI64s4I", b"#TBL", 1, b"ShardSkillParam", 0, start, width, count)
    return header + records + names


class QuartzCatalogTests(unittest.TestCase):
    def test_xipha_slot_rate_refuses_unpinned_and_uncorroborated_values(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            table = directory / "t_quartz_line.tbl"
            raw = struct.pack("<4sI64s4If", b"#TBL", 1, b"ElementSlotRate", 0, 88, 4, 1, 2.0)
            self.assertIsNone(xipha_slot_rate(directory, "daybreak1"))
            table.write_bytes(raw)
            pin = hashlib.sha256(raw).hexdigest()
            with patch.dict("quartz_catalog.XIPHA_LINE_TABLE_PINS", {"daybreak1": pin}):
                self.assertEqual(xipha_slot_rate(directory, "daybreak1")["multiplier"], 2)
                changed = raw[:-4] + struct.pack("<f", 1.5)
                table.write_bytes(changed)
                with self.assertRaisesRegex(ValueError, "Unrecognized Quartz line table"):
                    xipha_slot_rate(directory, "daybreak1")
            with patch.dict("quartz_catalog.XIPHA_LINE_TABLE_PINS", {"daybreak1": hashlib.sha256(changed).hexdigest()}):
                with self.assertRaisesRegex(ValueError, "corroborated Xipha slot multiplier"):
                    xipha_slot_rate(directory, "daybreak1")

    def test_pinned_xipha_affinities_and_slot_rates_against_in_game_help(self):
        japanese_horizon = os.environ.get("FDKSS_HORIZON_JAPANESE_ITEM_TABLE")
        sources = (
            ("daybreak1", os.environ.get("FDKSS_DAYBREAK1_TABLES"), os.environ.get("FDKSS_DAYBREAK1_JAPANESE_TABLES")),
            ("daybreak2", os.environ.get("FDKSS_DAYBREAK2_TABLES"), os.environ.get("FDKSS_DAYBREAK2_JAPANESE_TABLES")),
            ("horizon", os.environ.get("FDKSS_HORIZON_TABLES"), Path(japanese_horizon).parent if japanese_horizon else None),
        )
        if not any(english and japanese for _, english, japanese in sources):
            self.skipTest("Set copied English and Japanese table folders for a Xipha title")
        labels = dict(zip("地水火風時空幻", ("earth", "water", "fire", "wind", "time", "space", "mirage"), strict=True))
        for game, english, japanese in sources:
            if not english or not japanese:
                continue
            with self.subTest(game=game):
                english, japanese = Path(english), Path(japanese)
                english_rows = packed_catalog(english / "t_item.tbl")
                japanese_rows = packed_catalog(japanese / "t_item.tbl")
                self.assertEqual({row[0]: row[-1] for row in english_rows}, {row[0]: row[-1] for row in japanese_rows})
                expected = {row[0]: labels[row[2][0]] for row in japanese_rows if row[2][1:3] == "属性"}
                catalog = horizon_quartz_catalog(english) if game == "horizon" else daybreak_catalog(english, game)
                self.assertEqual({row["item_id"]: row["affinity"] for row in catalog["quartz"]}, expected)
                rate = (english / "t_quartz_line.tbl").read_bytes()
                self.assertEqual(rate[8:72].partition(b"\0")[0], b"ElementSlotRate")
                offset, size, count = struct.unpack_from("<III", rate, 76)
                self.assertEqual((size, count, struct.unpack_from("<f", rate, offset)[0]), (4, 1, 2.0))
                self.assertEqual(xipha_slot_rate(english, game)["multiplier"], 2)
                for folder, wording in ((english, ("attribute exclusive slot", "multiplied by two")),
                                         (japanese, ("属性専用スロット", "２倍"))):
                    tips = (folder / "t_tips.tbl").read_bytes()
                    self.assertEqual(tips[8:72].partition(b"\0")[0], b"TipsTableData")
                    start, width, count = struct.unpack_from("<III", tips, 76)
                    help_offsets = [text_at for index in range(count)
                                    for tip, text_at in [struct.unpack_from("<Q8xQ", tips, start + index * width + 24)] if tip == 50]
                    text_at, = help_offsets
                    body = tips[text_at:tips.index(b"\0", text_at)].decode("utf-8")
                    self.assertTrue(all(phrase in body for phrase in wording))

    def test_line_codes_require_corroborating_item_text(self):
        def raw(primary, secondary):
            return (bytes(23) + bytes((primary, secondary)) + bytes(3)).hex()

        label = "Element Value: <C0><I42></C>x3/<C2>Weapon/Extra Line Only</C>"
        accepted = xipha_line_restriction(label, raw(1, 4))
        self.assertEqual(accepted["status"], "passed")
        self.assertEqual(accepted["allowed_lines"], ["weapon", "extra"])
        for first, second in ((2, 4), (1, 0), (0, 0), (5, 4)):
            with self.subTest(codes=(first, second)):
                self.assertEqual(xipha_line_restriction(label, raw(first, second))["status"], "unavailable")
        unrelated = "Element Value: <C0><I42></C>x3\nOnly affects Weapon Line."
        self.assertEqual(xipha_line_restriction(unrelated, raw(1, 4))["status"], "unavailable")
        self.assertEqual(xipha_line_restriction(unrelated, raw(0, 0))["allowed_lines"],
                         ["weapon", "shield", "drive", "extra"])
        japanese = "地属性【 属性値：<C0><I42></C>×3 】<C2>シールド･EXTRAライン専用"
        self.assertEqual(xipha_line_restriction(japanese, raw(2, 4), japanese=True)["allowed_lines"],
                         ["shield", "extra"])

    def test_pinned_line_restrictions_match_original_item_markers(self):
        sources = {"daybreak1": os.environ.get("FDKSS_DAYBREAK1_TABLES"),
                   "daybreak2": os.environ.get("FDKSS_DAYBREAK2_TABLES"),
                   "horizon": os.environ.get("FDKSS_HORIZON_TABLES")}
        if not any(sources.values()):
            self.skipTest("Set a copied item table folder to corroborate the serialized Quartz line restrictions")
        labels = {"Weapon/Extra Line Only": ["weapon", "extra"], "Shield/Extra Line Only": ["shield", "extra"],
                  "Drive/Extra Line Only": ["drive", "extra"]}
        codes = {"weapon": bytes((1, 4)), "shield": bytes((2, 4)), "drive": bytes((3, 4))}
        for game, path in sources.items():
            if not path:
                continue
            with self.subTest(game=game):
                folder = Path(path)
                catalog = horizon_quartz_catalog(folder) if game == "horizon" else daybreak_catalog(folder, game)
                projected = {row["item_id"]: row["line_restriction"] for row in catalog["quartz"]}
                counts = dict.fromkeys(labels, 0)
                for item, _name, description, *_, raw in packed_catalog(folder / "t_item.tbl"):
                    header = description.splitlines()[0]
                    marker = next((label for label in labels if label in header), None)
                    allowed = labels[marker] if marker else ["weapon", "shield", "drive", "extra"]
                    expected_codes = codes[allowed[0]] if marker else bytes(2)
                    self.assertEqual(bytes.fromhex(raw)[23:25], expected_codes)
                    self.assertEqual(projected[item]["serialized_codes"], list(expected_codes))
                    self.assertEqual(projected[item]["status"], "passed")
                    self.assertEqual(projected[item]["allowed_lines"], allowed)
                    if marker:
                        counts[marker] += 1
                self.assertEqual(counts, dict.fromkeys(labels, 14))

    def test_joins_by_id_in_quartz_order_and_preserves_packed_values(self):
        raw = fixture_table()
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "t_item.tbl"
            source.write_bytes(raw)
            with patch.dict(DAYBREAK_ITEM_TABLE_PINS, {game: hashlib.sha256(raw).hexdigest()
                                                    for game in DAYBREAK_ITEM_TABLE_PINS}):
                for game, schema in (("daybreak1", "KuroTools"), ("daybreak2", "FalcomSchema")):
                    with self.subTest(game=game):
                        result = daybreak_catalog(source.parent, game)
                        self.assertEqual(result["format"], "fdkss.daybreak-quartz-catalog")
                        self.assertEqual(result["sections"]["ItemTableData"]["schema"]["source"], schema)
                        self.assertEqual(result["sections"]["QuartzParam"]["schema"]["source"], "FalcomSchema")
                        self.assertEqual([q["item_id"] for q in result["quartz"]], [102, 17])
                        self.assertEqual(project(result), packed_catalog(source))
                        self.assertEqual(source.read_bytes(), raw)

    def test_refuses_wrong_table_and_ambiguous_or_missing_joins(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "t_item.tbl"
            source.write_bytes(fixture_table())
            with self.assertRaisesRegex(ValueError, "Unrecognized English item table"):
                daybreak_catalog(source.parent, "daybreak2")
            for table, problem in (
                (fixture_table(item_ids=(17, 17)), "Duplicate Daybreak item ID"),
                (fixture_table(quartz_ids=(17, 17)), "Duplicate or unmatched"),
                (fixture_table(quartz_ids=(111, 17)), "Duplicate or unmatched"),
                (fixture_table(duplicate_section=True), "one nonempty decoded QuartzParam"),
            ):
                with self.subTest(problem=problem):
                    source.write_bytes(table)
                    with patch.dict(DAYBREAK_ITEM_TABLE_PINS, {"daybreak2": hashlib.sha256(table).hexdigest()}):
                        with self.assertRaisesRegex(ValueError, problem):
                            daybreak_catalog(source.parent, "daybreak2")

    def test_pinned_tables_against_every_packed_record(self):
        directories = {game: os.environ.get(f"FDKSS_{game.upper()}_TABLES") for game in DAYBREAK_ITEM_TABLE_PINS}
        if not all(directories.values()):
            self.skipTest("Set FDKSS_DAYBREAK1_TABLES and FDKSS_DAYBREAK2_TABLES for pinned copied tables")
        for game, expected in (("daybreak1", 105), ("daybreak2", 126)):
            with self.subTest(game=game):
                folder = Path(directories[game])
                catalog = daybreak_catalog(folder, game)
                packed = packed_catalog(folder / "t_item.tbl")
                self.assertEqual(len(packed), expected)
                self.assertEqual(project(catalog), packed)

    def test_pinned_shard_tables_against_every_packed_record(self):
        directories = {game: os.environ.get(f"FDKSS_{game.upper()}_TABLES") for game in DAYBREAK_SHARD_TABLE_PINS}
        if not all(folder and (Path(folder) / "t_shard_skill.tbl").is_file() for folder in directories.values()):
            self.skipTest("Supply both copied t_shard_skill.tbl files through the Daybreak table directories")
        for game, directory in directories.items():
            with self.subTest(game=game):
                folder = Path(directory)
                shard_skills = daybreak_shard_skills(folder, game)
                self.assertEqual(shard_skills["schema"]["source"], "FalcomSchema")
                self.assertEqual(shard_skills["skills"], packed_shard_skills(folder / "t_shard_skill.tbl"))
                self.assertEqual(len(shard_skills["skills"]), 96)

    def test_reads_shard_skill_requirements_and_refuses_unknown_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            path = folder / "t_shard_skill.tbl"
            self.assertIsNone(daybreak_shard_skills(folder, "daybreak1"))
            raw = fixture_shard_table(144)
            path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "Unrecognized English Shard Skill table"):
                daybreak_shard_skills(folder, "daybreak1")
            with patch.dict(DAYBREAK_SHARD_TABLE_PINS, {game: hashlib.sha256(raw).hexdigest()
                                                     for game in DAYBREAK_SHARD_TABLE_PINS}):
                for game in DAYBREAK_SHARD_TABLE_PINS:
                    with self.subTest(game=game):
                        result = daybreak_shard_skills(folder, game)
                        self.assertEqual(result["schema"]["source"], "FalcomSchema")
                        self.assertEqual(result["skills"], packed_shard_skills(path))
            raw = fixture_shard_table(144, skill_ids=(101, 101))
            path.write_bytes(raw)
            with patch.dict(DAYBREAK_SHARD_TABLE_PINS, {"daybreak1": hashlib.sha256(raw).hexdigest()}):
                with self.assertRaisesRegex(ValueError, "Duplicate or unnamed"):
                    daybreak_shard_skills(folder, "daybreak1")

    def test_horizon_catalog_requires_the_pinned_same_game_read_only_layout(self):
        schemas, manifest = load_game_schemas("horizon")
        self.assertEqual(set(schemas), {"ShardSkillParam"})
        identity = schemas["ShardSkillParam"][0][1]
        self.assertEqual((identity["source"], identity["explicit_game"], identity["variant"]),
                         ("KuroTools", "Kai", "FALCOM_PS5"))
        raw = fixture_table()
        unsupported = decode(raw, schemas, "horizon", manifest)["headers"]
        self.assertTrue(all(row["status"] == "raw_unknown_schema" for row in unsupported))
        with self.assertRaisesRegex(ValueError, "read-only horizon profile"):
            edit(raw, schemas, "horizon", manifest, {})
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            path = folder / "t_shard_skill.tbl"
            with self.assertRaisesRegex(ValueError, "requires the copied English t_shard_skill"):
                horizon_shard_catalog(folder)
            path.write_bytes(fixture_shard_table(136))
            with self.assertRaisesRegex(ValueError, "Unrecognized English Shard Skill table"):
                horizon_shard_catalog(folder)
            with patch("quartz_catalog.HORIZON_SHARD_TABLE_PIN", hashlib.sha256(path.read_bytes()).hexdigest()):
                catalog = horizon_shard_catalog(folder)
            self.assertEqual(catalog["coverage"], {"shard_skill_requirements": "available", "quartz_items": "unavailable",
                                                  "slot_eligibility": "unavailable"})
            self.assertEqual(catalog["skills"], [{"skill_id": skill, **row} for skill, row in packed_shard_skills(path, 136).items()])
            self.assertEqual(catalog["schema"], {"name": "ShardSkillParam", **identity})
            path.write_bytes(fixture_shard_table(144))
            with patch("quartz_catalog.HORIZON_SHARD_TABLE_PIN", hashlib.sha256(path.read_bytes()).hexdigest()):
                with self.assertRaisesRegex(ValueError, "one nonempty decoded ShardSkillParam"):
                    horizon_shard_catalog(folder)

    def test_pinned_horizon_shard_table_against_every_packed_record(self):
        source = os.environ.get("FDKSS_HORIZON_TABLES")
        if not source:
            self.skipTest("Set FDKSS_HORIZON_TABLES to verify the copied Horizon English tables")
        folder = Path(source)
        expected = packed_shard_skills(folder / "t_shard_skill.tbl", 136)
        catalog = horizon_shard_catalog(folder)
        self.assertEqual(len(expected), 116)
        self.assertEqual(catalog["skills"], [{"skill_id": skill, **row} for skill, row in expected.items()])

    def test_horizon_catalog_keeps_stored_and_described_values_separate(self):
        raw = bytearray(fixture_table())
        item_start = struct.unpack_from("<I", raw, 8 + 68)[0]
        for index, first_amount in enumerate((20, 21)):
            offset = item_start + index * 248
            raw[offset + 24] = 22
            struct.pack_into("<Q", raw, offset + 224, len(raw))
            description = " ".join(f"<I{icon}><s22></C>x{amount}"
                                   for icon, amount in zip(range(42, 49), (first_amount, 30, 40, 50, 60, 70, 80)))
            raw.extend(f"Element Value: {description}\nQuartz text".encode() + b"\0")
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            path = folder / "t_item.tbl"
            path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "Unrecognized English item table for horizon"):
                horizon_quartz_catalog(folder)
            with patch("quartz_catalog.HORIZON_ITEM_TABLE_PIN", hashlib.sha256(raw).hexdigest()):
                report = horizon_quartz_catalog(folder)
            by_item = {row["item_id"]: row for row in report["quartz"]}
            self.assertEqual(by_item[17]["elemental_values_status"], "corroborated")
            self.assertEqual(by_item[102]["elemental_values_status"], "conflicting")
            self.assertEqual(by_item[102]["elemental_amount"]["earth"], 20)
            self.assertEqual(by_item[102]["described_elemental_amount"]["earth"], 21)

            japanese = bytearray(raw)
            for index in range(2):
                offset = item_start + index * 248
                struct.pack_into("<Q", japanese, offset + 224, len(japanese))
                icons = " ".join(f"<I{icon}><s24></C>\u00d7{amount}"
                                 for icon, amount in zip(range(42, 49), (20, 30, 40, 50, 60, 70, 80)))
                japanese.extend(f"\u5c5e\u6027\u5024\uff1a{icons}".encode() + b"\0")
            supplement = folder / "t_item-ja.tbl"
            supplement.write_bytes(japanese)
            with patch("quartz_catalog.HORIZON_ITEM_TABLE_PIN", hashlib.sha256(raw).hexdigest()):
                with self.assertRaisesRegex(ValueError, "Unrecognized Japanese item table for horizon"):
                    horizon_quartz_catalog(folder, supplement)
                with patch("quartz_catalog.HORIZON_JAPANESE_ITEM_TABLE_PIN", hashlib.sha256(japanese).hexdigest()):
                    paired = horizon_quartz_catalog(folder, supplement)
                first, second = sorted(paired["quartz"], key=lambda row: row["item_id"])
                self.assertEqual(first["elemental_corroboration"], ["en", "ja"])
                self.assertEqual(second["elemental_corroboration"], ["ja"])
                self.assertEqual(second["elemental_values_status"], "corroborated")
                self.assertEqual(second["described_elemental_amount"]["earth"], 21)
                self.assertEqual(second["japanese_described_elemental_amount"]["earth"], 20)
                quartz_start = struct.unpack_from("<I", japanese, 8 + 80 + 68)[0]
                japanese[quartz_start + 27] ^= 1
                supplement.write_bytes(japanese)
                with patch("quartz_catalog.HORIZON_JAPANESE_ITEM_TABLE_PIN", hashlib.sha256(japanese).hexdigest()):
                    with self.assertRaisesRegex(ValueError, "English and Japanese Horizon Quartz records differ"):
                        horizon_quartz_catalog(folder, supplement)

    def test_pinned_horizon_quartz_items_against_independent_packed_records(self):
        source = os.environ.get("FDKSS_HORIZON_TABLES")
        if not source:
            self.skipTest("Set FDKSS_HORIZON_TABLES to verify the copied Horizon English tables")
        folder = Path(source)
        expected = packed_catalog(folder / "t_item.tbl")
        report = horizon_quartz_catalog(folder)
        self.assertEqual(len(expected), 126)
        for packed, row in zip(expected, report["quartz"], strict=True):
            item_id, name, description, quartz_row, item_row, _, amounts, _, raw = packed
            self.assertEqual((row["item_id"], row["name"], row["description"], row["quartz_row"], row["item_row"],
                              tuple(row["elemental_amount"].values()), row["quartz_raw_hex"]),
                             (item_id, name, description, quartz_row, item_row, tuple(amounts), raw))
        qualified = [row for row in report["quartz"] if row["elemental_values_status"] == "corroborated"]
        self.assertEqual(len(qualified), 106)
        first = next(row for row in qualified if row["item_id"] == 3700)
        self.assertEqual((first["name"], first["elemental_amount"]["earth"]), ("Defense 1", 2))
        conflict = next(row for row in report["quartz"] if row["item_id"] == 3815)
        self.assertEqual((conflict["name"], conflict["elemental_values_status"], conflict["elemental_amount"]["water"],
                          conflict["described_elemental_amount"]["water"]), ("Sapphirl Gem", "conflicting", 8, 6))

    def test_pinned_japanese_horizon_table_corroborates_three_additional_quartz(self):
        source = os.environ.get("FDKSS_HORIZON_TABLES")
        japanese = os.environ.get("FDKSS_HORIZON_JAPANESE_ITEM_TABLE")
        if not source or not japanese:
            self.skipTest("Set FDKSS_HORIZON_TABLES and FDKSS_HORIZON_JAPANESE_ITEM_TABLE to verify the copied pair")
        folder, japanese = Path(source), Path(japanese)
        english_values = {row[0]: row[-1] for row in packed_catalog(folder / "t_item.tbl")}
        japanese_values = {row[0]: row[-1] for row in packed_catalog(japanese)}
        self.assertEqual(english_values, japanese_values)
        report = horizon_quartz_catalog(folder, japanese)
        self.assertEqual(len(report["quartz"]), 126)
        self.assertTrue(all(row["line_restriction"]["status"] == "passed" for row in report["quartz"]))
        restricted = [row["line_restriction"] for row in report["quartz"]
                      if row["line_restriction"]["serialized_codes"] != [0, 0]]
        self.assertEqual(len(restricted), 42)
        self.assertTrue(all(rule["japanese_description_marker"] for rule in restricted))
        self.assertEqual({row["item_id"] for row in report["quartz"] if row["elemental_corroboration"] == ["ja"]},
                         {3750, 3815, 4040})
        self.assertEqual(sum(row["elemental_corroboration"] == ["en", "ja"] for row in report["quartz"]), 106)
        unresolved = [row for row in report["quartz"] if not row["elemental_corroboration"]]
        self.assertEqual(len(unresolved), 17)
        self.assertTrue(all(row["elemental_values_status"] == "conflicting" for row in unresolved))
        self.assertEqual({row["item_id"] for row in unresolved
                          if row["described_elemental_amount"] != row["japanese_described_elemental_amount"]},
                         {4062})


if __name__ == "__main__":
    unittest.main()
