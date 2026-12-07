"""Generated title copies and receipt replay without an executable or game process."""
import copy
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import sky2_title_state as trace


class Memory:
    base = 0x140000000
    manager = 0x100000
    controller = 0x200000
    menu = 0x300000
    array = 0x400000
    item = 0x500000

    def __init__(self):
        self.data = {}
        self.names = {self.manager:trace.MANAGER[1], self.menu:trace.TOP_MENU[1], self.item:trace.MENU_ITEM[1]}
        self.write(self.base+0xc60e08, '<Q', self.manager)
        self.write(self.manager, '<Q', self.base+trace.MANAGER[0])
        self.write(self.manager+0x708, '<Q', self.controller)
        self.write(self.controller, '<Q', self.controller)
        for offset, entry in trace.CALLBACKS:
            self.write(self.controller+offset, '<Q', self.base+entry)
        self.write(self.controller+0x174, '<i', 0)
        self.write(self.controller+0x140, '<III', 5,5,19)
        self.write(self.controller+0x1a0, '<Q', self.menu)
        self.write(self.menu, '<Q', self.base+trace.TOP_MENU[0])
        self.write(self.menu+0xbc, '<6B', 0,0,0,0,0,1)
        self.write(self.menu+0x38, '<Q', self.array)
        self.write(self.menu+0x40, '<Q', 6)
        self.write(self.menu+0x70, '<i', 0)
        self.write(self.array, '<Q', self.item)
        self.write(self.item, '<Q', self.base+trace.MENU_ITEM[0])
        self.write(self.item+0x28, '<I', 2)

    def write(self,address,layout,*values):
        for offset, byte in enumerate(struct.pack(layout,*values)):
            self.data[address+offset] = byte

    def read(self,address,size):
        try:
            return bytes(self.data[address+offset] for offset in range(size))
        except KeyError as missing:
            raise OSError('Unmapped generated storage') from missing

    def pointer(self,address):
        return struct.unpack('<Q',self.read(address,8))[0]

    def class_name(self,address):
        return self.names.get(address)


def sample(count,source='a',words=(5,5),flags=(0,0,0,1),command=2):
    return dict(state='selection',source=source*64,snapshot=dict(phase_index=0,phase_words=[*words,count],atomic=False,
                menu=dict(flags=list(flags),item_count=6,selected_index=0,command=command)))


class Clock:
    seconds = 0

    def read(self):
        return self.seconds

    def sleep(self,seconds):
        self.seconds += seconds


class TitleStateTests(unittest.TestCase):
    def setUp(self):
        self.profile = trace.profile()
        self.memory = Memory()
        self.identity = dict(pid=7,creation_filetime=12,path='C:/Games/sora_2nd.exe',sha256=trace.EXE_SHA256,
                             image_base=self.memory.base,modules=[])

    def test_exact_copy_and_type_refusal(self):
        value = trace.capture_pair(self.memory)
        self.assertEqual(value['state'],'selection')
        self.assertEqual(len(value['source']),64)
        self.assertEqual(value['snapshot']['phase_words'],[5,5,19])
        self.assertEqual(value['snapshot']['menu']['command'],2)
        self.memory.names.pop(self.memory.item)
        value = trace.capture_pair(self.memory)
        self.assertEqual(value['state'],'selection-unavailable')
        self.assertIsNone(value['snapshot']['menu']['command'])
        self.memory.write(self.memory.controller+0x28,'<Q',0)
        self.assertEqual(trace.capture_pair(self.memory)['state'],'controller-contract-unavailable')

    def test_copy_bounds_and_missing_sources(self):
        self.memory.write(self.memory.menu+0x40,'<Q',0x100000000)
        self.memory.write(self.memory.controller+0x174,'<i',4)
        value = trace.capture_pair(self.memory)
        self.assertEqual(value['state'],'selection-unavailable')
        self.assertIsNone(value['snapshot']['phase_words'])
        self.memory.write(self.memory.controller+0x1a0,'<Q',0)
        self.assertEqual(trace.capture_pair(self.memory)['state'],'menu-absent')
        self.memory.write(self.memory.manager+0x708,'<Q',0)
        self.assertEqual(trace.capture_pair(self.memory)['state'],'controller-absent')
        self.memory.write(self.memory.base+0xc60e08,'<Q',0)
        self.assertEqual(trace.capture_pair(self.memory)['state'],'manager-absent')

    def test_unequal_pair_keeps_no_partial_copy(self):
        read = self.memory.read
        flag_offset = self.memory.menu+0xbc

        def change(address,size):
            value = read(address,size)
            if address == flag_offset:
                self.memory.write(self.memory.menu+0xc1,'<B',0)
            return value

        self.memory.read = change
        self.assertEqual(trace.capture_pair(self.memory),dict(state='transition',source=None,snapshot=None))

    def record(self,rows,*,enabled=True,identify=None,expected_creation=12,timeout=2,late=False,confirmation=False):
        clock = Clock()
        history = iter(rows)
        checks = []

        def verify():
            checks.append(True)
            if late and len(checks)==2:
                clock.sleep(timeout)

        value = trace.record(self.profile,trace.options(2,timeout,.1,enabled,confirmation),identify or (lambda: self.identity),
                             history.__next__,verify,expected_creation=expected_creation,clock=clock.read,sleep=clock.sleep)
        return value, checks

    def test_progress_resets_on_gap_stall_and_source_change(self):
        rows = [sample(1,flags=(0,1,0,0),words=(4,4)),sample(2),sample(2),sample(3,'b'),
                dict(state='transition',source=None,snapshot=None),sample(9,'b'),sample(20,'b')]
        value, checks = self.record(rows)
        self.assertEqual(value['status'],'condition-met')
        self.assertEqual(len(value['events']),len(rows))
        self.assertEqual(checks,[True,True])
        self.assertEqual(trace.audit(value,self.profile)['last']['snapshot']['phase_words'],[5,5,20])

    def test_report_rejects_wrong_streak_phase_pointer_or_timing(self):
        value, _ = self.record([sample(10),sample(11)])
        mutations = (
            lambda trial: trial['events'][1]['snapshot']['phase_words'].__setitem__(2,10),
            lambda trial: trial['events'][1].update(source='b'*64),
            lambda trial: trial['events'][1]['snapshot']['menu']['flags'].__setitem__(3,0),
            lambda trial: trial['events'][1].update(elapsed_seconds=100),
            lambda trial: trial['events'][1]['snapshot']['menu'].update(command=6),
            lambda trial: trial['events'][1]['snapshot'].update(atomic=True),
            lambda trial: trial.update(version=True),
        )
        for mutate in mutations:
            invalid = copy.deepcopy(value)
            mutate(invalid)
            with self.assertRaises(ValueError):
                trace.audit(invalid,self.profile)

    def test_absence_can_be_recorded_and_replayed_without_condition(self):
        absent = dict(state='controller-absent',source='f'*64,snapshot=None)
        value,_ = self.record([absent,absent],enabled=False)
        self.assertEqual(value['status'],'recorded')
        self.assertEqual(trace.audit(value,self.profile)['last'],dict(state=absent['state'],snapshot=None))

    def test_stale_creation_and_changed_identity_refuse(self):
        value, checks = self.record([],expected_creation=13)
        self.assertEqual(value['status'],'refused')
        self.assertEqual(checks,[])
        identities = iter([self.identity,self.identity,dict(self.identity,creation_filetime=13)])
        value, _ = self.record([sample(1)],identify=identities.__next__)
        self.assertEqual(value['status'],'refused')
        self.assertEqual(value['events'],[])

    def test_late_final_guard_cannot_pass(self):
        value,_ = self.record([sample(10),sample(11)],late=True)
        self.assertEqual(value['status'],'timed-out')
        with self.assertRaises(ValueError):
            trace.audit(value,self.profile)

    def confirmation_memory(self):
        memory = self.memory
        manager,menu = 0x600000,0x700000
        for offset,entry in trace.CONFIRMATION_CALLBACKS:
            memory.write(memory.controller+offset,'<Q',memory.base+entry)
        memory.write(memory.controller+0x140,'<III',18,18,1)
        memory.write(memory.base+0xc60e68,'<Q',manager)
        memory.write(manager,'<Q',memory.base+trace.CONFIRMATION_MANAGER[0])
        memory.names[manager] = trace.CONFIRMATION_MANAGER[1]
        memory.write(manager+0x20,'<Q',menu)
        memory.write(menu,'<Q',memory.base+trace.CONFIRMATION_MENU[0])
        memory.names[menu] = trace.CONFIRMATION_MENU[1]
        memory.write(menu+0xbc,'<6B',0,0,0,0,0,1)
        memory.write(menu+0x40,'<Q',2)
        memory.write(menu+0x70,'<i',0)
        memory.write(menu+0x139,'<2B',1,1)
        return manager,menu

    def test_confirmation_copies_only_its_own_menu_and_checks_active_latch(self):
        _,menu = self.confirmation_memory()
        title = trace.capture_pair(self.memory)
        confirmation = trace.capture_pair(self.memory,confirmation=True)
        self.assertEqual(title['snapshot']['menu']['command'],2)
        self.assertEqual(confirmation['state'],'confirmation-enabled')
        self.assertEqual(confirmation['snapshot']['menu'],dict(flags=[0,0,0,0,1],item_count=2,selected_index=0,
                                                                active=1,enable_latch=1))
        self.memory.write(menu+0x13a,'<B',0)
        self.assertEqual(trace.capture_pair(self.memory,confirmation=True)['state'],'confirmation-selection')
        self.memory.write(menu+0x70,'<i',2)
        self.assertEqual(trace.capture_pair(self.memory,confirmation=True)['state'],'selection-unavailable')

    def test_confirmation_scope_bounds_absence_types_and_callback_mismatch(self):
        manager,menu = self.confirmation_memory()
        memory = self.memory
        memory.names.pop(menu)
        self.assertEqual(trace.capture_pair(memory,confirmation=True)['state'],'confirmation-type-unavailable')
        memory.write(manager+0x20,'<Q',0)
        self.assertEqual(trace.capture_pair(memory,confirmation=True)['state'],'confirmation-absent')
        memory.names.pop(manager)
        self.assertEqual(trace.capture_pair(memory,confirmation=True)['state'],'ui-manager-type-unavailable')
        memory.write(memory.base+0xc60e68,'<Q',0)
        self.assertEqual(trace.capture_pair(memory,confirmation=True)['state'],'ui-manager-absent')
        memory.write(memory.controller+0x140,'<III',18,19,12)
        self.assertEqual(trace.capture_pair(memory,confirmation=True)['state'],'outside-confirmation-phases')
        memory.write(memory.controller+0x98,'<Q',0)
        self.assertEqual(trace.capture_pair(memory,confirmation=True)['state'],'controller-contract-unavailable')

    def test_confirmation_changed_pair_has_no_partial_data(self):
        _,menu = self.confirmation_memory()
        read = self.memory.read

        def change(address,size):
            data = read(address,size)
            if address==menu+0xbc:
                self.memory.write(menu+0xc1,'<B',0)
            return data

        self.memory.read = change
        self.assertEqual(trace.capture_pair(self.memory,confirmation=True),dict(state='transition',source=None,snapshot=None))

    def test_confirmation_condition_requires_same_row_selection_and_advancing_count(self):
        _,menu = self.confirmation_memory()
        def state(slot,count,selection):
            self.memory.write(self.memory.controller+0x174,'<i',slot)
            self.memory.write(self.memory.controller+0x140+slot*12,'<III',18,18,count)
            self.memory.write(menu+0x70,'<i',selection)
            return trace.capture_pair(self.memory,confirmation=True)

        rows = [state(0,0,0),state(0,2,0),state(1,3,0),state(1,4,1),state(1,4,1),
                dict(state='transition',source=None,snapshot=None),state(1,8,1),state(1,11,1)]
        value,checks = self.record(rows,confirmation=True)
        summary = trace.audit(value,self.profile)
        self.assertEqual((value['version'],value['options']['confirmation'],value['status']),(2,True,'condition-met'))
        self.assertEqual(checks,[True,True])
        self.assertEqual(len(value['events']),len(rows))
        self.assertEqual(summary['last']['snapshot']['phase_words'],[18,18,11])

    def test_confirmation_receipt_refuses_shape_and_mode_mismatches(self):
        self.confirmation_memory()
        first = trace.capture_pair(self.memory,confirmation=True)
        self.memory.write(self.memory.controller+0x148,'<I',2)
        second = trace.capture_pair(self.memory,confirmation=True)
        value,_ = self.record([first,second],confirmation=True)
        for mutate in (
            lambda receipt: receipt.update(version=1),
            lambda receipt: receipt['options'].pop('confirmation'),
            lambda receipt: receipt['options'].update(confirmation=1),
            lambda receipt: receipt['events'][-1]['snapshot']['menu'].update(enable_latch=0),
            lambda receipt: receipt['events'][-1]['snapshot']['menu'].update(command=0),
            lambda receipt: receipt['events'][-1]['snapshot']['phase_words'].__setitem__(0,17),
            lambda receipt: receipt['events'][-1].update(state='confirmation-selection'),
        ):
            invalid = copy.deepcopy(value)
            mutate(invalid)
            with self.assertRaises(ValueError):
                trace.audit(invalid,self.profile)

    def test_confirmation_records_explicit_outside_phase_and_refuses_stale_creation(self):
        self.confirmation_memory()
        self.memory.write(self.memory.controller+0x140,'<III',5,5,29)
        row = trace.capture_pair(self.memory,confirmation=True)
        value,_ = self.record([row,row],enabled=False,confirmation=True)
        self.assertEqual(value['status'],'recorded')
        self.assertEqual(trace.audit(value,self.profile)['last']['state'],'outside-confirmation-phases')
        invalid,guard_checks = self.record([],expected_creation=13,confirmation=True)
        self.assertEqual(invalid['status'],'refused')
        self.assertEqual(guard_checks,[])

    def test_original_pin_digests_have_exact_sha256_width(self):
        pins = trace.ORIGINAL_RANGES+trace.CONFIRMATION_RANGES+(trace.DISPATCH_WORDS,)
        self.assertEqual(len({entry for entry,_,_ in pins}),len(pins))
        for entry,size,sha256 in pins:
            with self.subTest(entry=hex(entry)):
                self.assertGreater(size,0)
                self.assertRegex(sha256,r'\A[0-9a-f]{64}\Z')


if __name__ == '__main__':
    unittest.main()
