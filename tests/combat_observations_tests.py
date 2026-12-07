"""Loss, identity, replay, and publication boundaries with generated probe rows."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from combat_observations import DAYBREAK1, DAYBREAK2, HORIZON, JOURNAL, PLAYER_JOURNAL, SKY2, encode, export_timeline, player_sample_rows, record_trace, replay_trace, validate_membership
from combat_resource_summary import export_resource_summary
from details_resource_replay import export_details_messages, export_details_replay
from combat_observations import NORDICS_JOURNAL, YSX, YSXPN, nordics_sample_rows


class RecordingTests(unittest.TestCase):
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

    def test_details_action_projection_requires_matching_source_ledger_and_recording(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            trace, ledger, recording=(root/name for name in ("raw","ledger","recording"))
            raws=[dict(kind="executable",at="t0",sha256=SKY2),dict(kind="hit",at="t1",name="Action",value=1)]
            trace.write_bytes(b"".join(encode(row) for row in raws))
            record_trace(trace,recording,"test")
            ids=["batch:record:1","batch:record:2"]
            events=[dict(observationId=i,observedAt=r["at"],rawHook=r.get("name"),actionCandidateId=None)
                    for i,r in zip(ids,raws)]
            events[1]["actionCandidateId"]="candidate"
            action=dict(actionCandidateId="candidate",observationId=ids[1],stageObservationIds=[ids[1]],
                        effectObservationIds=[],executionConfirmed=False,isCritical=None)
            meta=dict(origin="RawResearchLedger",schemaVersion=1,batchId="batch",completeActionStream=False,
                      captureDetached=False,traceSha256=hashlib.sha256(trace.read_bytes()).hexdigest(),
                      traceCommittedLength=trace.stat().st_size,
                      observations=[dict(observationId=i,raw=r) for i,r in zip(ids,raws)],
                      actionTimeline=dict(origin="ResearchActionTimeline",schemaVersion=1,completeActionStream=False,
                                          timeline=events,coverageGaps=["partial"],actionCandidates=[action]))
            def project(source,output):
                ledger.write_bytes(encode(meta))
                export_timeline(source,output,details_actions=(trace,ledger))
            project(recording,root/"timeline")
            head,first,second,_=map(json.loads,(root/"timeline").read_bytes().splitlines())
            self.assertEqual(head["details_actions"]["coverage_gaps"],["partial"])
            self.assertEqual(first["details"],dict(event=events[0]))
            self.assertEqual(second["details"],dict(event=events[1],action_candidates=[action]))
            self.assertIsNone(second["action"])
            replay_trace(recording,root/"replay")
            self.assertEqual(trace.read_bytes(),(root/"replay").read_bytes())
            bad=root/"partial"
            for target,key,replacement in [(meta,"traceSha256","0"*64),(meta,"traceCommittedLength",0),
                    (action,"stageObservationIds",["batch:record:3"]),(events[1],"actionCandidateId","other"),
                    (events[0],"observedAt","wrong"),(meta["observations"][0],"observationId",ids[1])]:
                old=target[key]
                target[key]=replacement
                with self.assertRaises(ValueError):project(recording,bad)
                self.assertFalse(bad.exists())
                target[key]=old
            # True and integer 1 are distinct evidence even though Python compares them equal.
            altered=root/"other-raw"
            altered.write_bytes(encode(raws[0])+encode(dict(raws[1],value=True)))
            record_trace(altered,root/"other-recording","test")
            with self.assertRaises(ValueError):project(root/"other-recording",bad)
            self.assertFalse(bad.exists())
            altered.write_bytes(encode(raws[0]))
            record_trace(altered,root/"short-recording","test")
            with self.assertRaises(ValueError):project(root/"short-recording",bad)
            self.assertFalse(bad.exists())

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

    def test_nordics_party_journal_scopes(self):
        import struct
        from combat_observations import NORDICS_PARTY_JOURNAL
        def word(n): return struct.pack("<f", n).hex()
        def sample(number, member, hp, scene="61"):
            return dict(kind="sample", sequence=number, at_unix=20, member_id=member, character_id=member,
                        party_row=member-1, controlled=member==1, state="present", scene_kind="path", scene_hex=scene,
                        stored_name_hex="41", stored_name_hash=1, scene_count=1, hp_le=word(hp), max_hp_le=word(200))
        for build in (YSX, YSXPN):
            header = dict(kind="start", version=1, format=NORDICS_PARTY_JOURNAL, build_sha256=build)
            rows = [header, sample(1,1,100), sample(2,2,50), sample(3,2,48.5), sample(4,1,102),
                    dict(kind="sample",sequence=5,at_unix=20,member_id=2,state="interrupted"),
                    sample(6,2,40), sample(7,1,100,"62"), sample(8,2,38,"61"), dict(kind="stop",sequence=8)]
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root/"log").write_bytes(b"".join(b"[NordicsParty] "+encode(row) for row in rows))
                record_trace(root/"log",root/"record","party",nordics_party=1)
                replay_trace(root/"record",root/"raw")
                self.assertEqual((root/"raw").read_bytes(),b"".join(map(encode,rows)))
                export_timeline(root/"record", root/"timeline")
                samples = list(map(json.loads,(root/"timeline").read_bytes().splitlines()))[2:-2]
                changes = [(r["member_id"],r["sampled_change"]) for r in samples if r["sampled_change"]]
                self.assertEqual(changes,[(2,dict(from_sample=2,hp_delta=-1.5,max_hp_delta=0.0)),
                                          (1,dict(from_sample=1,hp_delta=2.0,max_hp_delta=0.0))])
                self.assertTrue(all(r["action"] is None and r["source"] is None for r in samples))
                export_resource_summary(root/"record", root/"summary")
                summary = json.loads((root/"summary").read_bytes())
                self.assertEqual(summary["recording"], json.loads((root/"record").read_bytes().splitlines()[-1]))
                self.assertEqual(summary["interrupted_samples"], 1)
                self.assertEqual([(r["subject"],r["baselines"],r["comparisons"],r["increased"],r["decreased"])
                                  for r in summary["totals"]], [(1,2,1,2,0),(2,3,1,0,1.5)])
                export_details_replay(root/"record", root/"details.json")
                [window] = json.loads((root/"details.json").read_bytes())
                self.assertEqual(window["observationIdentity"]["executableSha256"], build)
                self.assertEqual(window["outcome"], "Unknown")
                self.assertFalse(window["isComplete"])
                self.assertIn("Observed changes without exact integer endpoints: 1.", window["issues"])
                self.assertIn("Unavailable or interrupted observations: 1.", window["issues"])
                [change] = window["events"]
                self.assertEqual((change["sequence"], change["targetId"], change["resource"]), (4, "party-member-1", "HP"))
                self.assertEqual((change["resourceBefore"], change["resourceObservedAfter"]), (100, 102))
                self.assertEqual((change["resourceMaximum"], change["resourceMaximumAfter"]), (200, 200))
                self.assertIsNone(change["actionId"])
                self.assertIsNone(change["sourceId"])
                self.assertIsNone(change["effectiveAmount"])
                with self.assertRaisesRegex(ValueError, "fixture messages require"):
                    export_details_messages(root/"record", root/"messages")
                self.assertFalse((root/"messages").exists())

                regressed = [*rows[:4], dict(rows[4], at_unix=19), *rows[5:]]
                (root/"log").write_bytes(b"".join(b"[NordicsParty] " + encode(row) for row in regressed))
                record_trace(root/"log", root/"regressed", "party-clock", nordics_party=1)
                with self.assertRaisesRegex(ValueError, "timestamp regressed"):
                    export_details_replay(root/"regressed", root/"refused.json")
                self.assertFalse((root/"refused.json").exists())
            for bad in (dict(rows[1],member_id=2),dict(rows[1],controlled=1),dict(rows[5],controlled=False)):
                with self.assertRaises(ValueError):
                    list(nordics_sample_rows(iter([header,dict(bad,sequence=1),dict(kind="stop",sequence=1)]),
                                             build,NORDICS_PARTY_JOURNAL))

    def test_live_player_cursor(self):
        from details_live_resources import consume
        epoch = "a"*32
        def sample(seq, cp, scope=3):
            return dict(kind="sample", sequence=seq, at_unix=seq, state="present", scope=scope,
                        hp=10,max_hp=10,ep=5,max_ep=5,cp=cp,max_cp=200)
        opened = dict(version=1, epoch=epoch, build=SKY2, sequence=1, last=sample(1,200))
        def page(after, latest, missed, rows):
            return dict(version=1, epoch=epoch, after=after, latest=latest, missed=missed, samples=rows)
        rows = [sample(n,100) for n in range(4,68)]
        rows[1] = sample(5,99)
        rows[2] = dict(kind="sample",sequence=6,at_unix=6,state="transition")
        rows[3:] = [sample(n,200,4) for n in range(7,68)]
        pages = iter([opened,page(1,67,2,rows[:24]),page(27,67,0,rows[24:48]),page(51,67,0,rows[48:])])
        packets = []
        result = consume(lambda _: next(pages),lambda: None,packets.append,"test",duration=0)
        self.assertEqual((result["missed"],result["last_sequence"],result["windows"]),(2,67,3))
        self.assertEqual(packets[0]["message"]["origin"],"Game")
        effects = [p["message"]["effect"] for p in packets if p["type"]=="effect"]
        self.assertEqual([(e["resourceBefore"],e["resourceObservedAfter"]) for e in effects],[(100,99)])
        self.assertEqual([p["message"]["reason"] for p in packets if p["type"]=="gap"],
                         ["Missing player samples 2 through 3.","Player resource sample 6: transition."])
        for invalid in (dict(epoch="b"*32),dict(after=True),dict(samples=[sample(2,199),sample(4,200)])):
            pages = iter([opened,page(1,3,0,[sample(2,199),sample(3,200)]) | invalid])
            packets.clear()
            with self.assertRaises(ValueError):
                consume(lambda _: next(pages),lambda: None,packets.append,"test",duration=0)
            self.assertEqual([p["type"] for p in packets],["hello","observation-start"])

    def test_live_setter_cursor(self):
        from details_live_resources import consume_setters
        epoch = "c" * 32
        counters = dict.fromkeys(("inactive", "foreign", "nested", "native", "unselected", "contract", "unreadable", "invalid"), 0)
        coverage = dict(hooked=True, owner_thread=555, calls=3, observed=1, copy_errors=0, bypassed=counters)
        opened = dict(version=1, epoch=epoch, build=SKY2, sequence=3, at_unix=10, coverage=coverage)
        def page(after, latest, missed, rows):
            return dict(version=1, epoch=epoch, after=after, latest=latest, missed=missed, entries=rows)
        def row(i):
            return dict(kind="resource", sequence=i, at_unix=10, resource="cp", operation="add",
                        request=-5, before=3, maximum=200, after=0, after_maximum=200,
                        post_copy_failed=False, level=1, status_word=2)
        # Stop at the first page's captured tail. Another burst evicts part of the pending range.
        rows = [row(i) for i in range(6,14)]
        rows[-1].update(after=None, after_maximum=None, post_copy_failed=True)
        final = dict(coverage, calls=270, observed=267, copy_errors=1)
        pages = iter([opened, page(3,133,2,rows), page(13,265,124,[row(i) for i in range(138,146)]), final])
        packets = []
        result = consume_setters(lambda _: next(pages), lambda: None, packets.append, "setter", duration=0)
        self.assertEqual((result["last_sequence"],result["missed"],result["events"]), (133,122,8))
        self.assertEqual(result["hook_after"],final)
        effects = [p["message"]["effect"] for p in packets if p["type"] == "effect"]
        self.assertEqual([e["sequence"] for e in effects], list(range(6,14)))
        self.assertIsNone(effects[-1]["resourceObservedAfter"])
        self.assertTrue(all(e["sourceId"] is None and e["effectiveAmount"] is None for e in effects))
        self.assertEqual(packets[-2]["message"]["reason"], "Missing setter observations 14 through 133 (120 total).")
        self.assertEqual(packets[-1]["type"], "observation-stop")
        for invalid in (dict(epoch="d"*32), dict(entries=[row(4),dict(row(5),request=True)])):
            pages = iter([opened, page(3,5,0,[row(4),row(5)]) | invalid])
            packets.clear()
            with self.assertRaises(ValueError):
                consume_setters(lambda _: next(pages),lambda: None,packets.append,"test",duration=0)
            self.assertEqual([p["type"] for p in packets], ["hello","observation-start"])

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

    def test_sky1_resource_window_identity_and_effects(self):
        from combat_observations import SKY1
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            player = dict(kind="sample", sequence=1, at_unix=10, state="present", scope=1,
                          hp=5, max_hp=12, ep=3, max_ep=6, cp=40, max_cp=200)
            setter = dict(kind="resource", sequence=2, at_unix=11, status_word=5, level=2,
                          resource="hp", operation="set", request=18, before=5, maximum=12,
                          after=12, after_maximum=12, post_copy_failed=False)
            cases = (
                (PLAYER_JOURNAL, "PlayerResourceJournal", {"player_samples":1},
                 [player, dict(player, sequence=2, at_unix=11, hp=12)]),
                (JOURNAL, "ResourceJournal", {"journal_number":1},
                 [dict(kind="gap", after_sequence=0, count=1), setter]),
            )
            for adapter, mod, selection, rows in cases:
                with self.subTest(adapter=adapter):
                    run = root/mod
                    run.mkdir()
                    start = dict(kind="start", format=adapter, build_sha256=SKY1, version=1)
                    log = run/"runtime"
                    log.write_bytes(b"".join(f"[{mod}] ".encode()+encode(row) for row in
                                    [start, *rows, dict(kind="stop", sequence=2)]))
                    record_trace(log, run/"record", "sky1 fixture", **selection)
                    export_details_replay(run/"record", run/"window")
                    export_details_messages(run/"record", run/"messages")
                    window, = json.loads((run/"window").read_bytes())
                    packets = [json.loads(line) for line in (run/"messages").read_bytes().splitlines()]
                    self.assertEqual((packets[0]["message"]["origin"], packets[0]["message"]["executableSha256"]),
                                     ("Fixture", SKY1))
                    identity = dict(game="sky1", executableSha256=SKY1, adapter=adapter, session="sky1 fixture")
                    self.assertEqual(window["observationIdentity"], identity)
                    export_resource_summary(run/"record", run/"summary")
                    summary = json.loads((run/"summary").read_bytes())
                    hp, = [r for r in summary["totals"] if r["resource"]=="hp"]
                    self.assertEqual((hp["increased"], hp["decreased"], hp["comparisons"]), (7,0,1))
                    self.assertEqual(summary["missed_setter_observations"], int(adapter==JOURNAL))
                    self.assertEqual(packets[1]["message"]["observationIdentity"], identity)
                    self.assertEqual(packets[1]["message"]["encounterId"], window["id"])
                    self.assertEqual([p["message"]["effect"] for p in packets if p["type"]=="effect"], window["events"])
                    change, = window["events"]
                    self.assertEqual((change["resourceBefore"], change["resourceObservedAfter"]), (5,12))
                    self.assertIsNone(change["sourceId"])
                    self.assertIsNone(change["effectiveAmount"])
                    self.assertEqual(sum(p["type"]=="gap" for p in packets), int(adapter==JOURNAL))

    def test_sample_recording_and_interruption(self):
        start = dict(kind="start", format=PLAYER_JOURNAL, build_sha256=SKY2, version=1)
        first = dict(kind="sample", sequence=1, at_unix=30, state="present", scope=1,
                     hp=8,max_hp=10,ep=5,max_ep=5,cp=99,max_cp=200)
        second = dict(first, sequence=2, cp=98)
        gap = dict(kind="sample", sequence=3, at_unix=31, state="read_failed")
        resumed = dict(first, sequence=4, scope=2)
        stop = dict(kind="stop", sequence=4)
        rows = [start,first,second,gap,resumed,stop]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log,record,file,timeline = [root/n for n in ("runtime","record","replay","timeline")]
            log.write_bytes(b"".join(b"[PlayerResourceJournal] "+encode(row) for row in rows))
            record_trace(log,record,"sample",player_samples=1)
            replay_trace(record,file)
            self.assertEqual(list(map(json.loads,file.read_bytes().splitlines())),rows)
            export_timeline(record,timeline)
            events=list(map(json.loads,timeline.read_bytes().splitlines()))[2:-2]
            self.assertTrue(all(r["kind"]=="player_resource_sample" and r["action"] is None for r in events))
            self.assertEqual([r["scope"] for r in events],[1,1,None,2])
            details = root/"details.json"
            export_details_replay(record, details)
            export_details_messages(record,root/"messages")
            packets = [json.loads(line) for line in (root/"messages").read_bytes().splitlines()]
            partial, = json.loads(details.read_bytes())
            self.assertEqual(partial["observationIdentity"],
                             dict(game="sky2", executableSha256=SKY2, adapter=PLAYER_JOURNAL, session="sample"))
            self.assertEqual(packets[1]["message"]["observationIdentity"], partial["observationIdentity"])
            self.assertEqual([p["message"]["effect"] for p in packets if p["type"]=="effect"],partial["events"])
            self.assertEqual(packets[1]["message"]["actors"],partial["actors"])
            self.assertEqual(sum(p["type"]=="gap" for p in packets),1)
            encounter, = json.loads(details.read_bytes())
            self.assertFalse(encounter["isComplete"])
            self.assertEqual(encounter["outcome"], "Unknown")
            change, = encounter["events"]
            self.assertEqual((change["kind"],change["resource"],change["resourceBefore"],change["resourceObservedAfter"]),
                             ("ResourceChange","CP",99,98))
            self.assertIsNone(change["effectiveAmount"])
            self.assertEqual(encounter["actors"][0]["id"],change["targetId"])
            self.assertIn("1.",encounter["issues"][1])
            record.write_bytes(b"".join(record.read_bytes().splitlines(keepends=True)[:-1]))
            with self.assertRaises(ValueError):
                export_details_replay(record, root/"broken.json")
            self.assertFalse((root/"broken.json").exists())
        for bad in (dict(resumed,scope=1),dict(resumed,hp=11),dict(resumed,cp=True),dict(resumed,sequence=5)):
            with self.assertRaises(ValueError):
                list(player_sample_rows(iter([start,first,second,gap,bad,stop]),SKY2))

        for game, build in (("horizon", HORIZON), ("daybreak1", DAYBREAK1), ("daybreak2", DAYBREAK2)):
            rows[0] = dict(start, build_sha256=build)
            with self.subTest(game=game), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                log, record, replay = (root/name for name in ("log", "record", "replay"))
                log.write_bytes(b"".join(b"[PlayerResourceJournal] "+encode(row) for row in rows))
                record_trace(log, record, "field", player_samples=1)
                replay_trace(record, replay)
                self.assertEqual(replay.read_bytes(), b"".join(map(encode, rows)))
                export_resource_summary(record, root/"summary")
                report = json.loads((root/"summary").read_bytes())
                self.assertEqual((report["game"], report["interrupted_samples"]), (game, 1))
                self.assertIsNone(report["action_attribution"])
                cp = [row for row in report["totals"] if row["resource"] == "cp"]
                self.assertEqual([(row["subject"], row["decreased"]) for row in cp], [(1, 1), (2, None)])
                export_details_replay(record, root/"replay.json")
                export_details_messages(record, root/"messages")
                partial, = json.loads((root/"replay.json").read_bytes())
                self.assertFalse(partial["isComplete"])
                self.assertEqual(partial["outcome"], "Unknown")
                self.assertEqual(partial["observationIdentity"],
                                 dict(game=game, executableSha256=build, adapter=PLAYER_JOURNAL, session="field"))
                effect, = partial["events"]
                self.assertEqual((effect["resourceBefore"], effect["resourceObservedAfter"]), (99, 98))
                self.assertIsNone(effect["sourceId"])
                self.assertIsNone(effect["actionId"])
                self.assertIsNone(effect["effectiveAmount"])
                packets = list(map(json.loads, (root/"messages").read_bytes().splitlines()))
                self.assertEqual(packets[0]["message"]["origin"], "Fixture")
                self.assertEqual(packets[0]["message"]["executableSha256"], build)
                self.assertEqual([p["message"]["effect"] for p in packets if p["type"]=="effect"], [effect])

    def test_timeline_keeps_candidates_distinct_from_observed_values(self):
        records = [
            dict(at="T0", kind="executable", sha256=SKY2),
            dict(at="T1", kind="hit", name="HpSet", hp_before=8, hp_max=10, requested_hp=100),
            dict(at="T2", kind="hit", name="AgateHp", before=8, after=10),
            dict(at="T3", kind="hit", name="AgateHp", before=None, after=None),
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src, log, out = (root/name for name in ("trace","capture","timeline"))
            src.write_bytes(b"".join(map(encode,records)))
            record_trace(src,log,"one")
            export_timeline(log,out)
            header, identity, request, watched, unknown, footer = map(json.loads,out.read_bytes().splitlines())
            self.assertEqual(header["format"],"fdkss.combat-timeline")
            self.assertEqual([r["raw"] for r in (identity,request,watched,unknown)],records)
            self.assertIsNone(request["values"]["observed_delta"])
            self.assertEqual(request["values"]["request"],100)
            self.assertEqual(watched["values"]["observed_delta"],2)
            self.assertIsNone(watched["target"])
            self.assertEqual(unknown["kind"],"probe_observation")
            export_resource_summary(log,root/"summary")
            summary=json.loads((root/"summary").read_bytes())
            entry,watch=summary["totals"]
            self.assertEqual((entry["measurement"],entry["increased"],entry["unmeasured"]),("probe_setter_entry",None,1))
            self.assertEqual((watch["measurement"],watch["increased"],watch["decreased"],watch["unmeasured"]),
                             ("probe_watched_write",2,0,1))
            self.assertIsNone(summary["source_attribution"])
            self.assertEqual(footer["records"],len(records))
            for export in (export_details_replay, export_details_messages):
                with self.assertRaisesRegex(ValueError, "require a supported player, party or setter journal"):
                    export(log, root/"wrong-family")
                self.assertFalse((root/"wrong-family").exists())
            log.write_bytes(b"".join(log.read_bytes().splitlines(keepends=True)[:-1]))
            with self.assertRaises(ValueError):
                export_timeline(log,root/"partial")
            self.assertFalse((root/"partial").exists())
            with self.assertRaises(ValueError):
                export_resource_summary(log,root/"partial-summary")
            self.assertFalse((root/"partial-summary").exists())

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

    def test_details_original_trace_identity_and_publication(self):
        from details_battle_replay import export_battles, trace_filename
        self.assertEqual(trace_filename({}, "older trace.jsonl"), "older trace.jsonl")
        for invalid in (None, "", "../probe", "sub\\trace", "D:probe", "NUL.json", "a:b", "end."):
            with self.assertRaises(ValueError):
                trace_filename({}, invalid)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            trace, log, output = root/"original trace.jsonl", root/"sealed", root/"store"
            trace.write_bytes(encode(dict(kind="executable", at="T0", sha256=SKY2)))
            record_trace(trace,log,"unrelated user session name")
            with self.assertRaisesRegex(ValueError, "differs"):
                export_battles(log, output, root, "wrong trace.jsonl")
            (root/"tools").mkdir()
            (root/"tools/live_capture_bridge.py").write_text("raise AssertionError('unexpected execution')")
            with self.assertRaisesRegex(ValueError, "Unrecognized Details projector"):
                export_battles(log, output, root)
            self.assertFalse(output.exists())
            log.write_bytes(b"".join(log.read_bytes().splitlines(keepends=True)[:-1]))
            with self.assertRaisesRegex(ValueError, "Incomplete recording"):
                export_battles(log, output, root)
            self.assertFalse(output.exists())
            output.mkdir()
            with self.assertRaises(FileExistsError):
                export_battles(log, output, root)

    def test_details_battles_retain_full_documents_in_trace_order(self):
        import hashlib
        import uuid
        from details_battle_replay import write_battle_replay
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root/"encounters"
            store.mkdir()
            self.assertEqual(write_battle_replay(store, "probe", root/"empty"), [])
            self.assertEqual(json.loads((root/"empty").read_bytes()), [])
            expected = []
            for index in (2,1):
                identity = "live-" + uuid.uuid5(uuid.NAMESPACE_URL, f"sora2-details:probe:{index}").hex
                path = store/(hashlib.sha256(identity.encode()).hexdigest().upper()+".json")
                row = dict(id=identity, events=[{"sourceId":None}], extraPeerEvidence={"unknown":True})
                path.write_bytes(encode(row))
                expected.insert(0,row)
            write_battle_replay(store, "probe", root/"replay")
            self.assertEqual(json.loads((root/"replay").read_bytes()), expected)
            path.write_bytes(encode(expected[1]))
            with self.assertRaisesRegex(ValueError, "identity"):
                write_battle_replay(store, "probe", root/"invalid")
            self.assertFalse((root/"invalid").exists())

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

    def test_journal_sessions_loss_and_error(self):
        header = dict(kind="start", format="fdkss.resource-journal", version=1, build_sha256=SKY2)
        failed = dict(kind="resource", sequence=3, at_unix=100, status_word=4, level=9,
                      resource="hp", operation="set", request=7, before=9, maximum=100,
                      after=None, after_maximum=None, post_copy_failed=True)
        gap = dict(kind="gap", after_sequence=0, count=2)
        empty = [header, dict(kind="stop", sequence=0)]
        session = [header, gap, failed, dict(kind="stop", sequence=3)]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log, saved, replay = (root / n for n in ("runtime", "saved", "replay"))
            def write(rows):
                log.write_bytes(b"\xef\xbb\xbf" + b"".join(b"[ResourceJournal] " + encode(row) for row in rows))
            write(empty + session)
            record_trace(log, saved, "field", 2)
            replay_trace(saved, replay)
            self.assertEqual([json.loads(line) for line in replay.read_bytes().splitlines()], session)
            export_timeline(saved,root/"timeline")
            rows=list(map(json.loads,(root/"timeline").read_bytes().splitlines()))
            self.assertEqual(rows[2]["missed"],2)
            self.assertEqual(rows[3]["values"]["evidence"],"post_copy_failed")
            self.assertIsNone(rows[3]["values"]["observed_delta"])
            export_details_replay(saved, root/"setter.json")
            window, = json.loads((root/"setter.json").read_bytes())
            self.assertEqual(window["observationIdentity"],
                             dict(game="sky2", executableSha256=SKY2, adapter=JOURNAL, session="field"))
            event, = window["events"]
            self.assertFalse(window["isComplete"])
            self.assertIn("Missing setter observations 1 through 2 (2 total).", window["issues"])
            self.assertEqual((event["sequence"], event["resourceOperation"], event["requestedResourceValue"],
                              event["resourceBefore"], event["eventStage"]), (3, "set", 7, 9, "setter-post-copy-failed"))
            self.assertIsNone(event["resourceObservedAfter"])
            self.assertIsNone(event["effectiveAmount"])
            self.assertEqual(event["targetId"], window["actors"][0]["id"])
            export_details_messages(saved,root/"messages")
            packets = [json.loads(line) for line in (root/"messages").read_bytes().splitlines()]
            self.assertEqual([p["type"] for p in packets],["hello","observation-start","gap","effect","observation-stop"])
            self.assertEqual(packets[0]["message"]["origin"],"Fixture")
            self.assertFalse(any(packets[0]["message"]["capabilities"].values()))
            self.assertEqual(packets[1]["message"]["at"],window["startedAt"])
            self.assertTrue(all(p["message"]["encounterId"]==window["id"] for p in packets[1:]))
            self.assertEqual(packets[3]["message"]["effect"],event)
            success = dict(failed, sequence=1, resource="cp", operation="add", request=-20, before=9,
                           post_copy_failed=False, after=0, after_maximum=100)
            write([dict(header, at_unix=80), success, dict(kind="stop", sequence=1)])
            record_trace(log, root/"changed", "clamped", 1)
            export_details_replay(root/"changed", root/"changed.json")
            observed, = json.loads((root/"changed.json").read_bytes())[0]["events"]
            self.assertEqual((observed["requestedResourceValue"], observed["resourceObservedAfter"],
                              observed["eventStage"]), (-20, 0, "original-setter-post"))
            known = dict(success, status_word=0, roster_state="unique", roster_count=1, roster_index=0, roster_matches=1)
            unlisted = dict(known, sequence=2, roster_state="unlisted", roster_index=None, roster_matches=0)
            write([header, known, unlisted, dict(kind="stop", sequence=2)])
            record_trace(log, root/"receivers", "receiver labels", 1)
            export_timeline(root/"receivers", root/"labels", party_labels=True)
            first, second = list(map(json.loads, (root/"labels").read_bytes().splitlines()))[2:-2]
            self.assertEqual(first["receiver_party_label"], dict(name="Estelle", status_unit_key="chr5000p"))
            self.assertEqual(first["raw"], known)
            self.assertIsNone(first["target"])
            self.assertIsNone(second["receiver_party_label"])
            write(empty)
            record_trace(log, root/"undated", "legacy empty", 1)
            with self.assertRaisesRegex(ValueError, "timestamp"):
                export_details_replay(root/"undated", root/"invalid")
            write([dict(header, at_unix=10), empty[-1]])
            record_trace(log, root/"dated", "empty", 1)
            export_details_replay(root/"dated", root/"empty.json")
            window, = json.loads((root/"empty.json").read_bytes())
            self.assertEqual((window["events"], window["actors"], window["startedAt"]),
                             ([], [], "1970-01-01T00:00:10+00:00"))
            for rows in (session[:-1], [header, failed, session[-1]], [header, gap, dict(failed, after=7), session[-1]]):
                write(rows)
                with self.assertRaises(ValueError):
                    record_trace(log, root / "invalid", "field", 1)
                self.assertFalse((root / "invalid").exists())


if __name__ == "__main__":
    unittest.main()
