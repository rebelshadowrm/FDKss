"""Replay the selected Proud Nordics Audio publication and release paths."""
from itertools import product
import json
from pathlib import Path
import struct
import unittest

from pn_framework_shutdown_originals_tests import AUDIO, AUDIO_ROOT, CHILD, REPLACEMENT, bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, STACK, emulator, store, value
from pn_meshbatch_worker_originals_tests import pointer_words
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).parent / 'fixtures/pn_audio_child_originals.json'
CAPP_START, AUDIO_START, AUDIO_DELETE, FACTORY, CAST_CONSUMER = 0x21f980, 0x785650, 0x7855d0, 0x787690, 0x8282d0
AUDIO_TABLE, SINGLETON_TABLE, CHILD_TABLE, CALLBACK_TABLE = 0xb719f8, 0xb719e8, 0xb78908, 0xb788d8
CHILD_DELETE, CHILD_START, CHILD_STOP = 0x816bd0, 0x816c20, 0x816dd0
ALLOCATOR_ROOT, CHILD_FIELD, CHILD_SIZE = 0xe26930, AUDIO + 0x98, 0x10c0
STOP_RECORDS = (4, 5, 7, 3, 6, 0)
STOP_INDEX_DATA = 0xb7fc70


def originals():
    frozen = json.loads(FIXTURE.read_bytes())
    if (frozen['format'], frozen['version'], frozen['executable_sha256']) != (
            'fdkss.frozen_engine_evidence', 1, PROFILES['ysx_pn.exe']['sha256']):
        raise ValueError('Unexpected Proud Nordics Audio fixture identity')
    return frozen, {row['entry']: row['function'] for row in frozen['fixtures']}


class ProudNordicsAudioChildOriginals(unittest.TestCase):
    @private_evidence
    def test_startup_factory_cleanup_and_cast_have_exact_typed_edges(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        frozen, bodies = originals()
        self.assertTrue(all(body['walk']['complete_static_walk'] for body in bodies.values()))
        base = frozen['preferred_image_base']
        words = {at - base: raw for at, raw in pointer_words(frozen)}

        def raw(at, size):
            return b''.join(words[rva] for rva in range(at, at + size, 8))[:size]

        def pointer(at):
            return int.from_bytes(raw(at, 8), 'little') - base

        def class_name(rva):
            return raw(rva + 16, 48).split(b'\0', 1)[0].decode('ascii')

        for table, descriptor, name, entries in (
            (SINGLETON_TABLE, 0xcdfce8, '.?AV?$Singleton@VAudio@audio@fdk@@@fdk@@', (0x787780,)),
            (AUDIO_TABLE, 0xcdfd28, '.?AVAudio@audio@fdk@@', (AUDIO_DELETE, FACTORY)),
            (CHILD_TABLE, 0xce21b0, '.?AVAudioImpl_XAudio2@audio@fdk@@', (CHILD_DELETE, CHILD_START, CHILD_STOP)),
            (CALLBACK_TABLE, 0xce2220, '.?AVFDKXAudio2EngineCallback@audio@fdk@@', (0x2ca50,)),
        ):
            locator = pointer(table - 8)
            signature, offset, displacement, type_rva, _, self_rva = struct.unpack('<6I', raw(locator, 24))
            self.assertEqual((signature, offset, displacement, type_rva, self_rva), (1, 0, 0, descriptor, locator))
            self.assertEqual(class_name(descriptor), name)
            self.assertEqual(tuple(pointer(table + index * 8) for index in range(len(entries))), entries)

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        rows = {entry: decode(cs, body) for entry, body in bodies.items()}

        def check(entry, at, mnemonic, operands):
            instruction = rows[entry][at]
            self.assertEqual((instruction.mnemonic, instruction.op_str), (mnemonic, operands), hex(at))

        def rip_target(entry, at):
            instruction = rows[entry][at]
            operand, = [op.mem for op in instruction.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
            return at + instruction.size + operand.disp

        self.assertEqual(rip_target(CAPP_START, 0x221262), AUDIO_ROOT)
        check(CAPP_START, 0x22125b, 'lea', 'rdx, [rbp + 0x340]')
        check(CAPP_START, 0x221269, 'call', hex(AUDIO_START))
        check(CAPP_START, 0x220189, 'mov', 'qword ptr [rbp + 0x98], rsi')
        for at, mnemonic, operands in (
            (0x785677, 'cmp', 'qword ptr [rcx + 0x98], 0'),
            (0x785878, 'call', 'qword ptr [rax + 8]'),
            (0x78587b, 'mov', 'qword ptr [rdi + 0x98], rax'),
            (0x78588e, 'lea', 'rdx, [rdi + 8]'),
            (0x785895, 'call', 'r8'),
            (0x7858af, 'call', 'qword ptr [rax + 0x10]'),
            (0x7858c6, 'call', 'qword ptr [rax]'),
            (0x7858c8, 'mov', 'qword ptr [rdi + 0x98], 0'),
        ):
            check(AUDIO_START, at, mnemonic, operands)
        self.assertEqual(rip_target(FACTORY, 0x7876dc), CHILD_TABLE)
        self.assertEqual(rip_target(FACTORY, 0x787719), CALLBACK_TABLE)
        check(CHILD_DELETE, 0x816be9, 'call', hex(CHILD_STOP))
        self.assertEqual(rip_target(CHILD_STOP, 0x816de2), STOP_INDEX_DATA)
        self.assertEqual(struct.unpack('<4I', raw(STOP_INDEX_DATA, 16)), STOP_RECORDS[:4])
        check(CHILD_STOP, 0x816df6, 'mov', 'qword ptr [rsp + 0x30], 6')
        check(CHILD_STOP, 0x816e02, 'movsxd', 'rdi, dword ptr [rsp + rsi*4 + 0x20]')
        check(CHILD_STOP, 0x816e1e, 'cmp', 'qword ptr [rbp + 8], -1')
        check(CHILD_STOP, 0x816e84, 'mov', 'qword ptr [rbp + 8], 0xffffffffffffffff')
        check(CHILD_STOP, 0x816e8c, 'mov', 'rcx, qword ptr [rdi + 0xdc0]')
        check(CHILD_STOP, 0x816ea2, 'mov', 'qword ptr [rdi + 0xdc0], r14')
        check(CHILD_STOP, 0x816eac, 'cmp', 'rsi, 6')
        for site, name in ((0x816e65, 'SetEvent'), (0x816e74, 'WaitForSingleObject'), (0x816e7e, 'CloseHandle'),
                           (0x816ebf, 'CloseHandle'), (0x816ed2, 'CloseHandle'), (0x816ee5, 'CloseHandle'),
                           (0x816ef8, 'CloseHandle'), (0x816f0b, 'CloseHandle')):
            self.assertEqual(frozen['imports'][hex(rip_target(CHILD_STOP, site))], name)
        self.assertEqual(rip_target(CAST_CONSUMER, 0x8283f3), AUDIO_ROOT)
        check(CAST_CONSUMER, 0x8283fa, 'mov', 'rcx, qword ptr [rcx + 0x98]')
        check(CAST_CONSUMER, 0x82841e, 'call', '0xa6a4cd')
        check(CAST_CONSUMER, 0x828436, 'mov', 'r10, qword ptr [rax + 0x1090]')
        self.assertEqual(class_name(rip_target(CAST_CONSUMER, 0x828415)), '.?AVAudioImpl@audio@fdk@@')
        self.assertEqual(rip_target(CAST_CONSUMER, 0x82840a), 0xce21b0)
        thunk, = cs.disasm(raw(0xa6a4cd, 6), 0xa6a4cd)
        self.assertEqual((thunk.mnemonic, thunk.operands[0].mem.base), ('jmp', X86_REG_RIP))
        iat = thunk.address + thunk.size + thunk.operands[0].mem.disp
        self.assertEqual((iat, frozen['imports'][hex(iat)]), (0xa8ebb0, '__RTDynamicCast'))

    @private_evidence
    def test_startup_publishes_factory_result_and_rechecks_failed_child(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_RAX, UC_X86_REG_RBP, UC_X86_REG_RCX,
                                      UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP)

        frozen, bodies = originals()
        base = frozen['preferred_image_base']
        for custom, mode in product((False, True), ('existing', 'null', 'success', 'failed', 'replaced', 'cleared')):
            with self.subTest(custom_allocator=custom, outcome=mode):
                words = pointer_words(frozen) + [(base + AUDIO_ROOT, AUDIO.to_bytes(8, 'little')),
                                                 (base + ALLOCATOR_ROOT, int(custom).to_bytes(8, 'little'))]
                uc = emulator(frozen, bodies, (CAPP_START, AUDIO_START, FACTORY), words)
                uc.mem_map(AUDIO, 0x1000)
                uc.mem_map(CHILD, 0x2000)
                uc.mem_map(REPLACEMENT, 0x1000)
                uc.mem_write(CHILD, b'\xa5' * CHILD_SIZE)
                store(uc, AUDIO, base + AUDIO_TABLE)
                store(uc, REPLACEMENT, base + CHILD_TABLE)
                store(uc, CHILD_FIELD, REPLACEMENT if mode == 'existing' else 0)
                set_stack(uc)
                uc.reg_write(UC_X86_REG_RSP, uc.reg_read(UC_X86_REG_RSP) - 8)
                uc.reg_write(UC_X86_REG_RBP, STACK + 0x200)
                expected_after_stop = {'failed': CHILD, 'cleared': 0, 'replaced': REPLACEMENT}.get(mode)
                allocate = 0x7876a5 if custom else 0x7876ac
                observed = []

                def inert_call(machine, address, size, _):
                    site = address - base
                    rcx = machine.reg_read(UC_X86_REG_RCX)
                    rdx = machine.reg_read(UC_X86_REG_RDX)
                    r8 = machine.reg_read(UC_X86_REG_R8)
                    if site == 0x7856a6:
                        self.assertEqual(value(machine, CHILD_FIELD), REPLACEMENT)
                    elif site == allocate:
                        self.assertEqual((rcx, value(machine, CHILD_FIELD)), (CHILD_SIZE, 0))
                        machine.reg_write(UC_X86_REG_RAX, 0 if mode == 'null' else CHILD)
                    elif site == 0x7876ce:
                        self.assertEqual((rcx, rdx, r8), (CHILD, 0, CHILD_SIZE))
                        machine.mem_write(CHILD, bytes(CHILD_SIZE))
                    elif site in (0x7876d6, 0x78775d):
                        self.assertEqual((rcx, value(machine, CHILD_FIELD)), (CHILD, 0))
                    elif site == 0x785895:
                        self.assertEqual((rcx, rdx, r8), (CHILD, AUDIO + 8, base + CHILD_START))
                        self.assertEqual(value(machine, CHILD_FIELD), CHILD)
                        machine.reg_write(UC_X86_REG_RAX, int(mode == 'success'))
                    elif site == 0x7858af:
                        self.assertEqual((rcx, value(machine, CHILD_FIELD)), (CHILD, CHILD))
                        self.assertEqual(value(machine, machine.reg_read(UC_X86_REG_RAX) + 16), base + CHILD_STOP)
                        store(machine, CHILD_FIELD, expected_after_stop)
                    elif site == 0x7858c6:
                        self.assertEqual((rcx, rdx, value(machine, CHILD_FIELD)), (expected_after_stop, 1, expected_after_stop))
                        self.assertEqual(value(machine, machine.reg_read(UC_X86_REG_RAX)), base + CHILD_DELETE)
                    observed.append(site)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                config_calls = [0x7856bf, 0x785711, 0x785738, 0x785747]
                constructor_calls = [0x7876ce, 0x7876d6, 0x78775d]
                sites = [0x7856a6, 0x7876a5, 0x7876ac, 0x785895, 0x7858af, 0x7858c6] + config_calls + constructor_calls
                for site in sites:
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                bounded_run(uc, base + 0x22125b, base + 0x22126e, count=1200)
                expected = [0x7856a6] if mode == 'existing' else config_calls + [allocate]
                if mode not in ('existing', 'null'):
                    expected += constructor_calls + [0x785895]
                    self.assertEqual(value(uc, CHILD), base + CHILD_TABLE)
                    self.assertEqual(value(uc, CHILD + 0x1098), base + CALLBACK_TABLE)
                    self.assertEqual([value(uc, CHILD + 0xd90 + i * 0x40 + 0x28) for i in range(12)], [13] * 12)
                    self.assertEqual([value(uc, CHILD + at, 4) for at in (0x10b0, 0x10b4, 0x10b8)], [0x3f800000, 2, 0xbb80])
                if expected_after_stop is not None:
                    expected.append(0x7858af)
                    if expected_after_stop:
                        expected.append(0x7858c6)
                self.assertEqual(observed, expected)
                self.assertEqual(value(uc, CHILD_FIELD), {'success': CHILD, 'existing': REPLACEMENT}.get(mode, 0))
                self.assertEqual(uc.reg_read(UC_X86_REG_RAX) & 0xff, int(mode == 'success'))

    @private_evidence
    def test_audio_delete_rechecks_child_before_subobject_cleanup_and_sized_delete(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP

        frozen, bodies = originals()
        base = frozen['preferred_image_base']
        for flag, mode in product(range(4), ('empty', 'retained', 'replaced', 'cleared')):
            with self.subTest(flag=flag, callback=mode):
                uc = emulator(frozen, bodies, (AUDIO_DELETE,), pointer_words(frozen))
                for receiver in (AUDIO, CHILD, REPLACEMENT):
                    uc.mem_map(receiver, 0x1000)
                for receiver in (CHILD, REPLACEMENT):
                    store(uc, receiver, base + CHILD_TABLE)
                first = 0 if mode == 'empty' else CHILD
                second = {'empty': 0, 'retained': CHILD, 'replaced': REPLACEMENT, 'cleared': 0}[mode]
                store(uc, CHILD_FIELD, first)
                set_stack(uc)
                uc.reg_write(UC_X86_REG_RCX, AUDIO)
                uc.reg_write(UC_X86_REG_RDX, flag)
                observed = []

                def inert_call(machine, address, size, _):
                    site = address - base
                    receiver = machine.reg_read(UC_X86_REG_RCX)
                    observed.append((site, receiver, value(machine, CHILD_FIELD), value(machine, AUDIO)))
                    if site == 0x7855f8:
                        store(machine, CHILD_FIELD, second)
                    if site in (0x78560f, 0x78563d):
                        self.assertEqual(machine.reg_read(UC_X86_REG_RDX), 1 if site == 0x78560f else 0xa0)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (0x7855f8, 0x78560f, 0x785620, 0x78563d):
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                expected = []
                if first:
                    expected.append((0x7855f8, first, first, base + AUDIO_TABLE))
                if second:
                    expected.append((0x78560f, second, second, base + AUDIO_TABLE))
                expected.append((0x785620, AUDIO + 8, 0, base + AUDIO_TABLE))
                if flag & 1:
                    expected.append((0x78563d, AUDIO, 0, base + SINGLETON_TABLE))
                bounded_run(uc, base + AUDIO_DELETE, RETURN)
                self.assertEqual(observed, expected)
                self.assertEqual(value(uc, CHILD_FIELD), 0)
                self.assertEqual(value(uc, AUDIO), base + SINGLETON_TABLE)
                self.assertEqual(uc.reg_read(UC_X86_REG_RAX), AUDIO)

    @private_evidence
    def test_child_delete_visits_six_workers_and_clears_handles_in_order(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP

        frozen, bodies = originals()
        base = frozen['preferred_image_base']
        worker_base = 0x201000000
        workers = [worker_base + index * 0x1000 for index in range(12)]
        slots = [CHILD + 0xdc0 + index * 0x40 for index in range(12)]
        invalid_handle = 0xffffffffffffffff
        event_offsets = {3: 0x28, 4: 0x38, 5: 0x38, 6: 0x30, 7: 0x40}
        close_sites = (0x816ebf, 0x816ed2, 0x816ee5, 0x816ef8, 0x816f0b)
        cases = product((0, 1), (0, 0xffffffff), ('absent', 'stopped', 'running', 'replaced', 'cleared'))
        for flag, wait_result, mode in cases:
            with self.subTest(flag=flag, wait_result=wait_result, workers=mode):
                uc = emulator(frozen, bodies, (CHILD_DELETE, CHILD_STOP), pointer_words(frozen))
                uc.mem_map(CHILD, 0x2000)
                uc.mem_map(worker_base, len(workers) * 0x1000)
                uc.mem_map(REPLACEMENT, 0x1000)
                store(uc, REPLACEMENT, base + CHILD_TABLE)
                store(uc, REPLACEMENT + 8, 0xbad)
                tail_handles = {} if mode == 'absent' else {offset: 0xa00 + offset for offset in range(0x20, 0x48, 8)}
                for offset, handle in tail_handles.items():
                    store(uc, CHILD + offset, handle)
                if tail_handles:
                    store(uc, CHILD + 0x10, 0x7000)
                for index, (worker, slot) in enumerate(zip(workers, slots)):
                    store(uc, worker, base + CHILD_TABLE)
                    handle = invalid_handle if mode == 'stopped' and index in STOP_RECORDS else 0x900 + index
                    store(uc, worker + 8, handle)
                    store(uc, slot, 0 if mode == 'absent' and index in STOP_RECORDS else worker)
                    store(uc, slot + 8, 23, 4)
                    store(uc, slot - 8, index if index else 8, 4)
                set_stack(uc)
                uc.reg_write(UC_X86_REG_RCX, CHILD)
                uc.reg_write(UC_X86_REG_RDX, flag)
                observed = []

                def inert_call(machine, address, size, _):
                    site = address - base
                    rcx = machine.reg_read(UC_X86_REG_RCX)
                    observed.append((site, rcx))
                    if site == 0x816e74:
                        self.assertEqual(machine.reg_read(UC_X86_REG_RDX), 0xffffffff)
                        self.assertEqual(value(machine, slots[rcx - 0x900] + 8, 4), 1)
                        machine.reg_write(UC_X86_REG_RAX, wait_result)
                    elif site == 0x816e7e:
                        index = rcx - 0x900
                        self.assertEqual(value(machine, workers[index] + 8), rcx)
                        if index == STOP_RECORDS[0] and mode in ('replaced', 'cleared'):
                            store(machine, slots[index], REPLACEMENT if mode == 'replaced' else 0)
                    elif site == 0x816ea0:
                        self.assertEqual(machine.reg_read(UC_X86_REG_RDX), 1)
                        self.assertEqual(value(machine, rcx + 8), 0xbad if rcx == REPLACEMENT else invalid_handle)
                    elif site in close_sites:
                        offset = 0x20 + close_sites.index(site) * 8
                        self.assertEqual(value(machine, CHILD + offset), rcx)
                    elif site == 0x816bf1:
                        self.assertEqual(value(machine, CHILD), base + CHILD_TABLE)
                        self.assertEqual([value(machine, slots[index]) for index in STOP_RECORDS], [0] * len(STOP_RECORDS))
                    elif site == 0x816c04:
                        self.assertEqual(machine.reg_read(UC_X86_REG_RDX), CHILD_SIZE)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                sites = (0x816e65, 0x816e74, 0x816e7e, 0x816ea0, 0x816f1f, 0x816f29, 0x816f37, 0x816bf1, 0x816c04)
                for site in (*sites, *close_sites):
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                bounded_run(uc, base + CHILD_DELETE, RETURN, count=900)

                expected = []
                for index in STOP_RECORDS:
                    if mode == 'absent':
                        continue
                    if mode != 'stopped':
                        if index in event_offsets:
                            expected.append((0x816e65, tail_handles[event_offsets[index]]))
                        expected.extend(((0x816e74, 0x900 + index), (0x816e7e, 0x900 + index)))
                    receiver = workers[index]
                    if index == STOP_RECORDS[0]:
                        receiver = {'replaced': REPLACEMENT, 'cleared': 0}.get(mode, receiver)
                    if receiver:
                        expected.append((0x816ea0, receiver))
                expected.extend(zip(close_sites, tail_handles.values()))
                expected.extend(((0x816f1f, CHILD + 0x2a0), (0x816f29, CHILD + 0x320)))
                if tail_handles:
                    expected.append((0x816f37, 0x7000))
                expected.append((0x816bf1, CHILD))
                if flag:
                    expected.append((0x816c04, CHILD))
                self.assertEqual(observed, expected)
                for index, (worker, slot) in enumerate(zip(workers, slots)):
                    selected = index in STOP_RECORDS
                    self.assertEqual(value(uc, slot), 0 if selected else worker)
                    self.assertEqual(value(uc, slot + 8, 4), 1 if selected and mode not in ('absent', 'stopped') else 23)
                    self.assertEqual(value(uc, worker + 8), invalid_handle if selected and mode != 'absent' else 0x900 + index)
                for offset in (0x10, *range(0x20, 0x48, 8)):
                    self.assertEqual(value(uc, CHILD + offset), 0)
                self.assertEqual(uc.reg_read(UC_X86_REG_RAX), CHILD)


if __name__ == '__main__':
    unittest.main()
