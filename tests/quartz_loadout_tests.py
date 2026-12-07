"""Generated character-record, transition, and saved-loadout checks."""
import copy
from dataclasses import replace
import hashlib
from itertools import permutations, product
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import quartz_loadout as quartz
from publication_fixtures import private_evidence


def compatibility_cases():
    labels = [dict(line_id=line,slot_restriction=restriction) for line,restriction in
              ((-1,0),(0,2),(0,0),(1,0),(1,0),(1,0),(1,0))]
    rules = {3700:(1,"character"),3701:(1,"line"),3702:(1,"none"),3703:(2,"none"),3704:(2,"none")}
    levels = dict.fromkeys(rules,2)
    elements = dict.fromkeys(rules,1)
    restrictions = {3700:[65535],3701:[1,3],3702:[3],3703:[9,65535],3704:[65535,9]}
    # Target slot, candidate, occupied slot and item, stored level, original result.
    cases = ((0,3700,1,0,1,0),(0,3700,0,3700,1,4),(0,3700,5,3702,1,1),
             (2,3701,1,3702,1,2),(2,3701,3,3702,1,0),(2,3701,1,3702,0,3),
             (1,3700,0,3702,0,5),(1,3703,6,0,0,8),(0,3704,4,0,1,0),
             (0,3702,3,3700,1,0))
    return labels,levels,elements,rules,restrictions,cases


def sky1_cases():
    labels = [dict(line_id=line, slot_restriction=element, level_bypass_byte=bypass)
              for line,element,bypass in ((255,2,1),(0,0,0),(0,0,0),(1,0,0),(1,0,0),(1,0,0))]
    elements = {3700:1, 3701:1, 3702:1, 3703:2, 3704:2}
    rules = {3700:(9,"character"),3701:(9,"line"),3702:(9,"none"),3703:(8,"none"),3704:(8,"none")}
    restrictions = {i:(7 if i==3704 else 65535,) for i in elements}
    # Slot, incoming, occupied slot and item, observed level, branch reason, original code.
    cases = [(0,3700,1,0,4,"slot_element",3),(0,3703,1,0,0,"compatible",0),
             (0,3704,1,0,1,"character_restriction",3),(1,3700,0,0,0,"slot_level",3),
             (1,3700,4,3702,1,"character_duplicate",1),(1,3701,2,3702,1,"line_duplicate",2),
             (1,3701,4,3702,1,"compatible",0),(5,3703,5,3703,1,"already_equipped",3)]
    return labels,elements,rules,restrictions,cases


class GeneratedProcess:
    base = 0x140000000
    root = 0x12345000

    def __init__(self, game="sky2"):
        self.layout = quartz.LAYOUTS[game]
        self.ids = {i:65535 for i in range(100)}
        self.ids[99] = 3
        self.words = list(range(2*self.layout.slots))
        self.copies = 0
        self.change = False

    def pointer(self, address):
        if address == self.root:
            return self.base + self.layout.table
        assert address == self.base + self.layout.root
        return self.root

    def read(self, address, size):
        if address == self.base + self.layout.table - 8:
            return struct.pack("<QQ", self.base + self.layout.locator, self.base + self.layout.destructor)
        if address == self.base + 0x1010:
            return b"fixture"
        if address == self.root + self.layout.items + 4*4 and size == 2:
            return struct.pack("<H", 1)
        if address == self.root + self.layout.wide_items and size == 4:
            return struct.pack("<I", 90001)
        offset = address-self.root-self.layout.records
        index, member = divmod(offset,self.layout.stride)
        if member == 0 and size == 4:
            return struct.pack("<I",self.ids[index])
        if member == 0x22c and size == self.layout.slots*8:
            self.copies += 1
            if self.change and self.copies == 2:
                self.words[1] += 1
            return struct.pack(f"<{2*self.layout.slots}I",*self.words)
        raise OSError("Unmapped test address")


class QuartzTests(unittest.TestCase):
    def setUp(self):
        self.process = GeneratedProcess()
        self.profile = dict(id="sky2",sha256=quartz.LAYOUTS["sky2"].build)
        self.field = dict(battle_count=0,map_id="field",scene_address="s",player_address="p")

    def snapshot(self, item_ids=()):
        body = (0x1010, 7, hashlib.sha256(b"fixture").hexdigest())
        game = self.profile["id"]
        fixture = replace(self.process.layout, slot_bodies=(), manager_bodies=(), count_body=body)
        with patch.dict(quartz.LAYOUTS, {game:fixture}):
            return quartz.capture(self.process,self.profile,3,lambda *_: self.field,item_ids)

    def test_sky1_inspection_and_cross_build_refusal(self):
        sky2 = self.snapshot()
        self.process = GeneratedProcess("sky1")
        self.profile = dict(id="sky1", sha256=self.process.layout.build)
        sky1 = self.snapshot([4,310])
        self.assertEqual(sky1["slots"][5],dict(index=5,item_id=5,level=11))
        self.assertEqual(len(sky1["slots"]),6)
        self.assertEqual(quartz.preview(sky1,sky1)["changes"],[])
        sky1["slots"][0]["level"] = sky1["slots"][1]["level"] = 0
        definitions = {3:[dict(table_index=7,level_bypass_byte=b) for b in (1,0,0)]}
        checks = quartz.preview(sky1,sky1,definitions=definitions)["slot_level_checks"]
        self.assertEqual([r["passes_slot_level_gate"] for r in checks], [True,False,True,None,None,None])
        with self.assertRaisesRegex(ValueError,"same game"):
            quartz.compare(sky2,sky1)
        with self.assertRaises(ValueError):
            quartz.validate(dict(sky1,slots=sky2["slots"]))

    def test_preview_stock_and_rearranged_slots(self):
        current = self.snapshot([4,310])
        desired = copy.deepcopy(current)
        for i,item in enumerate([4,4,4,310,0xffffffff,5,6]):
            desired["slots"][i]["item_id"] = item
        result = quartz.preview(desired,current)
        self.assertEqual(result["legality"],"unverified")
        rows = {row["item_id"]:row for row in result["items"]}
        self.assertEqual((rows[4]["additional_copies"],rows[4]["observed_inventory"],
                          rows[4]["shortfall_against_observed_count"]),(2,1,1))
        self.assertEqual(rows[310]["observed_inventory"],90001)
        self.assertIsNone(rows[0xffffffff]["shortfall_against_observed_count"])
        current["inventory"].append(dict(item_id=4,count=0))
        with self.assertRaisesRegex(ValueError,"inventory"):
            quartz.preview(desired,current)

    def test_owned_snapshots(self):
        before = self.snapshot()
        self.assertEqual(before["slots"][6],dict(index=6,item_id=6,level=13))
        self.process.words[2] = 100
        current = self.snapshot()
        self.assertEqual(quartz.compare(before,current)["changes"],
                         [dict(index=2,before_item=2,after_item=100,before_level=9,after_level=9)])
        self.assertFalse(quartz.compare(before,copy.deepcopy(before))["changes"])
        for update in (dict(char_id=4),dict(slots=[]),dict(build_sha256="foreign"),dict(version=True)):
            with self.assertRaises(ValueError):
                quartz.compare(before,dict(current,**update))

    def test_slot_order_inventory(self):
        swap = [dict(index=0,before_item=3700,after_item=4340), dict(index=1,before_item=4340,after_item=3700)]
        capacity, elements = {3700:99,4340:99}, {3700:1,4340:5}
        project = lambda rows, counts: quartz.slot_order_inventory(rows,counts,capacity,elements)
        blocked = project(swap,{3700:0,4340:0})
        self.assertEqual((blocked["fits"],blocked["steps"][0]["reason"]),(False,"incoming_unavailable"))
        self.assertEqual(len(blocked["steps"]),1)
        available = {3700:0,4340:1}
        valid = project(swap,available)
        self.assertTrue(valid["fits"])
        self.assertEqual([(s["outgoing_inventory_after"],s["incoming_inventory_after"]) for s in valid["steps"]],[(1,0),(1,0)])
        self.assertEqual(available,{3700:0,4340:1})
        self.assertEqual(project(swap,{3700:99,4340:1})["steps"][0]["reason"],"outgoing_stack_full")
        self.assertEqual(project(swap,{3700:0})["fits"],None)
        empty = [dict(index=0,before_item=3700,after_item=0),dict(index=1,before_item=0,after_item=3700)]
        self.assertTrue(project(empty,{3700:0})["fits"])
        self.assertIsNone(project([dict(index=0,before_item=318,after_item=0)],{318:0})["fits"])
        self.assertEqual(project([dict(index=0,before_item=3700,after_item=3700)],{}),dict(fits=True,steps=[]))

    def test_direct_inventory_order(self):
        items = (3700,4340)
        capacities = dict.fromkeys(items,2)
        elements = dict.fromkeys(items,1)
        changes = [dict(index=i,before_item=old,after_item=new) for i,(old,new) in
                   enumerate(((0,3700),(3700,4340),(4340,3700)))]
        # The first slot can be filled immediately, but doing so spends the spare
        # needed for the swap. Try every order independently at all stock levels.
        for quantities in product(range(3),repeat=2):
            stock = dict(zip(items,quantities))
            valid = []
            for order in permutations(range(3)):
                projected = stock.copy()
                for i in order:
                    old,new = changes[i]["before_item"],changes[i]["after_item"]
                    if not projected[new] or (old and projected[old]==2):
                        break
                    projected[new] -= 1
                    if old:
                        projected[old] += 1
                else:
                    valid.append(list(order))
            result = quartz.direct_inventory_order(changes,stock,capacities,elements)
            self.assertEqual(result,dict(fits=bool(valid),slots=valid[0] if valid else None))
            self.assertEqual(tuple(stock.values()),quantities)
        self.assertEqual(quartz.direct_inventory_order(changes,{3700:1,4340:0},capacities,elements)["slots"],[2,1,0])
        self.assertEqual(quartz.direct_inventory_order(changes,{3700:1},capacities,elements),dict(fits=None,slots=None))
        self.assertEqual(quartz.direct_inventory_order([],{},None,None),dict(fits=True,slots=[]))

    def test_order_with_intermediate_duplicate_checks(self):
        # Haze can only be installed once per character. Ember Blade has no duplicate gate.
        haze, ember = 4340, 3960
        changes = [dict(index=0,before_item=haze,after_item=ember),dict(index=1,before_item=ember,after_item=haze)]
        desired = [dict(item_id=item) for item in (ember,haze,0)]
        rules = {haze:(17,"character"),ember:(0,"none")}
        elements, capacity = {haze:1,ember:2}, {haze:99,ember:99}
        def order(stock, lines, restrictions):
            return quartz.direct_inventory_duplicate_order(changes,stock,capacity,elements,
                desired,[dict(line_id=n) for n in lines],restrictions)
        stock = {haze:1,ember:0}
        self.assertEqual(quartz.direct_inventory_order(changes,stock,capacity,elements)["slots"],[1,0])
        self.assertFalse(order(stock,[0,1,1],rules)["fits"])
        self.assertEqual(order({haze:1,ember:1},[0,1,1],rules)["slots"],[0,1])
        line_rule = rules | {haze:(17,"line")}
        self.assertEqual(order(stock,[0,1,1],line_rule)["slots"],[1,0])
        self.assertFalse(order(stock,[0,0,1],line_rule)["fits"])
        self.assertIsNone(order(stock,[0],line_rule)["fits"])
        other = 4100
        desired.append(dict(item_id=other))
        self.assertIsNone(order(stock,[0,1,1,1],line_rule)["fits"])

    def test_named_slot_options_from_observation(self):
        labels, levels, elements, rules, restrictions, _ = compatibility_cases()
        tables = dict(definitions={3: labels}, level_words=levels, elements=elements,
                      duplicate_rules=rules, character_restrictions=restrictions)
        current = self.snapshot()
        for slot in current["slots"]:
            slot["item_id"] = 0
        current["slots"][0]["item_id"] = 3700
        current["inventory"] = [dict(item_id=3701, count=0)]
        names = {3700:"Quartz A", 3701:"quartz B", 3703:"Quartz C", 4000:"Unknown"}
        report = quartz.slot_options(current, 0, names, tables)
        self.assertEqual([r["code"] for r in report["options"]], [4,0,8,None])
        self.assertEqual([r["observed_inventory"] for r in report["options"]], [None,0,None,None])
        self.assertEqual(report["counts_by_reason"], dict(already_equipped=1, compatible=1,
                                                         character_restriction=1, missing_input=1))
        for bad in (-1, 7, True):
            with self.assertRaisesRegex(ValueError, "index"):
                quartz.slot_options(current, bad, names, tables)
        with self.assertRaisesRegex(ValueError, "snapshot"):
            quartz.slot_options(quartz.plan_preset(current, ["0=empty"], names), 0, names, tables)

    def test_rearrangement_with_original_install_gates(self):
        for game in ("sky1", "sky2"):
            layout = quartz.LAYOUTS[game]
            current = dict(format=quartz.FORMAT, version=1, game=game, build_sha256=layout.build,
                           char_id=3, atomic=False, slots=[dict(index=i, item_id=0, level=1) for i in range(layout.slots)],
                           inventory=[dict(item_id=3700,count=1), dict(item_id=3701,count=0)])
            current["slots"][0]["item_id"] = 3700
            current["slots"][1]["item_id"] = 3701
            desired = quartz.plan_preset(current, ["0=3701", "1=3700"], {3700:"A",3701:"B"})
            labels = [dict(line_id=1, slot_restriction=0, level_bypass_byte=0) for _ in current["slots"]]
            tables = dict(level_words={3700:2,3701:2} if game=="sky2" else None, definitions={3:labels},
                          stack_limits={3700:9,3701:9},elements={3700:1,3701:2},
                          duplicate_rules={3700:(1,"character"),3701:(0,"none")},
                          character_restrictions={3700:[65535],3701:[65535]})
            def plan():
                return quartz.preview(desired, current, **tables)["compatible_rearrangement"]
            result = plan()
            self.assertIs(result["fits"], True)
            self.assertEqual([(s["index"],s["incoming"],s["install_check"]["code"]) for s in result["steps"]],
                             [(0,0,None),(1,3700,0),(0,3701,0)])
            labels[0]["slot_restriction"] = 1
            self.assertEqual(plan()["blocked_installs"][0]["reason"], "slot_element")
            current["inventory"].clear()
            self.assertIs(plan()["fits"], False)  # A known element conflict survives missing stock.
            labels[0]["slot_restriction"] = 0
            self.assertIsNone(plan()["fits"])
            current["slots"][0]["level"] = 0
            self.assertEqual(plan()["blocked_installs"][0]["reason"], "slot_level")
            current["slots"][0]["level"] = 1
            tables["character_restrictions"][3701] = [4]
            self.assertIsNone(plan()["steps"])
            self.assertEqual(plan()["blocked_installs"][0]["reason"], "character_restriction")
            del tables["character_restrictions"][3701]
            self.assertEqual(plan()["missing_install_inputs"][0]["index"], 0)
            desired["slots"][0]["item_id"], desired["slots"][1]["item_id"] = 3700,3701
            self.assertEqual(plan(), dict(fits=True, blocked_installs=[], missing_install_inputs=[], steps=[]))

    def test_slot_change_postconditions_and_partial_effects(self):
        before = self.snapshot()
        before["slots"][0]["item_id"] = 3700
        before["inventory"] = [dict(item_id=i,count=n) for i,n in ((3700,0),(3701,1),(3702,2))]
        after = copy.deepcopy(before)
        elements = dict.fromkeys((3700,3701,3702),1)
        def check(item=3701):
            return quartz.verify_step(before,after,0,item,elements)
        after["inventory"][1]["count"] = 0
        r = check()
        self.assertEqual((r["state"],r["slot_matches"],[s["matches"] for s in r["inventory"]]),
                         ("mismatched",False,[False,True]))
        after["slots"][0]["item_id"] = 3701
        after["inventory"][0]["count"] = 1
        self.assertEqual(check()["state"],"matched")
        after["inventory"][2]["count"] += 1
        self.assertEqual(check()["unexpected_inventory_changes"],[3702])
        after["inventory"].pop()
        after["slots"][1]["level"] += 1
        after["slots"][2]["item_id"] += 1
        self.assertEqual((check()["changed_levels"],check()["changed_other_slots"]),([1],[2]))
        after["slots"][1:]=copy.deepcopy(before["slots"][1:])
        after["inventory"].pop()
        self.assertEqual(check()["state"],"incomplete")
        after["slots"][0]["item_id"]=0
        self.assertEqual(check(0)["state"],"matched")
        for invalid in (3700,318,-1,True):
            with self.assertRaises(ValueError):
                check(invalid)
        before["process"]=dict(pid=1,creation_filetime=10)
        self.assertIsNone(check(0)["same_process"])
        after["process"]=dict(before["process"])
        self.assertTrue(check(0)["same_process"])
        after["process"]["creation_filetime"]+=1
        with self.assertRaisesRegex(ValueError,"different game processes"):
            check(0)
        after["map_id"]="transition"
        with self.assertRaisesRegex(ValueError,"field map"):
            check(0)

    def test_restoration_keeps_clear_mark_and_detects_drift(self):
        before = self.snapshot()
        before['process'] = dict(pid=1,creation_filetime=22)
        before['inventory'] = [dict(item_id=3700,count=0,acquisition_mark=True),
                               dict(item_id=3701,count=1,acquisition_mark=False),
                               dict(item_id=310,count=90001)]
        after = copy.deepcopy(before)
        report = quartz.verify_restoration(before,after)
        self.assertEqual((report['state'],report['changed_slots'],report['same_process']), ('matched',[],True))
        self.assertEqual([row['item_id'] for row in report['inventory']], [3700,3701])
        after['inventory'][1]['acquisition_mark'] = True
        drift = quartz.verify_restoration(before,after,[3701])
        self.assertEqual(drift['state'], 'mismatched')
        self.assertEqual(drift['inventory'], [dict(item_id=3701,count_before=1,count_after=1,
            acquisition_before=False,acquisition_after=True,count_matches=True,acquisition_matches=False)])
        del after['inventory'][1]['acquisition_mark']
        gap = quartz.verify_restoration(before,after,[3701,3702])
        self.assertEqual(gap['state'], 'incomplete')
        self.assertIsNone(gap['inventory'][0]['acquisition_matches'])
        self.assertIsNone(gap['inventory'][1]['count_matches'])
        after['slots'][0]['level'] += 1
        changed = quartz.verify_restoration(before,after)
        self.assertEqual(changed['state'], 'mismatched')
        self.assertEqual(changed['changed_slots'][0]['index'], 0)
        after['process']['creation_filetime'] += 1
        with self.assertRaisesRegex(ValueError,'different game processes'):
            quartz.verify_restoration(before,after)

    def test_restoration_refuses_relabeled_and_invalid_marks(self):
        before = self.snapshot()
        after = copy.deepcopy(before)
        self.assertEqual(quartz.verify_restoration(before,after)['state'], 'incomplete')
        for items in ([318],[0],[3700,3700],[True],[-3710]):
            with self.assertRaisesRegex(ValueError,'distinct ordinary inventory IDs'):
                quartz.verify_restoration(before,after,items)
        for item,mark in ((3700,0),(3700,None),(318,True),(310,False)):
            after['inventory'] = [dict(item_id=item,count=1,acquisition_mark=mark)]
            with self.assertRaisesRegex(ValueError,'Invalid ordinary inventory acquisition mark'):
                quartz.verify_restoration(before,after)

    def test_install_compatibility(self):
        labels,levels,elements,rules,restrictions,cases=compatibility_cases()
        for index,item,other,old,level,expected in cases:
            equipped=[0]*7
            equipped[other]=old
            self.assertEqual(quartz.sky2_install_check(3,index,item,equipped,level,labels,levels,elements,
                                                       rules,restrictions)["code"],expected)
        for missing in (0,4999):
            self.assertIsNone(quartz.sky2_install_check(3,0,missing,[0]*7,1,labels,levels,elements,
                                                        rules,restrictions)["code"])

    def test_sky1_install_compatibility(self):
        labels,elements,rules,restrictions,cases = sky1_cases()
        for index,item,other,old,level,reason,code in cases:
            equipped = [0]*6
            equipped[other] = old
            actual = quartz.install_check("sky1",3,index,item,equipped,level,labels,None,elements,rules,restrictions)
            self.assertEqual((actual["code"],actual["reason"]),(code,reason))

    def test_copied_sky1_save(self):
        import zstandard
        data = bytearray(0x1f4008)
        struct.pack_into("<II",data,0,5,2)
        data[0x4140c:0x41411] = b"field"
        first = 0x1022f0
        record = first+99*0x298
        struct.pack_into("<I",data,record,42)
        struct.pack_into("<12I",data,record+0x22c,*range(100,112))
        struct.pack_into("<I",data,0x116724-8+4*3900,0xabcd0007)
        def packed():
            crc = zlib.crc32(memoryview(data)[12:],0xffffffff ^ (len(data)-12)) ^ 0xffffffff
            struct.pack_into("<I",data,8,crc)
            return zstandard.ZstdCompressor().compress(data)
        saved = packed()
        found = quartz.saved_characters(saved,"sky1")
        self.assertEqual(found["characters"],[dict(char_id=0,records=99),dict(char_id=42,records=1)])
        self.assertEqual(found["excluded_records"],0)
        snapshot = quartz.sky1_saved_loadout(saved,42)
        self.assertEqual(snapshot["source"]["sha256"],hashlib.sha256(saved).hexdigest())
        self.assertEqual(snapshot["map_id"],"field")
        self.assertEqual(snapshot["slots"],[dict(index=i,item_id=100+i,level=106+i) for i in range(6)])
        self.assertNotIn("inventory",snapshot)
        stock = quartz.sky1_saved_loadout(saved,42,quartz_ids=[4330,3900])
        self.assertEqual(stock["inventory"],[dict(item_id=3900,count=7),dict(item_id=4330,count=0)])
        for invalid in ([True],[3900,3900],[5000],list(range(1,86))):
            with self.assertRaisesRegex(ValueError,"inventory selection"):
                quartz.sky1_saved_loadout(saved,42,quartz_ids=invalid)
        for invalid in (saved[:-5],saved+saved,zstandard.ZstdCompressor().compress(b"short")):
            with self.assertRaises(ValueError):
                quartz.sky1_saved_loadout(invalid,42)
        data[-1] ^= 1
        with self.assertRaisesRegex(ValueError,"checksum"):
            quartz.sky1_saved_loadout(zstandard.ZstdCompressor().compress(data),42)
        for bad in (True,65535,1,0):
            with self.assertRaises(ValueError):
                quartz.sky1_saved_loadout(saved,bad)
        data[0] = 6
        with self.assertRaisesRegex(ValueError,"header"):
            quartz.sky1_saved_loadout(packed(),42)
        data[0] = 5
        data[0x4140c:0x4142c] = bytes(32)
        with self.assertRaisesRegex(ValueError,"map"):
            quartz.sky1_saved_loadout(packed(),42)

    def test_sky2_saved_loadout_container(self):
        import zstandard
        data = bytearray(0x20bd50)
        struct.pack_into("<II", data, 0, 2, 2)
        data[0x5140c:0x51410] = b"test"
        record = 0x1142f0 + 99*0x2a0
        struct.pack_into("<I", data, record, 42)
        struct.pack_into("<I",data,0x1142f0,65535)
        struct.pack_into("<I",data,0x1142f0+0x2a0,0xffffffff)
        struct.pack_into("<14I", data, record+0x22c, *range(10,24))
        def container(frame):
            image = 40+len(frame)
            return struct.pack("<5Q",40,len(frame),image,4,image+4)+frame+b"testtail"
        struct.pack_into("<I",data,8,zlib.crc32(data[12:],(len(data)-12)^0xffffffff)^0xffffffff)
        frame=zstandard.ZstdCompressor().compress(data)
        packed=container(frame)
        found=quartz.saved_characters(packed,"sky2")
        self.assertEqual(found["characters"],[dict(char_id=0,records=97),dict(char_id=42,records=1)])
        self.assertEqual(found["excluded_records"],2)
        result=quartz.saved_loadout(packed,"sky2",42,quartz_ids=range(1,129))
        self.assertEqual([r["level"] for r in result["slots"]],list(range(17,24)))
        self.assertEqual(len(result["inventory"]),128)
        self.assertEqual(result["source"]["sha256"],hashlib.sha256(packed).hexdigest())
        for bad in (packed[:39],packed[:41],frame,container(frame+frame),packed[:16]+bytes(8)+packed[24:]):
            with self.assertRaises(ValueError):
                quartz.saved_loadout(bad,"sky2",42)
        with self.assertRaises(ValueError):
            quartz.saved_loadout(packed,"sky1",42)
        data[-1]^=1
        with self.assertRaisesRegex(ValueError,"checksum"):
            quartz.saved_loadout(container(zstandard.ZstdCompressor().compress(data)),"sky2",42)

    def test_compare_all_stored_character_rows_in_both_saved_layouts(self):
        import zstandard

        for game, (size, header, map_offset) in {
            'sky1': (0x1f4008, (5, 2), 0x4140c), 'sky2': (0x20bd50, (2, 2), 0x5140c),
        }.items():
            with self.subTest(game=game):
                layout = quartz.LAYOUTS[game]

                def make_save(characters, map_name, changed=False):
                    data = bytearray(size)
                    struct.pack_into('<II', data, 0, *header)
                    data[map_offset:map_offset+len(map_name)] = map_name
                    for slot in range(100):
                        address = layout.records-8 + slot*layout.stride
                        character = characters[slot] if slot < len(characters) else 65535
                        struct.pack_into('<I', data, address, character)
                        if character == 5:
                            struct.pack_into('<I', data, address+0x22c, 31 if changed else 17)
                            struct.pack_into('<I', data, address+0x22c+(layout.slots+3)*4, 4 if changed else 3)
                    stock = {'sky1': 0x11671c, 'sky2': 0x128a44}[game]
                    wide = {'sky1': 0x1f38d8, 'sky2': 0x20b620}[game]
                    struct.pack_into('<I', data, wide, 90002 if changed else 90001)
                    for item, value in ((0, 0x1000c), (310, 0x1ffff), (318, 0x1000d),
                                        (3900, 0x7e810000 if changed else 0x5d800000),
                                        (4999, 0xff020007 if changed else 0xcd800007)):
                        struct.pack_into('<I', data, stock+4*item, value)
                    checksum = zlib.crc32(memoryview(data)[12:], (len(data)-12)^0xffffffff)^0xffffffff
                    struct.pack_into('<I', data, 8, checksum)
                    packed = zstandard.ZstdCompressor().compress(data)
                    if game == 'sky2':
                        end = 40+len(packed)
                        return struct.pack('<5Q',40,len(packed),end,4,end+4)+packed+b'img!tail'
                    return packed

                before = make_save([5, 8, 9, 9, 2], b'field-a')
                after = make_save([2, 5, 7, 9], b'field-b', changed=True)
                result = quartz.compare_saved_loadouts(before, after, game)
                self.assertEqual(result['format'], 'fdkss.saved-quartz-comparison')
                self.assertEqual(result['before']['map_id'], 'field-a')
                self.assertEqual(result['after']['source']['sha256'], hashlib.sha256(after).hexdigest())
                self.assertEqual(result['before']['excluded_records'],95)
                self.assertEqual(result['after']['excluded_records'],96)
                rows = result['characters']
                self.assertEqual([(row['char_id'],row['state']) for row in rows],
                                 [(5,'changed'),(8,'removed'),(9,'ambiguous'),(2,'unchanged'),(7,'added')])
                self.assertEqual(rows[0]['changes'], [
                    dict(index=0,before_item=17,after_item=31,before_level=0,after_level=0),
                    dict(index=3,before_item=0,after_item=0,before_level=3,after_level=4),
                ])
                self.assertEqual(rows[2],dict(char_id=9,before_records=2,after_records=1,state='ambiguous'))
                self.assertEqual(rows[3]['changes'],[])
                self.assertNotIn('inventory', result)
                observed = quartz.compare_saved_loadouts(before, after, game, stock_ids=[3900,310,4999,318,0])
                self.assertEqual(observed['inventory'], [
                    dict(item_id=3900, before=dict(count=0, acquisition_mark=False),
                         after=dict(count=0, acquisition_mark=True), changed=True),
                    dict(item_id=310, before=dict(count=90001), after=dict(count=90002), changed=True),
                    dict(item_id=4999, before=dict(count=7, acquisition_mark=False),
                         after=dict(count=7, acquisition_mark=False), changed=False),
                    dict(item_id=318, before=dict(count=13), after=dict(count=13), changed=False),
                    dict(item_id=0, before=dict(count=12), after=dict(count=12), changed=False),
                ])
                for invalid in ([3900,3900], [True], [5000], [-1], list(range(65))):
                    with self.assertRaisesRegex(ValueError, 'inventory IDs'):
                        quartz.compare_saved_loadouts(before, after, game, stock_ids=invalid)
                with self.assertRaises(ValueError):
                    quartz.compare_saved_loadouts(before,after[:20],game)

    @private_evidence
    def test_original_sky1_save_character_transfer(self):
        from pn_framework_shutdown_originals_tests import RETURN, bounded_run, set_stack
        from scene_actor_spatial_originals_tests import machine
        import unicorn.x86_const as reg
        folder = Path(__file__).parent/"fixtures"
        freeze = lambda name: json.loads((folder/f"sky1_save_{name}_originals.json").read_bytes())
        pack, load, checksum = (freeze(name) for name in ("pack","load","checksum"))
        self.assertTrue(all(f["executable_sha256"]==quartz.LAYOUTS["sky1"].build for f in (pack,load,checksum)))
        manager, saved = 0x310000000,0x320000000
        base = pack["preferred_image_base"]
        words = [(base+0x8fefc0,struct.pack("<Q",manager))]
        for dump in (pack,load):
            words.extend((base+row["entry"],bytes.fromhex(row["function"]["code_hex"])) for row in dump["fixtures"])
        table = checksum["table"]
        words.append((base+table["rva"],bytes.fromhex(table["data"])))
        crc = checksum["function"]
        uc = machine(bytes.fromhex(crc["data"]),base+crc["rva"],words)
        for at in (manager,saved):
            uc.mem_map(at,0x200000)
        set_stack(uc)
        def registers(**values):
            for name,value in values.items():
                uc.reg_write(getattr(reg,"UC_X86_REG_"+name),value)
        def check_copy(source,target,size):
            self.assertEqual(tuple(uc.reg_read(r) for r in (reg.UC_X86_REG_RDX,reg.UC_X86_REG_RCX,reg.UC_X86_REG_R8)),
                             (source,target,size))
        registers(RBX=manager,RSI=saved)
        bounded_run(uc,base+0x3592b6,base+0x3592c3)
        check_copy(manager+8,saved,0x1f4008)
        bounded_run(uc,base+0x3592c8,base+0x3592d5)
        self.assertEqual(bytes(uc.mem_read(saved,8)),struct.pack("<II",5,2))
        records = bytes(range(256))*5+bytes(range(48))
        uc.mem_write(manager+0x1022f8,records)
        bounded_run(uc,base+0x3596e2,base+0x3597e0)
        self.assertEqual(bytes(uc.mem_read(saved+0x1022f0,len(records))),records)
        registers(R12=0,R14=saved)
        bounded_run(uc,base+0x364960,base+0x36498f)
        check_copy(saved,manager+8,0x1f4008)
        registers(RCX=saved)
        bounded_run(uc,base+crc["rva"],RETURN,16000000)
        payload = bytes(uc.mem_read(saved+12,0x1f3ffc))
        expected = zlib.crc32(payload,0xffffffff ^ len(payload)) ^ 0xffffffff
        self.assertEqual(uc.reg_read(reg.UC_X86_REG_EAX),expected)

    @private_evidence
    def test_complete_sky1_compatibility_call(self):
        from sky1_quartz_compatibility_case import Sky1Compatibility
        labels,elements,rules,restrictions,cases = sky1_cases()
        def header(name,offset,stride,count):
            return name.ljust(64,b"\0")+struct.pack("<4I",0,offset,stride,count)
        items = bytearray()
        for item,element in elements.items():
            raw = bytearray(32)
            struct.pack_into("<II",raw,0,item,restrictions[item][0])
            raw[0x1e] = element
            items.extend(raw)
        item_table = b"#TBL"+struct.pack("<I",1)+header(b"ItemTableData",88,32,len(elements))+items
        slots = bytearray()
        for row in labels:
            slots.extend(struct.pack("<IBxBB20x",3,row["line_id"],row["slot_restriction"],row["level_bypass_byte"]))
        records,strings = bytearray(),bytearray()
        start = 168+len(slots)
        for item,(group,scope) in rules.items():
            flag = {"character":b"LS","line":b"L","none":b""}[scope]
            records.extend(struct.pack("<HB5xQ24x",item,group,start+40*len(rules)+len(strings)))
            strings.extend(flag+b"\0")
        orbment = (b"#TBL"+struct.pack("<I",2)+header(b"OrbmentSlotParam",168,28,6)+
                   header(b"QuartzParam",start,40,len(rules))+slots+records+strings)
        original = Sky1Compatibility(3,item_table,orbment)
        self.assertEqual(original.modes,{3700:3,3701:2,3702:0,3703:0,3704:0})
        for index,item,other,old,level,_,code in cases:
            equipped = [0]*6
            equipped[other] = old
            self.assertEqual(original.check(index,item,equipped,[level]*6),code)
        self.assertEqual(original.check(6,3700,[0]*6,[1]*6),3)
        self.assertEqual(original.check(2,9999,[0]*6,[1]*6),3)

    def test_temporary_slot_rearrangements(self):
        haze, ember = 4340, 3960
        first, target = (haze,ember), (ember,haze)
        as_slots = lambda items: [dict(item_id=item) for item in items]
        rules, elements, capacities = {haze:(17,"character"),ember:(0,"none")}, {haze:1,ember:2}, {haze:2,ember:2}
        def plan(stock):
            return quartz.quartz_rearrangement(as_slots(first),as_slots(target),stock,capacities,elements,[],rules)
        for stock in product(range(3),repeat=2):
            counts = dict(zip(first,stock))
            valid = set()
            for clear_a, clear_b in product((False,True),repeat=2):
                actions = [(0,ember),(1,haze)] + ([(0,0)] if clear_a else []) + ([(1,0)] if clear_b else [])
                for order in permutations(actions):
                    held, inventory = list(first), counts.copy()
                    for i,new in order:
                        old = held[i]
                        if old==new or (new and not inventory[new]) or (old and inventory[old]>=2):
                            break
                        if new==haze and held[1-i]==haze:
                            break
                        held[i]=new
                        if old: inventory[old]+=1
                        if new: inventory[new]-=1
                    else:
                        if tuple(held)==target: valid.add(order)
            result=plan(counts)
            self.assertEqual(result["fits"],bool(valid),counts)
            if valid:
                steps=tuple((s["index"],s["incoming"]) for s in result["steps"])
                self.assertIn(steps,valid)
                self.assertEqual(len(steps),min(map(len,valid)))
                self.assertEqual([s["temporary"] for s in result["steps"]],[not item for _,item in steps])
        self.assertEqual(plan({haze:1})["fits"],None)
        self.assertEqual(quartz.quartz_rearrangement(as_slots(first),as_slots(first),{},None,None,[],{}),
                         dict(fits=True,steps=[]))

    def test_inventory_return_capacity_per_changed_item(self):
        for game in ("sky1","sky2"):
            self.process = GeneratedProcess(game)
            self.profile = dict(id=game, sha256=self.process.layout.build)
            current = self.snapshot()
            for slot, item in zip(current["slots"], (0,17,310,17,420,421)):
                slot["item_id"] = item
            desired = copy.deepcopy(current)
            for slot in desired["slots"][:5]:
                slot["item_id"] = 0
            desired["slots"][5]["level"] += 1
            current["inventory"] = [dict(item_id=17,count=99),dict(item_id=310,count=99998)]
            result = quartz.preview(desired,current,stack_limits={17:99,310:1})
            self.assertNotIn(0,[row["item_id"] for row in result["items"]])
            checks = result["return_capacity_checks"]
            self.assertEqual([r["index"] for r in checks],[1,2,3,4])
            self.assertEqual([r["can_return_one"] for r in checks],[False,True,False,None])
            self.assertEqual(checks[1]["capacity"],99999)
            current["inventory"][0]["count"]=98
            self.assertTrue(quartz.preview(desired,current,stack_limits={17:99})["return_capacity_checks"][0]["can_return_one"])
            batch = quartz.preview(desired,current,stack_limits={17:99,310:1},elements={17:1})["combined_quartz_returns"]
            self.assertFalse(batch["fits"])
            ordinary, special, unknown = batch["stacks"]
            self.assertEqual((ordinary["copies_to_return"],ordinary["room"],ordinary["overflow_slots"]),(2,1,[3]))
            self.assertIsNone(special["fits"])
            self.assertIsNone(unknown["overflow_slots"])
            current["inventory"][0]["count"]=97
            self.assertIsNone(quartz.preview(desired,current,stack_limits={17:99},elements={17:1})["combined_quartz_returns"]["fits"])
            self.assertTrue(quartz.preview(current,current,stack_limits={})["combined_quartz_returns"]["fits"])

    def test_level_checks_use_current_slot_and_preserve_unknown_items(self):
        from quartz_catalog import slot_definitions
        definitions = slot_definitions([
            dict(char_id=3,line_id=2,slot_number=1,slot_restriction=0),
            dict(char_id=4,line_id=5,slot_number=1,slot_restriction=1),
            dict(char_id=3,line_id=1,slot_number=1,slot_restriction=6)])
        current = self.snapshot()
        desired = copy.deepcopy(current)
        desired["slots"][0].update(level=99, item_id=7)
        desired["slots"][1].update(level=0, item_id=7)
        checks = quartz.preview(desired, current, {7:9, 3:0, 4:1}, definitions)["slot_level_checks"]
        self.assertEqual([c["slot_definition"] for c in checks[:3]], [
            dict(line_id=2,slot_number=1,slot_restriction=0),
            dict(line_id=1,slot_number=1,slot_restriction=6), None])
        self.assertEqual([row["meets_level"] for row in checks], [False, True, None, False, True, None, None])
        self.assertEqual(checks[0]["minimum_level"], 8)
        self.assertEqual(checks[3]["minimum_level"], 0xffffffff)
        self.assertNotIn("slot_level_checks", quartz.preview(desired, current))

    def test_named_presets(self):
        current = self.snapshot([4])
        desired = copy.deepcopy(current)
        desired["slots"][0]["item_id"] = 4
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name, value in [("Field.json", current), ("boss.JSON", desired),
                                ("Other character.json", dict(desired, char_id=5)), ("bad.json", {})]:
                (folder/name).write_text(json.dumps(value))
            (folder/"notes.txt").write_text("notes")
            listing = quartz.list_presets(folder)
            self.assertEqual([r["name"] for r in listing["presets"]], ["boss", "Field", "Other character"])
            compared = quartz.list_presets(folder, current)
            self.assertEqual([r["name"] for r in compared["presets"]], ["boss", "Field"])
            self.assertEqual(compared["invalid"][0]["file"], "bad.json")
            boss, field = [r["preview"] for r in compared["presets"]]
            self.assertEqual(field["changes"], [])
            self.assertEqual(len(boss["changes"]), 1)
            item = next(row for row in boss["items"] if row["item_id"] == 4)
            self.assertEqual((item["additional_copies"], item["shortfall_against_observed_count"]), (1, 0))
            desired["slots"][0]["item_id"] = 0xffffffff
            self.assertEqual(quartz.preset_items([current, desired], "sky2", 3), list(range(1,7)))
            with self.assertRaisesRegex(ValueError, "character"):
                quartz.preset_items([desired], "sky2", 4)
            many = []
            for first in range(0, 70, 7):
                sample = copy.deepcopy(current)
                for i, slot in enumerate(sample["slots"]):
                    slot["item_id"] = first+i
                many.append(sample)
            with self.assertRaisesRegex(ValueError, "64"):
                quartz.preset_items(many, "sky2", 3)

    def test_planned_slots_and_inventory_observations(self):
        names = {4:"Defense 1", 310:"Twin", 311:"Twin"}
        for game in ("sky1", "sky2"):
            self.process = GeneratedProcess(game)
            self.profile = dict(id=game, sha256=self.process.layout.build)
            capture = self.snapshot([4,310])
            preset = quartz.plan_preset(capture, ["0=defense 1", "1=empty", "2=311"], names)
            self.assertEqual([s["item_id"] for s in preset["slots"][:3]], [4,0,311])
            self.assertFalse(any(k in preset for k in ("inventory", "process", "map_id", "atomic")))
            preview = quartz.preview(preset, capture)
            self.assertEqual([r["index"] for r in preview["changes"]], [0,1,2])
            self.assertTrue(all(r["after_level"] is None for r in preview["changes"]))
            self.assertEqual(quartz.preset_items([preset], game, 3)[-1], 311)
            with self.assertRaises(ValueError):
                quartz.preview(capture, preset)
            for assignments in ([], ["0=Twin"], ["0=unknown"], ["0=500"], ["-1=4"], ["x=4"],
                                ["8=4"], ["0=4", "0=empty"], ["1="]):
                with self.assertRaises(ValueError):
                    quartz.plan_preset(capture, assignments, names)
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/"Trip.json"
                quartz.save_new(path, preset)
                with self.assertRaises(FileExistsError):
                    quartz.save_new(path, capture)
                self.assertEqual(quartz.list_presets(path.parent, capture)["presets"][0]["preview"], preview)
                self.assertEqual(list(path.parent.iterdir()), [path])
            edited = quartz.plan_preset(preset, ["2=0"], names)
            self.assertNotEqual(edited["base_sha256"], preset["base_sha256"])
            self.assertEqual(len(quartz.compare(preset, edited)["changes"]), 1)

    def test_quartz_element_comparison(self):
        current = self.snapshot()
        slots = {3: [dict(slot_restriction=n) for n in (5,0,7,3,4)]}
        result = quartz.preview(current, current, definitions=slots, elements={1:7,2:7,3:6})
        self.assertEqual([r["passes_element_check"] for r in result["slot_element_checks"]],
                         [None, True, True, False, None, None, None])
        self.assertEqual(result["legality"], "unverified")

    def test_projected_duplicate_conflicts_and_unknown_lines(self):
        slots = [dict(item_id=i) for i in (40,41,42,43,44,0,999)]
        rules = {40:(1,"character"), 41:(1,"line"), 42:(1,"none"), 43:(2,"line"), 44:(2,"none")}
        labels = [dict(line_id=n) for n in (-1,0,0,1)]
        rows = quartz.preset_duplicate_checks(slots, labels, rules)
        self.assertEqual(rows[0]["conflicting_slots"], [1,2])
        self.assertEqual(rows[1]["conflicting_slots"], [2])
        self.assertTrue(rows[2]["passes_duplicate_check"])
        self.assertEqual(rows[3]["unverified_slots"], [4,6])
        self.assertIsNone(rows[3]["passes_duplicate_check"])
        self.assertIsNone(rows[5]["passes_duplicate_check"])
        self.assertIsNone(rows[6]["passes_duplicate_check"])

    @private_evidence
    def test_sky2_original_duplicate_comparison(self):
        from pn_framework_shutdown_originals_tests import bounded_run, set_stack
        from pn_meshbatch_release_originals_tests import emulator, store
        from unicorn.x86_const import (UC_X86_REG_RSP, UC_X86_REG_RDX, UC_X86_REG_RBX, UC_X86_REG_R15,
                                       UC_X86_REG_RDI, UC_X86_REG_R12, UC_X86_REG_R13, UC_X86_REG_EAX)
        fixtures = Path(__file__).parent/"fixtures"
        frozen = json.loads((fixtures/"sky2_quartz_compatibility_originals.json").read_bytes())
        lookup = json.loads((fixtures/"sky2_orbment_slot_lookup_originals.json").read_bytes())
        self.assertEqual(frozen["executable_sha256"], lookup["executable_sha256"])
        functions = {r["entry"]:r["function"] for r in frozen["fixtures"]+lookup["fixtures"]}
        base = frozen["preferred_image_base"]
        root, resource, table, heads, data, character = (0x310000000+i*0x1000 for i in range(6))
        uc = emulator(frozen, functions, [0x346cb0,0x256d10], [(base+0xc5d778,struct.pack("<Q",root))])
        uc.mem_map(root,0x7000)
        set_stack(uc)
        stack = uc.reg_read(UC_X86_REG_RSP)
        for at, value in ((root+0xf8,resource),(resource+8,table),(table+0x10,data),(table+0x20,heads)):
            store(uc,at,value)
        store(uc,table+0x2c,1,4)
        for section,(offset,stride,count) in enumerate(((0,64,7),(0x200,40,3))):
            for i,value in enumerate((offset,stride,count)):
                store(uc,heads+80*section+0x44+4*i,value,4)
        for i in range(7):
            store(uc,data+64*i,3,4)
        for i,(item,group) in enumerate(((3700,4),(3701,4),(3800,8))):
            store(uc,data+0x200+40*i,item,2)
            store(uc,data+0x202+40*i,group,1)
        cases = ((0,0,3700,1),(0,1,3701,1),(0,6,3701,2),(6,0,3800,1),(1,5,0,1),(2,0,3800,255))
        for mode,scope in enumerate(("none","character","line","character")):
            rules = {3700:(4,scope),3701:(4,"none"),3800:(8,"none")}
            for target,other,item,other_line in cases:
                uc.mem_write(character+0x22c,bytes(7*4))
                store(uc,character+0x22c+4*other,item,4)
                store(uc,data+64*target+4,1,1)
                store(uc,data+64*other+4,other_line,1)
                selected, quartz_row = data+64*target, data+0x200
                store(uc,quartz_row+8,mode,4)
                for reg,val in ((UC_X86_REG_RSP,stack),(UC_X86_REG_RDX,target),(UC_X86_REG_RBX,quartz_row),
                                (UC_X86_REG_R15,character),(UC_X86_REG_RDI,selected),(UC_X86_REG_R12,0),(UC_X86_REG_R13,3)):
                    uc.reg_write(reg,val)
                store(uc,stack+0x70,target,4)
                store(uc,stack+0x78,3700,4)
                store(uc,stack+0x60,selected)
                bounded_run(uc,base+0x346e4d,base+0x346f5b,3000)
                code = uc.reg_read(UC_X86_REG_EAX)
                slots = [dict(item_id=0) for _ in range(7)]
                slots[other]["item_id"] = item
                slots[target]["item_id"] = 3700
                labels = [dict(line_id=0) for _ in slots]
                labels[target]["line_id"] = 1
                labels[other]["line_id"] = other_line
                row = quartz.preset_duplicate_checks(slots,labels,rules)[target]
                self.assertEqual(row["passes_duplicate_check"], code in (0,4))
                if code in (1,2):
                    self.assertEqual((row["scope"],row["conflicting_slots"]), (("character","line")[code-1],[other]))

    @private_evidence
    def test_original_quartz_element_branches(self):
        from pn_framework_shutdown_originals_tests import bounded_run
        from pn_meshbatch_release_originals_tests import emulator, store
        from unicorn.x86_const import UC_X86_REG_R13, UC_X86_REG_RSI, UC_X86_REG_RDI, UC_X86_REG_RBP
        profiles = (
            ("sky1_orbment", 0x2c14d0, 0x2c15d4, 0x2c15e6, 0x2c16f1, UC_X86_REG_R13, UC_X86_REG_RSI, 0x1e),
            ("sky2_quartz", 0x346cb0, 0x346e18, 0x346e2f, 0x346e25, UC_X86_REG_RDI, UC_X86_REG_RBP, 0x2e))
        for prefix, entry, start, accepted, rejected, slot_reg, item_reg, member in profiles:
            path = Path(__file__).parent/"fixtures"/(prefix+"_compatibility_originals.json")
            frozen = json.loads(path.read_bytes())
            fn, = [r for r in frozen["fixtures"] if r["entry"] == entry]
            uc = emulator(frozen, {entry:fn["function"]}, [entry])
            base = frozen["preferred_image_base"]
            slot, item = 0x310000000, 0x320000000
            for addr, reg in ((slot, slot_reg), (item, item_reg)):
                uc.mem_map(addr, 0x1000)
                uc.reg_write(reg, addr)
            for restriction in (*range(8), 255):
                for element in (*range(8), 255):
                    store(uc, slot+6, restriction, 1)
                    store(uc, item+member, element, 1)
                    passes = restriction in (0, element)
                    bounded_run(uc, base+start, base+(accepted if passes else rejected))

    def test_refusals(self):
        self.process.change = True
        with self.assertRaisesRegex(ValueError,"changed"): self.snapshot()
        self.process.ids[0] = 3
        with self.assertRaisesRegex(ValueError,"duplicate"): self.snapshot()
        self.process.ids[0] = self.process.ids[99] = 65535
        with self.assertRaisesRegex(ValueError,"no materialized"): self.snapshot()
        self.field["battle_count"] = 1
        with self.assertRaisesRegex(ValueError,"battle"): self.snapshot()
        self.profile["sha256"] = "unknown"
        with self.assertRaisesRegex(ValueError,"Unsupported"): self.snapshot()

    def test_body_mismatch_precedes_data_reads(self):
        with patch.object(self.process,"read",return_value=b"x"):
            with self.assertRaisesRegex(ValueError,"body differs"):
                quartz.capture(self.process,self.profile,3,lambda *_:self.fail("field read"))


class OriginalConsumers(unittest.TestCase):
    @private_evidence
    def test_complete_sky2_compatibility_call(self):
        from sky2_quartz_compatibility_case import Sky2Compatibility
        labels,levels,elements,rules,restrictions,cases=compatibility_cases()
        machine=Sky2Compatibility(3,labels,levels,elements,rules,restrictions)
        for index,item,other,old,level,expected in cases:
            equipped,slot_levels=[0]*7,[level]*7
            equipped[other]=old
            self.assertEqual(machine.check(index,item,equipped,slot_levels),expected)
        self.assertEqual(machine.check(7,3700,[0]*7,[1]*7),6)
        self.assertEqual(machine.check(0,4999,[0]*7,[1]*7),7)

    @private_evidence
    def test_original_removal_empty_slot_and_return_capacity(self):
        from pn_framework_shutdown_originals_tests import bounded_run
        from pn_meshbatch_release_originals_tests import emulator, store
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RDI, UC_X86_REG_RBP, UC_X86_REG_EAX
        for game, entry, slot_read, occupied, empty, check, allowed, denied, offset, digest in (
            ("sky1",0x2c1370,0x2c13a3,0x2c13b2,0x2c14c6,0x2c1447,0x2c1475,0x2c146b,0xb8,
             "5e7da76912e1d493bea37beea0f32a10c21e4f8d1dbb3e5d803fee05de1a2b38"),
            ("sky2",0x346b50,0x346b83,0x346b92,0x346ca6,0x346c27,0x346c55,0x346c4b,0xcc,
             "10d0b880d7d7b01404603dc339d7bfabb78cb435e76f37f067b38ebb716aacb3")):
            path = Path(__file__).parent/"fixtures"/(game+"_quartz_remove_originals.json")
            frozen = json.loads(path.read_bytes())
            fn, = frozen["fixtures"]
            self.assertEqual((frozen["executable_sha256"],fn["entry"]), (quartz.LAYOUTS[game].build,entry))
            self.assertEqual(hashlib.sha256(bytes.fromhex(fn["function"]["code_hex"])).hexdigest(),digest)
            uc = emulator(frozen,{entry:fn["function"]},[entry])
            base,record = frozen["preferred_image_base"],0x310000000
            uc.mem_map(record,0x1000)
            for index in (0,quartz.LAYOUTS[game].slots-1):
                for item in (0,1,3700):
                    store(uc,record+0x22c+4*index,item,4)
                    uc.reg_write(UC_X86_REG_RAX,record)
                    uc.reg_write(UC_X86_REG_RBP,index)
                    bounded_run(uc,base+slot_read,base+(occupied if item else empty))
            uc.reg_write(UC_X86_REG_RDI,record)
            for item in (309,310,317,318,3700):
                for maximum in (1,99,65535):
                    store(uc,record,item,4)
                    store(uc,record+offset,maximum,4)
                    capacity=quartz.return_limit(item,{item:maximum})
                    for stock in (0,capacity-1,capacity):
                        uc.reg_write(UC_X86_REG_EAX,stock)
                        bounded_run(uc,base+check,base+(allowed if stock+1<=capacity else denied))

    @private_evidence
    def test_original_quartz_credit_to_an_ordinary_stack(self):
        from pn_framework_shutdown_originals_tests import bounded_run, set_stack
        from pn_meshbatch_release_originals_tests import emulator, store, value
        import unicorn.x86_const as reg
        for game,credit,start,end,rootreg,itemreg,tabreg,limit,script_manager,setup,call in (
            ("sky1",0x35d620,0x35d789,0x35d7d9,"RDI","RBX","RSI",0xb8,0x8fefc8,0x2c14af,0x2c14ba),
            ("sky2",0x43d720,0x43d89a,0x43d8e6,"RSI","RDI","RBP",0xcc,0xc60e58,0x346c8f,0x346c9a)):
            layout=quartz.LAYOUTS[game]
            folder=Path(__file__).parent/"fixtures"
            functions={}
            for operation in ("remove","credit"):
                frozen=json.loads((folder/f"{game}_quartz_{operation}_originals.json").read_bytes())
                self.assertEqual(frozen["executable_sha256"],layout.build)
                row,=frozen["fixtures"]
                functions[row["entry"]]=row["function"]
            base=frozen["preferred_image_base"]
            uc=emulator(frozen,functions,functions,[(base+script_manager,bytes(8))])
            set_stack(uc)
            manager,table=0x310000000,0x320000000
            uc.mem_map(table,0x1000)
            for item in (3700,4340):
                at=manager+layout.items+4*item
                uc.mem_map(at&~0xfff,0x1000)
                uc.reg_write(reg.UC_X86_REG_RBX,manager)
                uc.reg_write(reg.UC_X86_REG_ESI,item)
                bounded_run(uc,base+setup,base+call)
                self.assertEqual((uc.reg_read(reg.UC_X86_REG_RCX),uc.reg_read(reg.UC_X86_REG_EDX),
                                  uc.reg_read(reg.UC_X86_REG_R8D)),(manager,item,1))
                displacement=int.from_bytes(uc.mem_read(base+call+1,4),"little",signed=True)
                self.assertEqual(call+5+displacement,credit)
                for maximum in (1,99,65535):
                    store(uc,table+limit,maximum,4)
                    initial=max(0,maximum-2)
                    uc.mem_write(at,struct.pack("<HBB",initial,0x40,0x7e))
                    for i in range(1,4):
                        for register,number in ((rootreg,manager),(itemreg,item),(tabreg,table),("R14D",1)):
                            uc.reg_write(getattr(reg,"UC_X86_REG_"+register),number)
                        bounded_run(uc,base+start,base+end)
                        self.assertEqual(value(uc,at,2),min(initial+i,maximum))
                        self.assertEqual(bytes(uc.mem_read(at+2,2)),b"\x41\x7e")
                uc.mem_unmap(at&~0xfff,0x1000)

    @private_evidence
    def test_original_ordinary_inventory_acquisition_gate(self):
        from pn_framework_shutdown_originals_tests import bounded_run
        from pn_meshbatch_release_originals_tests import emulator
        import unicorn.x86_const as reg

        for game, entry, gate, allowed, hidden, digest in (
            ("sky1",0x330910,0x330a38,0x330a42,0x330aaa,
             "50a9f8fd4bd3e8b37667387ad909f39834a412d3669940ddafd08df204cd897a"),
            ("sky2",0x4056b0,0x4057d8,0x4057e2,0x40584a,
             "459b76d689eaae8b14e8e249b6825457d4809effd4be5f7feeb44a438a4fd65f"),
        ):
            layout = quartz.LAYOUTS[game]
            path = Path(__file__).parent / "fixtures" / f"{game}_inventory_acquisition_originals.json"
            frozen = json.loads(path.read_bytes())
            fn, = frozen["fixtures"]
            body = fn["function"]
            self.assertEqual((frozen["executable_sha256"], fn["entry"]), (layout.build, entry))
            self.assertEqual(hashlib.sha256(bytes.fromhex(body["code_hex"])).hexdigest(), digest)
            uc = emulator(frozen, {entry:body}, [entry])
            base, manager = frozen["preferred_image_base"], 0x310000000
            item = 3700
            record = manager + layout.items + 4*item
            uc.mem_map(record & ~0xfff, 0x1000)
            for count in (0, 7):
                for mark in (0, 1, 2, 0x80, 0xff):
                    raw = struct.pack("<HBB", count, mark, 0x7e)
                    uc.mem_write(record, raw)
                    uc.reg_write(reg.UC_X86_REG_RAX, manager)
                    uc.reg_write(reg.UC_X86_REG_RCX, item)
                    bounded_run(uc, base+gate, base+(allowed if mark&1 else hidden))
                    self.assertEqual(bytes(uc.mem_read(record, 4)), raw)

    @private_evidence
    def test_original_install_rechecks_character_before_writing_slot(self):
        from pn_framework_shutdown_originals_tests import bounded_run, set_stack
        from pn_meshbatch_release_originals_tests import emulator, store, value
        import unicorn.x86_const as reg
        cases = (
            ("sky1",0x2c11d0,0x2c12d8,0x35d530,0x8fba28,0xde9e0,0x35d920,0x2c1325,0x2c134d),
            ("sky2",0x3469b0,0x346ab8,0x43d3a0,0xc5d778,0xfa3a0,0x43dad0,0x346b05,0x346b2d))
        for game, install, second_lookup, lookup, root_slot, refresh, debit, after_debit, epilogue in cases:
            layout = quartz.LAYOUTS[game]
            functions = {}
            for fixture in ("quartz_install","quartz"):
                path = Path(__file__).parent/"fixtures"/f"{game}_{fixture}_originals.json"
                frozen = json.loads(path.read_bytes())
                self.assertEqual(frozen["executable_sha256"],layout.build)
                functions.update({r["entry"]:r["function"] for r in frozen["fixtures"]})
            base,manager,resource = frozen["preferred_image_base"],0x310000000,0x320000000
            # Start after the earlier compatibility/removal gates. Exercise the real
            # second lookup with a missing record, a direct record and a table alias.
            for mode in ("missing","direct","fallback"):
                uc = emulator(frozen,functions,(install,lookup,debit),[(base+root_slot,struct.pack("<Q",resource))])
                set_stack(uc)
                uc.mem_map(resource,0x5000)
                table,header,row = resource+0x2000,resource+0x3000,resource+0x4000
                store(uc,resource+0x10,resource+0x1000)
                store(uc,resource+0x1008,table)
                store(uc,table+0x20,header)
                store(uc,table+0x10,row)
                uc.mem_write(header+0x44,struct.pack("<III",0,64,int(mode=="fallback")))
                char,item,index,record = 12,3700,layout.slots-1,manager+layout.records
                uc.mem_map(record&~4095,0x12000)
                for n in range(100):
                    store(uc,record+n*layout.stride,65535,4)
                target = record+2*layout.stride
                if mode=="direct":
                    store(uc,target,char,4)
                if mode=="fallback":
                    store(uc,row,char,2)
                    store(uc,row+0x38,2,1)
                for register,v in (("RDI",manager),("ESI",char),("R14D",index),("EBX",item)):
                    uc.reg_write(getattr(reg,"UC_X86_REG_"+register),v)
                old = bytes(uc.mem_read(record,100*layout.stride))
                bounded_run(uc,base+second_lookup,base+(debit if mode=="missing" else refresh),1500)
                if mode=="missing":
                    self.assertEqual(bytes(uc.mem_read(record,len(old))),old)
                    self.assertEqual([uc.reg_read(r) for r in (reg.UC_X86_REG_RCX,reg.UC_X86_REG_EDX,reg.UC_X86_REG_R8D)],
                                     [manager,item,1])
                    for returned in (0,1):
                        uc.reg_write(reg.UC_X86_REG_AL,returned)
                        bounded_run(uc,base+after_debit,base+epilogue)
                        self.assertEqual(uc.reg_read(reg.UC_X86_REG_AL),1)
                else:
                    self.assertEqual(uc.reg_read(reg.UC_X86_REG_RCX),target)
                    self.assertEqual(value(uc,target+0x22c+index*4,4),item)
                    self.assertEqual(value(uc,target,4),char if mode=="direct" else 65535)

    @private_evidence
    def test_original_quartz_install_stock_and_debit(self):
        from pn_framework_shutdown_originals_tests import bounded_run, set_stack
        from pn_meshbatch_release_originals_tests import emulator
        import unicorn.x86_const as reg
        cases = (
            ("sky1",0x2c11d0,0x2c128b,0x2c129b,0x2c134b,0x2c1315,0x2c1320,0x35d920,0x35d9b2,0x35daa2,0x8fefc8),
            ("sky2",0x3469b0,0x346a6b,0x346a7b,0x346b2b,0x346af5,0x346b00,0x43dad0,0x43db62,0x43dc52,0xc60e58))
        for game, equip, gate, allowed, refused, setup, call, debit, take, end, script in cases:
            layout=quartz.LAYOUTS[game]
            frozen=json.loads((Path(__file__).parent/"fixtures"/f"{game}_quartz_install_originals.json").read_bytes())
            self.assertEqual(frozen["executable_sha256"],layout.build)
            functions={row["entry"]:row["function"] for row in frozen["fixtures"]}
            self.assertEqual(set(functions),{equip,debit})
            base=frozen["preferred_image_base"]
            uc=emulator(frozen,functions,functions,[(base+script,bytes(8))])
            set_stack(uc)
            manager=0x310000000
            for item in (3700,4340):
                at=manager+layout.items+4*item
                uc.mem_map(at&~0xfff,0x1000)
                for count in (0,1,2,99,65535):
                    uc.mem_write(at,struct.pack("<HBB",count,0xa5,0x7e))
                    uc.reg_write(reg.UC_X86_REG_RDI,manager)
                    uc.reg_write(reg.UC_X86_REG_EBX,item)
                    bounded_run(uc,base+gate,base+(allowed if count else refused))
                    bounded_run(uc,base+setup,base+call)
                    self.assertEqual((uc.reg_read(reg.UC_X86_REG_RCX),uc.reg_read(reg.UC_X86_REG_EDX),
                                      uc.reg_read(reg.UC_X86_REG_R8D)),(manager,item,1))
                    self.assertEqual(call+5+int.from_bytes(uc.mem_read(base+call+1,4),"little",signed=True),debit)
                    uc.reg_write(reg.UC_X86_REG_RSI,manager)
                    uc.reg_write(reg.UC_X86_REG_EBP,1)
                    uc.reg_write(reg.UC_X86_REG_EDI,0)
                    bounded_run(uc,base+take,base+end)
                    self.assertEqual(bytes(uc.mem_read(at,4)),struct.pack("<HBB",max(0,count-1),0xa5,0x7e))
                uc.mem_unmap(at&~0xfff,0x1000)

    @private_evidence
    def test_original_item_name_relocation_and_display_consumer(self):
        import unicorn.x86_const as reg
        from pn_framework_shutdown_originals_tests import bounded_run
        from pn_meshbatch_release_originals_tests import store, value
        from scene_actor_spatial_originals_tests import machine

        table, row, data = 0x320000000, 0x320010000, 0x320020000
        for game, offset, load, length_call, null_exit in (
                ("sky1", 0xc8, 0x3e5f70, 0x3e5f84, 0x3e5fb4),
                ("sky2", 0xe0, 0x4d4370, 0x4d4384, 0x4d43b4)):
            fixture = Path(__file__).parent / "fixtures" / f"{game}_item_name_originals.json"
            frozen = json.loads(fixture.read_bytes())
            self.assertEqual(frozen["executable_sha256"], quartz.LAYOUTS[game].build)
            base = frozen["preferred_image_base"]
            relocation = frozen["name_relocation"]
            display, = frozen["fixtures"]
            self.assertTrue(display["function"]["walk"]["complete_static_walk"])
            uc = machine(bytes.fromhex(display["function"]["code_hex"]), base+display["entry"],
                         [(base+relocation["slice_begin"], bytes.fromhex(relocation["code_hex"]))])
            uc.mem_map(table, 4096)
            uc.mem_map(row, 4096)
            store(uc, table+0x10, data)
            uc.reg_write(reg.UC_X86_REG_RBX, table)
            uc.reg_write(reg.UC_X86_REG_RDI, row)
            for name, following in ((0, 0), (33, 34), (111, 127), (901, 1157)):
                with self.subTest(game=game, name=name):
                    store(uc, row+offset, name)
                    store(uc, row+offset+8, following)
                    uc.reg_write(reg.UC_X86_REG_RBX, table)
                    uc.reg_write(reg.UC_X86_REG_R13, 0)
                    bounded_run(uc, base+relocation["slice_begin"], base+relocation["slice_end"])
                    self.assertEqual(value(uc, row+offset), data+name if name else 0)
                    self.assertEqual(value(uc, row+offset+8), data+following if following else 0)
                    uc.reg_write(reg.UC_X86_REG_RAX, row)
                    bounded_run(uc, base+load, base+(length_call if name else null_exit))
                    if name:
                        self.assertEqual(uc.reg_read(reg.UC_X86_REG_RCX), data+name)
                        self.assertEqual(uc.reg_read(reg.UC_X86_REG_RDX), 255)

    @private_evidence
    def test_original_slot_table_lookup(self):
        self.check_slot_lookup("sky1","sky1_orbment_compatibility_originals.json",0x200050,28)
        self.check_slot_lookup("sky2","sky2_orbment_slot_lookup_originals.json",0x256d10,64)

    def check_slot_lookup(self, game, fixture_name, entry, stride):
        from pn_framework_shutdown_originals_tests import bounded_run, set_stack
        from pn_meshbatch_release_originals_tests import RETURN, emulator, store
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_R8, UC_X86_REG_RSP
        path = Path(__file__).parent/"fixtures"/fixture_name
        frozen = json.loads(path.read_bytes())
        self.assertEqual(frozen["executable_sha256"], quartz.LAYOUTS[game].build)
        fn, = [f for f in frozen["fixtures"] if f["entry"] == entry]
        uc = emulator(frozen, {entry:fn["function"]}, [entry])
        set_stack(uc)
        stack = uc.reg_read(UC_X86_REG_RSP)
        table = 0x310000000
        uc.mem_map(table, 0x2000)
        heads, data, first = table+0x200, table+0x800, 0x90
        store(uc,table+0x10,data)
        store(uc,table+0x20,heads)
        store(uc,table+0x28,1,4)
        for offset, val in [(0x44,first),(0x48,stride),(0x4c,5)]:
            store(uc,heads+80+offset,val,4)
        for i, char in enumerate([3,5,3,3,5]):
            store(uc,data+first+stride*i,char,4)
        for char, index, row in [(3,0,0),(3,1,2),(3,2,3),(5,1,4),(5,2,None),(9,0,None)]:
            uc.reg_write(UC_X86_REG_RSP,stack)
            uc.reg_write(UC_X86_REG_RCX,table)
            uc.reg_write(UC_X86_REG_RDX,char)
            uc.reg_write(UC_X86_REG_R8,index)
            bounded_run(uc, frozen["preferred_image_base"]+entry, RETURN)
            self.assertEqual(uc.reg_read(UC_X86_REG_RAX), 0 if row is None else data+first+stride*row)

    @private_evidence
    def test_sky1_slot_level_gate(self):
        from pn_framework_shutdown_originals_tests import bounded_run
        from pn_meshbatch_release_originals_tests import emulator, store
        from unicorn.x86_const import UC_X86_REG_R13, UC_X86_REG_R14, UC_X86_REG_R12, UC_X86_REG_EAX
        path = Path(__file__).parent/"fixtures"/"sky1_orbment_compatibility_originals.json"
        frozen = json.loads(path.read_bytes())
        entry = 0x2c14d0
        fn, = [f for f in frozen["fixtures"] if f["entry"] == entry]
        body = bytes.fromhex(fn["function"]["code_hex"])
        self.assertEqual(hashlib.sha256(body).hexdigest(), "1ba1361b65adff9b55de3a8088f1dc9ba199978884718d62fc65cb2e588f3e50")
        base = frozen["preferred_image_base"]
        uc = emulator(frozen,{entry:fn["function"]},[entry])
        slot, record = 0x310000000,0x320000000
        uc.mem_map(slot,0x1000)
        uc.mem_map(record,0x1000)
        uc.reg_write(UC_X86_REG_R13,slot)
        uc.reg_write(UC_X86_REG_R14,record)
        for index in (0,5):
            uc.reg_write(UC_X86_REG_R12,index)
            for bypass in (0,1,255):
                store(uc,slot+7,bypass,1)
                for level in (0,1,2,0xffffffff):
                    store(uc,record+0x244+4*index,level,4)
                    passes = bool(bypass or level)
                    bounded_run(uc,base+0x2c15e6,base+(0x2c15ff if passes else 0x2c16f6))
                    if not passes:
                        self.assertEqual(uc.reg_read(UC_X86_REG_EAX),3)

    @private_evidence
    def test_sky2_quartz_level_comparison(self):
        from pn_framework_shutdown_originals_tests import bounded_run, set_stack
        from pn_meshbatch_release_originals_tests import emulator, store
        from unicorn.x86_const import UC_X86_REG_RBX, UC_X86_REG_R15, UC_X86_REG_RSP, UC_X86_REG_EAX
        path = Path(__file__).parent/"fixtures"/"sky2_quartz_compatibility_originals.json"
        frozen = json.loads(path.read_bytes())
        self.assertEqual(frozen["executable_sha256"], quartz.LAYOUTS["sky2"].build)
        entry = 0x346cb0
        fn, = frozen["fixtures"]
        self.assertEqual(fn["entry"], entry)
        raw = bytes.fromhex(fn["function"]["code_hex"])
        self.assertEqual(hashlib.sha256(raw).hexdigest(), "400cb172c259e369718f5235c4174bc0e6b5f4c05ef238ee2f15047f9d673077")
        base = frozen["preferred_image_base"]
        uc = emulator(frozen, {entry:fn["function"]}, [entry])
        set_stack(uc)
        record, item = 0x310000000, 0x320000000
        uc.mem_map(record, 0x1000)
        uc.mem_map(item, 0x1000)
        uc.reg_write(UC_X86_REG_RBX, item)
        uc.reg_write(UC_X86_REG_R15, record)
        for index in (0,6):
            store(uc, uc.reg_read(UC_X86_REG_RSP)+0x70, index, 4)
            for word in (0,1,2,3,65535):
                store(uc,item+0x10,word,2)
                for level in (0,1,2,65533,65534,0xffffffff):
                    store(uc,record+0x248+4*index,level,4)
                    eligible = level >= quartz.minimum_slot_level(word)
                    bounded_run(uc,base+0x346e2f,base+(0x346e4d if eligible else 0x346f5b))
                    if not eligible:
                        self.assertEqual(uc.reg_read(UC_X86_REG_EAX),3)

    @private_evidence
    def test_script_item_count_storage_width_and_special_range(self):
        from pn_framework_shutdown_originals_tests import set_stack
        from pn_meshbatch_release_originals_tests import RETURN, emulator, store, value
        from unicorn.x86_const import UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP
        for game,entry,root_slot,ordinary,special in (
                ("sky1",0x3b2d00,0x8fefc0,0x116724,0x1f38e0),
                ("sky2",0x49af70,0xc60e50,0x128a4c,0x20b628)):
            path=Path(__file__).parent/"fixtures"/(game+"_inventory_originals.json")
            frozen=json.loads(path.read_bytes())
            functions={row["entry"]:row["function"] for row in frozen["fixtures"]}
            base=frozen["preferred_image_base"]
            root,ctx=0x310000000,0x320000000
            layout = quartz.LAYOUTS[game]
            self.assertEqual(frozen["executable_sha256"], layout.build)
            self.assertEqual((layout.root,layout.items,layout.wide_items),(root_slot,ordinary,special))
            for rva,size,digest in (*layout.manager_bodies,layout.count_body):
                raw=bytes.fromhex(functions[rva]["code_hex"])
                self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(size,digest))
            counts=[(i*257)&0xffff if i%3 else 0 for i in range(5000)]
            special_counts=[90001+i for i in range(8)]
            ordinary_bytes=b"".join(struct.pack("<I",0xabcd0000|n) for n in counts)
            uc=emulator(frozen,functions,[entry],[(base+root_slot,struct.pack("<Q",root)),
                (root+ordinary,ordinary_bytes),(root+special,struct.pack("<8I",*special_counts))])
            uc.mem_map(ctx,0x1000)
            store(uc,ctx+0x58,ctx+0x200)
            store(uc,ctx+0x64,4,4)
            store(uc,ctx+0x70,1,4)
            store(uc,ctx+0x80,1,1)
            set_stack(uc)
            rsp=uc.reg_read(UC_X86_REG_RSP)
            counts[310:318]=special_counts
            for item,expected in enumerate(counts):
                store(uc,ctx+0x200,0x40000000+item,4)
                uc.reg_write(UC_X86_REG_RDX,ctx)
                uc.reg_write(UC_X86_REG_RSP,rsp)
                uc.emu_start(base+entry,RETURN,count=100)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP),RETURN)
                self.assertEqual(value(uc,ctx+0x14,4),0x40000000+expected)

    @private_evidence
    def test_direct_character_lookup_and_both_slot_consumers(self):
        from pn_framework_shutdown_originals_tests import bounded_run, set_stack
        from pn_meshbatch_release_originals_tests import RETURN, emulator, store, value
        from unicorn.x86_const import UC_X86_REG_RDX
        # Exercise the direct character-ID path. The Actor-context resolver
        # returns no Actor in this fixture. No original is called in a game.
        for game,member,level,lookup,actor_lookup,root_slot,first,stride,nslots in (
                ("sky1",0x3a29e0,0x3a2e50,0x35d530,0x3e0610,0x8fefc0,0x1022f8,0x298,6),
                ("sky2",0x487a70,0x487f20,0x43d3a0,0x4cd950,0xc60e50,0x1142f8,0x2a0,7)):
            frozen=json.loads((Path(__file__).parent/"fixtures"/(game+"_quartz_originals.json")).read_bytes())
            functions={row["entry"]:row["function"] for row in frozen["fixtures"]}
            layout = quartz.LAYOUTS[game]
            self.assertEqual(frozen["executable_sha256"],layout.build)
            self.assertEqual((layout.root,layout.records,layout.stride,layout.slots),(root_slot,first,stride,nslots))
            for rva,size,digest in layout.slot_bodies:
                raw=bytes.fromhex(functions[rva]["code_hex"])
                self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(size,digest))
            base=frozen["preferred_image_base"]
            root,ctx=0x310000000,0x320000000
            record=root+first+99*stride
            for command,argument,expected in ((level,0,10),(level,nslots-1,9+nslots),
                    (level,nslots,0),(member,3700,1),(member,3700+nslots-1,1),(member,3700+nslots,0)):
                uc=emulator(frozen,functions,[command,lookup],[
                    (base+root_slot,struct.pack("<Q",root)),(base+actor_lookup,bytes.fromhex("31c0c3"))])
                uc.mem_map((root+first)&~0xfff,0x12000)
                uc.mem_map(ctx,0x1000)
                store(uc,record,42,4)
                for i in range(nslots):
                    store(uc,record+0x22c+4*i,3700+i,4)
                    store(uc,record+0x22c+4*(nslots+i),10+i,4)
                store(uc,ctx+0x58,ctx+0x200)
                store(uc,ctx+0x64,8,4)
                store(uc,ctx+0x70,2,4)
                store(uc,ctx+0x80,1,1)
                store(uc,ctx+0x200,0x40000000+argument,4)
                store(uc,ctx+0x204,0x40000000+42,4)
                uc.reg_write(UC_X86_REG_RDX,ctx)
                set_stack(uc)
                bounded_run(uc,base+command,RETURN,count=2000)
                self.assertEqual(value(uc,ctx+0x14,4),0x40000000+expected,(game,command,argument))


if __name__ == "__main__":
    unittest.main()
