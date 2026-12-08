"""Loss, identity, replay, and publication boundaries with generated probe rows."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from combat_observations import DAYBREAK1, DAYBREAK2, HORIZON, JOURNAL, PLAYER_JOURNAL, SKY2, encode, export_timeline, player_sample_rows, record_trace, replay_trace, validate_membership
from combat_resource_summary import export_resource_summary
from combat_observations import NORDICS_JOURNAL, YSX, YSXPN, nordics_sample_rows


class RecordingTests(unittest.TestCase):
    def test_kyoto_player_journal_keeps_only_the_supported_integer_pair(self):
        from combat_observations import KYOTO

        def sample(sequence, **values):
            return dict(kind="sample", sequence=sequence, at_unix=42, **values)

        rows = [dict(kind="start", format=PLAYER_JOURNAL, version=1, build_sha256=KYOTO),
                sample(1, state="unavailable"),
                sample(2, state="present", scope=1, hp=84, max_hp=120),
                sample(3, state="present", scope=1, hp=80, max_hp=120),
                sample(4, state="transition"),
                sample(5, state="present", scope=2, hp=90, max_hp=120),
                dict(kind="stop", sequence=5)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            log = root/"field.log"

            def write(records):
                log.write_bytes(b"".join(b"[PlayerResourceJournal] " + encode(row) for row in records))

            write(rows)
            record_trace(log, root/"capture", "kyoto-field", player_samples=1)
            replay_trace(root/"capture", root/"replay")
            self.assertEqual((root/"replay").read_bytes(), b"".join(map(encode, rows)))
            export_timeline(root/"capture", root/"timeline")
            timeline = [json.loads(line) for line in (root/"timeline").read_bytes().splitlines()]
            self.assertEqual(timeline[0]["game"], "kyoto")
            self.assertEqual([row["values"] for row in timeline if row.get("kind")=="player_resource_sample"],
                             [None, dict(hp=84, max_hp=120), dict(hp=80, max_hp=120), None, dict(hp=90, max_hp=120)])
            export_resource_summary(root/"capture", root/"summary")
            report = json.loads((root/"summary").read_bytes())
            self.assertEqual(report["interrupted_samples"], 2)
            self.assertEqual([(row["resource"], row["subject"], row["comparisons"], row["decreased"])
                              for row in report["totals"]], [("hp", 1, 1, 4), ("hp", 2, 0, None)])
            for bad in (dict(rows[2], ep=0, max_ep=0), dict(rows[2], hp=84.0), dict(rows[2], max_hp=80)):
                write([*rows[:2], bad, *rows[3:]])
                with self.assertRaisesRegex(ValueError,"Invalid player resource"):
                    record_trace(log, root/"invalid", "kyoto-field", player_samples=1)
            write([dict(rows[0], build_sha256=SKY2), *rows[1:]])
            with self.assertRaisesRegex(ValueError,"Invalid player resource"):
                record_trace(log, root/"invalid", "sky-field", player_samples=1)

    def test_turn_battle_journal_keeps_separate_baselines_and_health_in_log_order(self):
        from combat_observations import HORIZON, SELECTED_HEALTH_JOURNAL, TURN_BATTLE_JOURNAL, export_session_timeline

        states = [dict(kind="start", format=TURN_BATTLE_JOURNAL, version=1, build_sha256=HORIZON),
                  dict(kind="sample", initial=True, value=dict(active=False, atomic=False)),
                  dict(kind="sample", initial=False, value=dict(active=True, atomic=False)),
                  dict(kind="gap", reason="changed during copy"),
                  dict(kind="sample", initial=True, value=None),
                  dict(kind="stop")]
        turns = [dict(row, sequence=i, at_unix=42) for i, row in enumerate(states, 1)]
        health = [dict(kind="start", format=SELECTED_HEALTH_JOURNAL, version=1,
                       build_sha256=HORIZON, encoding="i32-le"),
                  dict(kind="sample", sequence=1, at_unix=42, state="present", initial=True, scene_count=3,
                       stored_name_hex="6368617261", scene_kind="name", scene_hex="6436303130",
                       encoding="i32-le", hp_le="c7030000", max_hp_le="c7030000"),
                  dict(kind="stop", sequence=1)]
        attach = b"[FDKss] Attached; waiting for engine\n"

        def entries(mod, rows):
            return b"".join(b"[" + mod + b"] " + encode(row) for row in rows)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            log, recording = root/"runtime.log", root/"turn.jsonl"
            log.write_bytes(attach + entries(b"TurnBattleJournal", turns[:2]) +
                            entries(b"SelectedHealthJournal", health) + entries(b"TurnBattleJournal", turns[2:]))
            record_trace(log, recording, "horizon-field", turn_battle=1)
            replay_trace(recording, root/"replay")
            self.assertEqual((root/"replay").read_bytes(), b"".join(map(encode, turns)))
            export_timeline(recording, root/"turn-timeline")
            selection = {TURN_BATTLE_JOURNAL:1, SELECTED_HEALTH_JOURNAL:1}
            export_session_timeline(log, root/"joined", "horizon-field", selection)
            export_session_timeline(log, root/"again", "horizon-field", dict(reversed(tuple(selection.items()))))
            self.assertEqual((root/"joined").read_bytes(), (root/"again").read_bytes())
            _, *data, footer = map(json.loads, (root/"joined").read_bytes().splitlines())
            self.assertEqual(footer["records"], 9)
            self.assertEqual([row["log_line"] for row in data], list(range(2, 11)))
            self.assertEqual(data[3]["values"], dict(hp=967, max_hp=967))
            self.assertEqual([row["turn_battle"] for row in data if row["kind"]=="turn_battle_sample"],
                             [dict(active=False, atomic=False), dict(active=True, atomic=False), None])
            self.assertEqual(data[6]["kind"], "turn_battle_gap")
            self.assertTrue(data[7]["initial"])
            self.assertTrue(all(row[field] is None for row in data for field in ("encounter", "action", "source", "target")))
            for index, replacement in ((0, dict(turns[0], build_sha256=SKY2)),
                                       (1, dict(turns[1], value=dict(active=0, atomic=False))),
                                       (2, dict(turns[2], value=dict(active=True, atomic=False, roster_count=5))),
                                       (4, dict(turns[4], initial=False))):
                log.write_bytes(attach + entries(b"TurnBattleJournal", turns[:index] + [replacement] + turns[index+1:]))
                with self.assertRaises(ValueError):
                    record_trace(log, root/"invalid", "horizon-field", turn_battle=1)
                self.assertFalse((root/"invalid").exists())

    def test_each_daybreak_turn_battle_journal_preserves_its_build_and_transitions(self):
        from combat_observations import TURN_BATTLE_JOURNAL

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for game, build in (('daybreak1', DAYBREAK1), ('daybreak2', DAYBREAK2)):
                with self.subTest(game=game):
                    states = [dict(kind='start',format=TURN_BATTLE_JOURNAL,version=1,build_sha256=build),
                              dict(kind='sample',initial=True,value=dict(active=False,atomic=False)),
                              dict(kind='sample',initial=False,value=dict(active=True,atomic=False)),
                              dict(kind='sample',initial=False,value=dict(active=False,atomic=False)),
                              dict(kind='stop')]
                    rows = [dict(row, sequence=i, at_unix=42) for i,row in enumerate(states,1)]
                    log, sealed, replay = (root/f'{game}-{name}' for name in ('log','sealed','replay'))
                    log.write_bytes(b''.join(b'[TurnBattleJournal] '+encode(row) for row in rows))
                    record_trace(log,sealed,game,turn_battle=1)
                    replay_trace(sealed,replay)
                    self.assertEqual(json.loads(sealed.read_bytes().splitlines()[0])['game'],game)
                    self.assertEqual(replay.read_bytes(),b''.join(map(encode,rows)))

    def test_battle_activity_journal_seals_samples_and_interruptions(self):
        from combat_observations import ACTIVITY_JOURNAL, BATTLE_JOURNAL, SKY1, export_session_timeline

        idle = dict(active=False, roster_count=0, atomic=False)
        active = dict(active=True, roster_count=0, raw_flags=0x34, atomic=False)
        states = [
            dict(kind="start", format=ACTIVITY_JOURNAL, version=1, build_sha256=SKY2),
            dict(kind="sample", initial=True, value=idle),
            dict(kind="sample", initial=False, value=active),
            dict(kind="gap", reason="changing manager"),
            dict(kind="sample", initial=True, value=None),
            dict(kind="sample", initial=False, value=dict(active, roster_count=5)),
            dict(kind="stop"),
        ]
        rows = [dict(row, sequence=i, at_unix=42) for i, row in enumerate(states, 1)]
        def activity_log(records):
            return b"".join(b"[BattleActivityJournal] " + encode(row) for row in records)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            log, capture = root/"log", root/"capture"
            attach = b"[FDKss] Attached; waiting for engine\n"
            log.write_bytes(attach + activity_log(rows))
            record_trace(log, capture, "battle-read", battle_activity=1)
            replay_trace(capture, root/"replay")
            self.assertEqual((root/"replay").read_bytes(), b"".join(map(encode, rows)))
            export_timeline(capture, root/"timeline")
            export_timeline(capture, root/"again")
            self.assertEqual((root/"timeline").read_bytes(), (root/"again").read_bytes())
            header, *data, footer = map(json.loads, (root/"timeline").read_bytes().splitlines())
            self.assertEqual(header["adapter"], ACTIVITY_JOURNAL)
            self.assertEqual(footer["records"], 7)
            self.assertEqual([row["battle_activity"] for row in data if row["kind"] == "battle_activity_sample"],
                             [idle, active, None, dict(active, roster_count=5)])
            gap = data[3]
            self.assertEqual((gap["kind"], gap["reason"]), ("battle_activity_gap", "changing manager"))
            self.assertTrue(all(row[field] is None for row in data for field in ("encounter", "action", "source", "target")))

            roster = [dict(kind="start", format=BATTLE_JOURNAL, version=1, build_sha256=SKY2),
                      dict(kind="sample", sequence=1, state="empty", at_unix=42, records=[]),
                      dict(kind="stop", sequence=1)]
            merged = attach + activity_log(rows[:2]) + b"".join(b"[BattleRosterJournal] "+encode(r) for r in roster) + activity_log(rows[2:])
            log.write_bytes(merged)
            export_session_timeline(log, root/"session", "battle-read", {BATTLE_JOURNAL:1, ACTIVITY_JOURNAL:1})
            session = [json.loads(line) for line in (root/"session").read_bytes().splitlines()]
            self.assertEqual([row["log_line"] for row in session[1:-1]], list(range(2,12)))
            self.assertEqual(session[4]["kind"], "battle_roster_sample")

            invalid = [
                (0, dict(rows[0], build_sha256=YSX)),
                (1, dict(rows[1], value=dict(idle, raw_flags=0))),
                (2, dict(rows[2], value=dict(active, raw_flags=True))),
                (3, dict(rows[3], reason="")),
                (4, dict(rows[4], initial=False)),
                (5, dict(rows[5], sequence=50)),
            ]
            for index, replacement in invalid:
                log.write_bytes(attach + activity_log(rows[:index] + [replacement] + rows[index+1:]))
                with self.assertRaises(ValueError):
                    record_trace(log, root/"invalid", "test", battle_activity=1)
                self.assertFalse((root/"invalid").exists())
            log.write_bytes(attach + activity_log(rows[:3]) + attach + activity_log(rows[3:]))
            with self.assertRaisesRegex(ValueError,"crosses an FDKss attachment"):
                record_trace(log, root/"invalid", "test", battle_activity=1)
            self.assertFalse((root/"invalid").exists())
            log.write_bytes(attach + activity_log([dict(rows[0], build_sha256=SKY1), *rows[1:]]))
            record_trace(log, root/"sky1", "test", battle_activity=1)
            self.assertEqual(json.loads((root/"sky1").read_bytes().splitlines()[0])["game"], "sky1")

    def test_only_anchored_original_probe_activity_is_projected(self):
        import struct
        base, root = 0x140000000, 0x310000000
        data = bytearray(128)
        struct.pack_into("<I", data, 0xc, 0x34)
        data[0x50] = 1
        raw = dict(kind="hit", at="observed", name="BattleModeWrite", rva="0xc4aa4", rip=hex(base+0xc4aa4),
                   pointer_root_slot=hex(base+0xc5d768), pointer_root_at_arm=hex(root), pointer_root_now=hex(root),
                   address=hex(root+0x2d30), pointer_offset="0x2d30", mode_root_2ce0_ptr=hex(root+0x2ce0),
                   mode_roster_ptr=hex(root+0x2218), mode_roster_count_raw=6, mode_roster_truncated=False,
                   mode_root_2ce0_raw=data.hex(), before=1, after=1, low_byte_after=1)
        negative=[dict(raw, rva="0x1234"), dict(raw, before=0), dict(raw, mode_roster_ptr=hex(root+8)),
                  dict(raw, mode_root_2ce0_raw=data[:127].hex()), dict(raw, mode_roster_count_raw=71)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            trace = root/"trace"
            trace.write_bytes(b"".join(map(encode, [dict(kind="executable", at="start", sha256=SKY2), raw, *negative])))
            record_trace(trace, root/"capture", "original-replay")
            export_timeline(root/"capture", root/"timeline", probe_activity=True)
            record = [json.loads(line) for line in (root/"timeline").read_bytes().splitlines()]
            self.assertEqual(record[2]["kind"], "probe_observation")
            self.assertEqual(record[2]["battle_activity"], dict(active=True, roster_count=6, atomic=False, raw_flags=0x34))
            self.assertEqual(record[2]["raw"], raw)
            self.assertIsNone(record[2]["encounter"])
            self.assertTrue(all("battle_activity" not in row for row in record[3:]))

    def test_overlapping_journals_keep_global_order_and_each_loss_interval(self):
        import hashlib
        from combat_observations import BATTLE_JOURNAL, SKY1, export_session_timeline
        def entry(mod, **row):
            return f"[{mod}] ".encode() + encode(row)
        battle = lambda **row: entry("BattleRosterJournal", **row)
        resource = lambda **row: entry("ResourceJournal", **row)
        start = dict(kind="start", version=1, build_sha256=SKY2)
        left = resource(**start, format=JOURNAL)
        right = battle(**start, format=BATTLE_JOURNAL)
        sample = battle(kind="sample", sequence=1, state="empty", at_unix=42, records=[])
        gap = resource(kind="gap", after_sequence=0, count=4)
        end_left = resource(kind="stop", sequence=4)
        end_right = battle(kind="stop", sequence=1)
        attach = b"[FDKss] Attached; waiting for engine\n"
        selection = {JOURNAL:2, BATTLE_JOURNAL:1}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log, out = root/"log", root/"timeline"
            prefix = b"\xef\xbb\xbf" + attach + left + resource(kind="stop", sequence=0)
            data = prefix + left + right + sample + b"unrelated\n" + gap + end_right + end_left
            log.write_bytes(data)
            export_session_timeline(log, out, "shared", selection)
            packets = out.read_bytes().splitlines(keepends=True)
            head, *rows, footer = map(json.loads, packets)
            self.assertEqual(head["log_sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual([r["log_line"] for r in rows], [4,5,6,8,9,10])
            self.assertEqual([r["journal_ordinal"] for r in rows], [1,1,2,2,3,3])
            self.assertEqual([r["sequence"] for r in rows], list(range(1,7)))
            self.assertEqual((rows[2]["kind"], rows[3]["missed"]), ("battle_roster_sample",4))
            self.assertTrue(all(r["encounter"] is None and r["action"] is None for r in rows))
            self.assertEqual(footer, dict(records=6, sha256=hashlib.sha256(b"".join(packets[:-1])).hexdigest()))
            export_session_timeline(log, root/"again", "shared", dict(reversed(list(selection.items()))))
            self.assertEqual(out.read_bytes(), (root/"again").read_bytes())
            for bad in (left+gap+end_left+right+sample+end_right,
                        left+right+attach+sample+gap+end_right+end_left,
                        left+right.replace(SKY2.encode(),SKY1.encode())+sample+gap+end_right+end_left,
                        left+right+gap+end_right+end_left, left+right+sample+gap+end_right):
                log.write_bytes(prefix+bad)
                with self.assertRaises(ValueError):
                    export_session_timeline(log, root/"bad", "shared", selection)
                self.assertFalse((root/"bad").exists())

    def test_condition_probe_requires_complete_copy_at_original_site(self):
        from combat_observations import probe_condition_array
        first = "1B000000" + "AB"*68
        second = first[:-2] + "11"
        hit = dict(kind="hit", name="ConditionInsertReturnSite", rva="0x7fd63",
                   condition_vector_count_raw=2, condition_vector_limit=16,
                   condition_vector_requested_records=2, condition_vector_invalid=False,
                   condition_vector_truncated=False, condition_vector_raw=first+second)
        self.assertEqual(probe_condition_array(hit), dict(state="populated", records=[
            dict(index=i, raw_key=27, raw_hex=s.lower()) for i,s in enumerate((first,second))]))
        for changes in (dict(condition_vector_raw=first), dict(condition_vector_raw="z"*288),
                        dict(condition_vector_truncated=True), dict(condition_vector_invalid=True),
                        dict(condition_vector_requested_records=1), dict(condition_vector_count_raw=True)):
            self.assertEqual(probe_condition_array(dict(hit, **changes)), dict(state="incomplete",records=None))
        for changes in (dict(name=[]), dict(rva=None), dict(name="unknown"), dict(kind="other")):
            self.assertIsNone(probe_condition_array(dict(hit, **changes)))
        empty = dict(hit, condition_vector_count_raw=0, condition_vector_requested_records=0)
        del empty["condition_vector_raw"]
        self.assertEqual(probe_condition_array(empty), dict(state="empty",records=[]))

    def test_character_condition_journal_roundtrip(self):
        from combat_observations import SKY1, CONDITION_JOURNAL
        raw = "ab"*72
        def sample(seq, state, **kwargs):
            return dict(kind="sample", sequence=seq, at_unix=100, state=state, **kwargs)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def write(rows):
                (root/"runtime").write_bytes(b"".join(b"[ConditionJournal] "+encode(r) for r in rows))
            for build in (SKY1, SKY2):
                header = dict(kind="start", format=CONDITION_JOURNAL, build_sha256=build,
                              version=1, selection="selected_actor")
                rows = [header, sample(1,"empty",records=[]), sample(2,"unavailable"),
                        sample(3,"populated",records=[raw,raw]), sample(4,"read_failed"),
                        dict(kind="stop",sequence=4)]
                write(rows)
                record_trace(root/"runtime",root/build,"selected",character_conditions=1)
                replay_trace(root/build,root/(build+".replay"))
                self.assertEqual(list(map(json.loads,(root/(build+".replay")).read_bytes().splitlines())),rows)
                export_timeline(root/build,root/(build+".timeline"))
                timeline=list(map(json.loads,(root/(build+".timeline")).read_bytes().splitlines()))
                self.assertEqual([r["conditions"]["records"] for r in timeline[2:4]],[[],None])
                self.assertEqual([r["index"] for r in timeline[4]["conditions"]["records"]],[0,1])
                if build == SKY2:
                    counters = root/"counters"
                    export_timeline(root/build,counters,condition_counters=True)
                    enriched = list(map(json.loads,counters.read_bytes().splitlines()))
                    expected = int.from_bytes(bytes.fromhex("ab"*4),"little",signed=True)
                    self.assertEqual([r["remaining_counter"] for r in enriched[4]["conditions"]["records"]],
                                     [expected,expected])
                else:
                    with self.assertRaises(ValueError):
                        export_timeline(root/build,root/"bad",condition_counters=True)
                with self.assertRaises(ValueError):
                    export_timeline(root/build,root/"bad",condition_arrays=True)
            for bad in (sample(1,"populated",records=[raw]*129),sample(1,"empty",records=[raw]),
                        sample(1,"unavailable",records=[]),sample(1,"populated",records=[raw[:-2]])):
                write([header,bad,dict(kind="stop",sequence=1)])
                with self.assertRaises(ValueError):
                    record_trace(root/"runtime",root/"bad","invalid",character_conditions=1)
            write([header,sample(1,"read_failed"),sample(2,"empty",records=[]),dict(kind="stop",sequence=2)])
            with self.assertRaises(ValueError):
                record_trace(root/"runtime",root/"bad","invalid",character_conditions=1)
            self.assertFalse((root/"bad").exists())

    def test_battle_roster_windows(self):
        from combat_observations import BATTLE_JOURNAL, SKY1, battle_sample_rows
        for build in (SKY1, SKY2):
            header = dict(kind="start", version=1, format=BATTLE_JOURNAL, build_sha256=build)
            words = [0xffffffff, 3, 0, 9, 10, 10, 70, 200]
            states = [("populated", [words]*70), ("empty", []), ("read_failed", None),
                      ("unavailable", None), ("populated", [words])]
            rows = [header]
            for seq, (state, records) in enumerate(states, 1):
                row = dict(kind="sample", sequence=seq, at_unix=20+seq, state=state)
                if records is not None:
                    row["records"] = records
                rows.append(row)
            rows.append(dict(kind="stop", sequence=len(states)))
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root/"log").write_bytes(b"".join(b"[BattleRosterJournal] "+encode(row) for row in rows))
                record_trace(root/"log", root/"sealed", "roster", battle_roster=1)
                replay_trace(root/"sealed", root/"raw")
                self.assertEqual((root/"raw").read_bytes(), b"".join(map(encode, rows)))
                export_timeline(root/"sealed", root/"timeline")
                normalized = list(map(json.loads, (root/"timeline").read_bytes().splitlines()))[2:-2]
                self.assertEqual([s["state"] for s in normalized], [s for s,_ in states])
                self.assertEqual(normalized[0]["records"][-1]["index"], 69)
                self.assertEqual(normalized[1]["records"], [])
                self.assertIsNone(normalized[2]["records"])
                self.assertTrue(all(r["target"] is None and r["encounter"] is None for r in normalized))
                if build == SKY1:
                    with self.assertRaisesRegex(ValueError, "Sky2"):
                        export_timeline(root/"sealed", root/"labels", party_labels=True)
                    self.assertFalse((root/"labels").exists())
                else:
                    export_timeline(root/"sealed", root/"labels", party_labels=True)
                    labeled = list(map(json.loads, (root/"labels").read_bytes().splitlines()))
                    self.assertIn("party_label_evidence", labeled[0])
                    self.assertIsNone(labeled[2]["records"][-1]["party_label"])
            for invalid in ([words]*71, [], [words[:7]], [[0,0,5,4,0,0,0,0]], [[True]+words[1:]]):
                with self.assertRaises(ValueError):
                    list(battle_sample_rows(iter([header, dict(rows[1],records=invalid), *rows[2:]]), build))

    def test_nordics_health_builds_float_words_and_gaps(self):
        for build in (YSX, YSXPN):
            start = dict(kind="start", format=NORDICS_JOURNAL, version=1, build_sha256=build)
            first = dict(kind="sample", state="present", sequence=1, at_unix=42, hp_le="00000080",
                         max_hp_le="00001d43", stored_name_hex="ff41", stored_name_hash=0xffffffff,
                         scene_count=2, scene_kind="path", scene_hex="5c22")
            gap = dict(kind="sample", state="interrupted", sequence=2, at_unix=42)
            absent = dict(gap, sequence=3, state="absent")
            stop = dict(kind="stop", sequence=3)
            rows = [start, first, gap, absent, stop]
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                log, recording, replay, timeline = [root/n for n in ("log","recording","replay","timeline")]
                log.write_bytes(b"".join(b"[NordicsHealthJournal] "+encode(row) for row in rows))
                record_trace(log, recording, "field", nordics_health=1)
                replay_trace(recording, replay)
                self.assertEqual(replay.read_bytes(), b"".join(map(encode, rows)))
                export_timeline(recording, timeline)
                events = list(map(json.loads, timeline.read_bytes().splitlines()))[2:-2]
                self.assertEqual(events[0]["values"]["max_hp"], 157)
                self.assertEqual(str(events[0]["values"]["hp"]), "-0.0")
                self.assertIsNone(events[0]["target"])
                self.assertIsNone(events[1]["values"])
                log.write_bytes(log.read_bytes().replace(build.encode(), SKY2.encode()))
                with self.assertRaises(ValueError):
                    record_trace(log, root/"invalid", "field", nordics_health=1)
            for change in (dict(hp_le="0000807f"), dict(hp_le="000080bf"), dict(scene_hex="00"),
                           dict(stored_name_hex="4100"), dict(stored_name_hash=True), dict(character_id=1),
                           dict(party_row=0,character_id=True), dict(party_row=3,character_id=2)):
                with self.assertRaises(ValueError):
                    list(nordics_sample_rows(iter([start,dict(first,**change),gap,absent,stop]),build))
            with self.assertRaises(ValueError):
                list(nordics_sample_rows(iter([start,first,dict(gap,hp_le="00000000"),absent,stop]),build))

    def test_selected_health_records_exact_words_and_interrupted_baselines(self):
        from combat_observations import DAYBREAK1, DAYBREAK2, HORIZON, SELECTED_HEALTH_JOURNAL, selected_health_rows

        for build, encoding in ((HORIZON,"i32-le"),(DAYBREAK1,"i32-le"),(DAYBREAK2,"i32-le"),(YSX,"f32-le"),(YSXPN,"f32-le")):
            with self.subTest(build=build), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                log,recording,replay,timeline = [root/n for n in ("log","recording","replay","timeline")]
                start = dict(kind="start",format=SELECTED_HEALTH_JOURNAL,version=1,build_sha256=build,encoding=encoding)
                first = dict(kind="sample",state="present",sequence=1,at_unix=40,initial=True,encoding=encoding,
                             stored_name_hex="ff41",scene_kind="name",scene_hex="6436303130",scene_count=2,
                             hp_le="01000001",max_hp_le="03000001")
                if encoding == "f32-le":
                    first.update(stored_name_hash=0xffffffff,hp_le="00000080",max_hp_le="00001d43")
                gap = dict(kind="sample",state="interrupted",sequence=2,at_unix=41)
                absent = dict(gap,state="absent",sequence=3,initial=True)
                stop = dict(kind="stop",sequence=3)
                rows = [start,first,gap,absent,stop]
                log.write_bytes(b"".join(b"[SelectedHealthJournal] "+encode(row) for row in rows))
                record_trace(log,recording,"field",selected_health=1)
                replay_trace(recording,replay)
                self.assertEqual(replay.read_bytes(),b"".join(map(encode,rows)))
                export_timeline(recording,timeline)
                exported = list(map(json.loads,timeline.read_bytes().splitlines()))
                sample,interrupted,missing = exported[2:5]
                self.assertEqual(sample["kind"],"selected_health_sample")
                self.assertEqual(sample["raw"],first)
                for field in ("encounter","source","target","action"):
                    self.assertIsNone(sample[field])
                if encoding == "i32-le":
                    self.assertEqual(sample["values"],dict(hp=16777217,max_hp=16777219))
                    self.assertIs(type(sample["values"]["hp"]),int)
                else:
                    self.assertEqual(str(sample["values"]["hp"]),"-0.0")
                    self.assertEqual(sample["values"]["max_hp"],157)
                self.assertIsNone(interrupted["initial"])
                self.assertIsNone(interrupted["values"])
                self.assertTrue(missing["initial"])
                self.assertEqual(missing["state"],"absent")
                opposite = "f32-le" if encoding == "i32-le" else "i32-le"
                for bad in ([dict(start,encoding=opposite),*rows[1:]],
                            [start,dict(first,encoding=opposite),*rows[2:]],
                            [start,dict(first,hp_le="ffffffff"),*rows[2:]],
                            [start,first,dict(gap,hp_le="00000000"),absent,stop],
                            [start,first,gap,dict(absent,initial=False),stop]):
                    with self.assertRaises(ValueError):
                        list(selected_health_rows(iter(bad),build))

    def test_roster_ownership_and_bounds(self):
        base = dict(roster_state="unique", roster_count=2, roster_matches=1, roster_index=1, post_copy_failed=False)
        validate_membership(base)
        validate_membership(dict(base, roster_state="ambiguous", roster_matches=2, roster_index=None))
        validate_membership(dict(base, roster_state="unlisted", roster_matches=0, roster_index=None))
        validate_membership(dict(base, roster_state="unavailable", roster_matches=None, roster_index=None,
                                 roster_count=None, post_copy_failed=True))
        for override in (dict(roster_index=2), dict(roster_index=True), dict(roster_matches=2),
                         dict(roster_state="absent"), dict(post_copy_failed=True), dict(roster_count=71)):
            with self.assertRaises(ValueError):
                validate_membership(dict(base, **override))

    def test_roundtrip_and_refusals(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, log, output = (root / name for name in ("probe", "log", "output"))
            records = [dict(kind="executable", at="T0", sha256=SKY2),
                       dict(kind="hit", at="T1", source=None, before=12, after=7),
                       dict(kind="gap", at="T2", count=3)]
            source.write_bytes(b"".join(map(encode, records)))
            record_trace(source, log, "sample")
            self.assertEqual(json.loads(log.read_bytes().splitlines()[0])["trace_name"], source.name)
            replay_trace(log, output)
            self.assertEqual(source.read_bytes(), output.read_bytes())
            original = log.read_bytes().splitlines(keepends=True)
            for invalid in (original[:-1], original[:2]+original[3:], original+[original[-1]],
                            [line.replace(b'"after":7', b'"after":8') for line in original]):
                log.write_bytes(b"".join(invalid))
                with self.assertRaises(ValueError):
                    replay_trace(log, root / "invalid")
                self.assertFalse((root / "invalid").exists())
            log.write_bytes(b"".join(original))
            with self.assertRaises(FileExistsError):
                replay_trace(log, output)
            source.write_bytes(encode(dict(kind="executable", at="T0", sha256="unknown")))
            with self.assertRaises(ValueError):
                record_trace(source, root / "invalid", "sample")
            self.assertFalse((root / "invalid").exists())

if __name__ == "__main__":
    unittest.main()
