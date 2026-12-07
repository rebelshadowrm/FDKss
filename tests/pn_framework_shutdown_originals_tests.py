"""Replay selected Proud Nordics shutdown paths with inert external calls."""
from itertools import product
import json
from pathlib import Path
import unittest

from pn_meshbatch_release_originals_tests import RENDERER, RETURN, ROOT_SLOT, STACK, emulator, store, value
from pn_meshbatch_worker_originals_tests import pointer_words
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).parent / 'fixtures/pn_framework_shutdown_originals.json'
FRAMEWORK_STOP, CAPP_CLEANUP = 0x761100, 0x224260
APPLICATION_DTOR, JOB_DELETE, JOB_STOP = 0x775380, 0x7a4690, 0x7a49d0
FRAMEWORK_ROOT, AUDIO_ROOT, JOB_ROOT, CAPP_ROOT = 0xe26950, 0xe26958, 0xe26968, 0xd2a280
RENDER_DELETE, RENDER_STOP = 0x7e55d0, 0x7a0d20
JOB, APPLICATION, AUDIO, CHILD, REPLACEMENT = (0x200500000 + index * 0x100000 for index in range(5))


def originals():
    frozen = json.loads(FIXTURE.read_bytes())
    if (frozen['format'], frozen['version'], frozen['executable_sha256']) != (
            'fdkss.frozen_engine_evidence', 1, PROFILES['ysx_pn.exe']['sha256']):
        raise ValueError('Unexpected Proud Nordics shutdown fixture identity')
    return frozen, {row['entry']: row['function'] for row in frozen['fixtures']}


def set_stack(uc):
    from unicorn.x86_const import UC_X86_REG_RSP

    uc.mem_map(STACK, 0x2000)
    rsp = STACK + 0xff8
    store(uc, rsp, RETURN)
    uc.reg_write(UC_X86_REG_RSP, rsp)


def bounded_run(uc, start, stop, count=400):
    from unicorn.x86_const import UC_X86_REG_RIP

    uc.emu_start(start, stop, timeout=1000000, count=count)
    if uc.reg_read(UC_X86_REG_RIP) != stop:
        raise AssertionError(f'Unexpected stop at {uc.reg_read(UC_X86_REG_RIP):#x}, expected {stop:#x}')


class ProudNordicsFrameworkShutdownOriginals(unittest.TestCase):
    @private_evidence
    def test_typed_roots_and_distinct_callers(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        frozen, bodies = originals()
        self.assertTrue(all(body['walk']['complete_static_walk'] for body in bodies.values()))
        base = frozen['preferred_image_base']
        self.assertEqual({at - base: int.from_bytes(raw, 'little') - base for at, raw in pointer_words(frozen)}, {
            0xb3ebf0: 0x21f670, 0xb3ec18: CAPP_CLEANUP, 0xb70ed0: 0x775340,
            0xb719f8: 0x7855d0, 0xb72508: JOB_DELETE, 0xb75ad0: RENDER_DELETE,
        })
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        rows = {entry: decode(cs, body) for entry, body in bodies.items()}

        def check(entry, at, mnemonic, operands):
            i = rows[entry][at]
            self.assertEqual((i.mnemonic, i.op_str), (mnemonic, operands), hex(at))

        def rip_target(entry, at):
            i = rows[entry][at]
            op, = [op.mem for op in i.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
            return at + i.size + op.disp

        for load, call, clear, root in ((0x775399, 0x7753ad, 0x7753af, ROOT_SLOT),
                                        (0x7754bb, 0x7754cf, 0x7754d1, JOB_ROOT),
                                        (0x77552f, 0x775543, 0x775545, AUDIO_ROOT)):
            self.assertEqual(rip_target(APPLICATION_DTOR, load), root)
            self.assertEqual(rip_target(APPLICATION_DTOR, clear), root)
            check(APPLICATION_DTOR, call - 5, 'mov', 'edx, 1')
            check(APPLICATION_DTOR, call, 'call', 'qword ptr [rax]')
        self.assertEqual(rip_target(APPLICATION_DTOR, 0x77538a), 0xb70ed0)
        self.assertEqual(rip_target(0x774690, 0x7751b4), 0xb719f8)
        self.assertEqual(rip_target(0x774690, 0x77522a), AUDIO_ROOT)
        check(0x774690, 0x7751bb, 'mov', 'qword ptr [rax], rcx')
        check(0x774690, 0x77521e, 'mov', 'qword ptr [rax + 0x98], rsi')
        check(0x775340, 0x77534f, 'call', hex(APPLICATION_DTOR))
        check(0x21f670, 0x21f67f, 'call', '0x21f7f0')
        check(0x21f7f0, 0x21f95a, 'mov', 'rcx, rbx')
        check(0x21f7f0, 0x21f96c, 'jmp', hex(APPLICATION_DTOR))
        self.assertEqual(rip_target(0x8455f0, 0x846cef), FRAMEWORK_ROOT)
        check(0x8455f0, 0x846cf9, 'call', '0x760ad0')
        check(0x8455f0, 0x846d00, 'je', '0x846d9c')
        check(0x8455f0, 0x84712b, 'call', '0x761520')
        check(0x8455f0, 0x847157, 'test', 'r14b, r14b')
        check(0x8455f0, 0x84715a, 'je', '0x846f10')
        for at in (0x846d09, 0x847163):
            check(0x8455f0, at - 3, 'mov', 'rcx, rsi')
            check(0x8455f0, at, 'call', hex(FRAMEWORK_STOP))
        self.assertEqual(rip_target(FRAMEWORK_STOP, 0x7611ca), ROOT_SLOT)
        self.assertEqual(rip_target(FRAMEWORK_STOP, 0x7611e0), CAPP_ROOT)
        self.assertEqual(rip_target(FRAMEWORK_STOP, 0x7611ed), AUDIO_ROOT)
        self.assertEqual(rip_target(CAPP_CLEANUP, 0x224777), AUDIO_ROOT)
        check(FRAMEWORK_STOP, 0x7611db, 'call', hex(RENDER_STOP))
        check(FRAMEWORK_STOP, 0x7611ea, 'call', 'qword ptr [rax + 0x28]')
        check(CAPP_CLEANUP, 0x22427b, 'xor', 'ebp, ebp')
        check(JOB_DELETE, 0x7a46b3, 'call', hex(JOB_STOP))
        for entry, at, name in ((JOB_DELETE, 0x7a46e2, 'CloseHandle'), (JOB_STOP, 0x7a4a36, 'SetEvent'),
                                (JOB_STOP, 0x7a4a6c, '_Thrd_id'), (JOB_STOP, 0x7a4a8a, '_Thrd_join')):
            self.assertEqual(frozen['imports'][hex(rip_target(entry, at))], name)

    @private_evidence
    def test_application_calls_each_typed_delete_before_clearing_its_root(self):
        from unicorn import UC_HOOK_CODE, UC_PROT_ALL
        from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP

        frozen, bodies = originals()
        base = frozen['preferred_image_base']
        for entry in (APPLICATION_DTOR, 0x775340, 0x21f670):
            for render, jobs in product((False, True), repeat=2):
                with self.subTest(entry=hex(entry), render=render, jobs=jobs):
                    roots = {ROOT_SLOT: RENDERER if render else 0, JOB_ROOT: JOB if jobs else 0}
                    words = pointer_words(frozen) + [(base + 0xe26000, bytes(0x1000))]
                    words += [(base + target, b'\xc3') for target in (RENDER_DELETE, JOB_DELETE)]
                    uc = emulator(frozen, bodies, (entry, *[e for e in (APPLICATION_DTOR, 0x21f7f0) if e != entry]), words)
                    uc.mem_protect(base + 0xe26000, 0x1000, UC_PROT_ALL)
                    uc.mem_map(APPLICATION, 0xfc000)
                    uc.mem_map(RENDERER, 0x1000)
                    uc.mem_map(JOB, 0x1000)
                    store(uc, RENDERER, base + 0xb75ad0)
                    store(uc, JOB, base + 0xb72508)
                    for slot, receiver in roots.items():
                        store(uc, base + slot, receiver)
                    set_stack(uc)
                    uc.reg_write(UC_X86_REG_RCX, APPLICATION)
                    uc.reg_write(UC_X86_REG_RDX, 0)
                    observed = []

                    def on_delete(machine, address, _size, _):
                        return_address = value(machine, machine.reg_read(UC_X86_REG_RSP)) - base
                        observed.append((address - base, return_address, machine.reg_read(UC_X86_REG_RCX),
                                         machine.reg_read(UC_X86_REG_RDX), value(machine, base + ROOT_SLOT),
                                         value(machine, base + JOB_ROOT)))

                    def inert_member_cleanup(machine, address, size, _):
                        machine.reg_write(UC_X86_REG_RIP, address + size)

                    for target in (RENDER_DELETE, JOB_DELETE):
                        uc.hook_add(UC_HOOK_CODE, on_delete, begin=base + target, end=base + target)
                    if entry == 0x21f670:
                        for site in (0x21f858, 0x21f864, 0x21f870, 0x21f87c, 0x21f888, 0x21f8b4, 0x21f8c0,
                                     0x21f8cc, 0x21f8df, 0x21f90a, 0x21f935, 0x21f941, 0x21f949, 0x21f955):
                            uc.hook_add(UC_HOOK_CODE, inert_member_cleanup, begin=base + site, end=base + site)
                    bounded_run(uc, base + entry, RETURN)
                    expected = []
                    if render:
                        expected.append((RENDER_DELETE, 0x7753af, RENDERER, 1, RENDERER, roots[JOB_ROOT]))
                    if jobs:
                        expected.append((JOB_DELETE, 0x7754d1, JOB, 1, 0, JOB))
                    self.assertEqual(observed, expected)
                    self.assertEqual([value(uc, base + slot) for slot in roots], [0, 0])
                    self.assertEqual(value(uc, APPLICATION), base + 0xb70ed0)

    @private_evidence
    def test_window_owner_reaches_each_framework_stop_only_on_its_selected_branch(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_R14, UC_X86_REG_RIP, UC_X86_REG_RSI

        frozen, bodies = originals()
        base = frozen['preferred_image_base']
        for startup, taken in product((False, True), repeat=2):
            with self.subTest(startup=startup, taken=taken):
                start, site = (0x846cef, 0x846d09) if startup else (0x847157, 0x847163)
                bypass = 0x846d9c if startup else 0x846f10
                words = [(base + FRAMEWORK_ROOT, APPLICATION.to_bytes(8, 'little'))]
                uc = emulator(frozen, bodies, (0x8455f0,), words)
                uc.reg_write(UC_X86_REG_RSI, APPLICATION)
                uc.reg_write(UC_X86_REG_R14, int(taken))
                seen = []

                def inert_call(machine, address, size, _):
                    seen.append((address - base, machine.reg_read(UC_X86_REG_RCX)))
                    machine.reg_write(UC_X86_REG_RAX, int(taken))
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                sites = (0x846cf9, site) if startup else (site,)
                for at in sites:
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + at, end=base + at)
                bounded_run(uc, base + start, base + (site + 5 if taken else bypass))
                expected = [(0x846cf9, APPLICATION)] if startup else []
                if taken:
                    expected.append((site, APPLICATION))
                self.assertEqual(seen, expected)

    @private_evidence
    def test_framework_and_capp_recheck_audio_child_after_its_callback(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RBP, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP

        frozen, bodies = originals()
        base = frozen['preferred_image_base']
        for mode in ('empty', 'retained', 'replaced', 'cleared'):
            for entry in (FRAMEWORK_STOP, CAPP_CLEANUP):
                with self.subTest(entry=hex(entry), callback=mode):
                    words = pointer_words(frozen)
                    words.extend((base + slot, address.to_bytes(8, 'little')) for slot, address in (
                        (ROOT_SLOT, RENDERER), (JOB_ROOT, JOB), (AUDIO_ROOT, AUDIO), (CAPP_ROOT, APPLICATION)))
                    uc = emulator(frozen, bodies, (entry,), words)
                    for receiver in (APPLICATION, AUDIO, CHILD, REPLACEMENT):
                        uc.mem_map(receiver, 0x1000)
                    store(uc, APPLICATION, base + 0xb3ebf0)
                    first = 0 if mode == 'empty' else CHILD
                    second = {'empty': 0, 'retained': CHILD, 'replaced': REPLACEMENT, 'cleared': 0}[mode]
                    store(uc, AUDIO + 0x98, first)
                    observed = []
                    set_stack(uc)

                    def inert_call(machine, address, size, _):
                        site = address - base
                        receiver = machine.reg_read(UC_X86_REG_RCX)
                        flag = machine.reg_read(UC_X86_REG_RDX) & 0xff
                        if site in (0x7611db, 0x761222, 0x2247a4):
                            self.assertEqual(flag, 1)
                        observed.append((site, receiver))
                        if site in (0x76120b, 0x22478d):
                            store(machine, AUDIO + 0x98, second)
                        if site in (0x761222, 0x2247a4):
                            self.assertEqual(value(machine, AUDIO + 0x98), second)
                        machine.reg_write(UC_X86_REG_RIP, address + size)

                    if entry == FRAMEWORK_STOP:
                        start, stop = 0x7611ca, 0x76122b
                        callback, delete = 0x76120b, 0x761222
                        sites = (0x7611db, 0x7611ea, callback, delete)
                        expected = [(0x7611db, RENDERER), (0x7611ea, APPLICATION)]
                    else:
                        start, stop = 0x224777, 0x2247ad
                        callback, delete = 0x22478d, 0x2247a4
                        sites, expected = (callback, delete), []
                        uc.reg_write(UC_X86_REG_RBP, 0)
                    if first:
                        expected.append((callback, first))
                    if second:
                        expected.append((delete, second))
                    for site in sites:
                        uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                    bounded_run(uc, base + start, base + stop)
                    self.assertEqual(observed, expected)
                    self.assertEqual(value(uc, AUDIO + 0x98), 0)
                    self.assertEqual([value(uc, base + slot) for slot in (ROOT_SLOT, JOB_ROOT, AUDIO_ROOT)],
                                     [RENDERER, JOB, AUDIO])

    @private_evidence
    def test_job_stop_checks_wake_and_join_before_queue_cleanup(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RIP

        frozen, bodies = originals()
        base = frozen['preferred_image_base']
        records, events, thread = JOB + 0x400, JOB + 0x420, JOB + 0x500
        for case in ('success', 'already-stopped', 'self-join', 'join-error'):
            with self.subTest(case=case):
                uc = emulator(frozen, bodies, (JOB_STOP,))
                uc.mem_map(JOB, 0x1000)
                store(uc, JOB + 8, int(case == 'already-stopped'), 1)
                store(uc, JOB + 0x10, records)
                store(uc, JOB + 0x18, 2)
                store(uc, JOB + 0x28, events)
                store(uc, JOB + 0x90, 1, 4)
                inactive_thread = thread + 0x20
                store(uc, records, inactive_thread)
                store(uc, records + 8, thread)
                store(uc, events + 8, 77)
                store(uc, thread, 121)
                store(uc, thread + 8, 19, 4)
                set_stack(uc)
                uc.reg_write(UC_X86_REG_RCX, JOB)
                seen = []

                def inert_call(machine, address, size, _):
                    site = address - base
                    argument = machine.reg_read(UC_X86_REG_RCX)
                    self.assertEqual(value(machine, JOB + 8, 1), 1)
                    self.assertEqual(value(machine, JOB + 0x90, 4), 3)
                    if site == 0x7a4a8a:
                        self.assertEqual((value(machine, argument), value(machine, argument + 8, 4)), (121, 19))
                        argument = 121
                    if site == 0x7a4aa7:
                        self.assertEqual((value(machine, argument), value(machine, argument + 8)), (0, 0))
                    seen.append((site, argument if site != 0x7a4a6c else None))
                    result = {0x7a4a6c: 19 if case == 'self-join' else 22,
                              0x7a4a8a: int(case == 'join-error')}.get(site, 0)
                    machine.reg_write(UC_X86_REG_RAX, result)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (0x7a4a36, 0x7a4a6c, 0x7a4a8a, 0x7a4aa7, 0x7a4ac0):
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                stop = {'success': base + 0x7a4ac5, 'already-stopped': RETURN,
                        'self-join': base + 0x7a4c1b, 'join-error': base + 0x7a4c10}[case]
                bounded_run(uc, base + JOB_STOP, stop)
                expected = []
                if case != 'already-stopped':
                    expected += [(0x7a4a36, 77), (0x7a4aa7, inactive_thread), (0x7a4a6c, None)]
                if case in ('success', 'join-error'):
                    expected.append((0x7a4a8a, 121))
                if case == 'success':
                    expected += [(0x7a4aa7, thread), (0x7a4ac0, JOB + 0x28)]
                self.assertEqual(seen, expected)
                self.assertEqual(value(uc, JOB + 0x18), 0 if case == 'success' else 2)


if __name__ == '__main__':
    unittest.main()
