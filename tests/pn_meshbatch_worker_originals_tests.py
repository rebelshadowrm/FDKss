"""Check the selected Proud Nordics original renderer worker lifecycle paths."""
import hashlib
import json
from pathlib import Path
import unittest

from checked_emulation import bounded_run
from pn_meshbatch_release_originals_tests import MESH, RENDERER, ROOT_SLOT, STACK, emulator, original, store, value
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).parent / 'fixtures/pn_meshbatch_worker_originals.json'
DEFINITION, HEAP = 0x200500000, 0x200600000
WAKE_HANDLE, ACK_HANDLE, THREAD_HANDLE, THREAD_ID = 0x1234, 0x5678, 0x6789, 31
WORKER = 0x7a1410
FRAME = 0x7ebdb0
STOP = 0x7a0d20


def worker_original():
    fixture = json.loads(FIXTURE.read_bytes())
    frozen = fixture['frozen']
    if (fixture['format'], fixture['version'], frozen['executable_sha256']) != (
            'fdkss.proud-nordics-render-worker-originals', 1, PROFILES['ysx_pn.exe']['sha256']):
        raise ValueError('Unexpected Proud Nordics worker fixture identity')
    return frozen, {r['entry']: r['function'] for r in frozen['fixtures']}, fixture['bounded_forwarder']


def pointer_words(frozen):
    return [(frozen['preferred_image_base'] + row['rva'], bytes.fromhex(row['code_hex']))
            for row in frozen['pointer_words']]


class ProudNordicsMeshBatchWorkerOriginals(unittest.TestCase):
    @private_evidence
    def test_exact_worker_body_slots_events_and_shutdown_callers(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        frozen, functions, forwarder = worker_original()
        base = frozen['preferred_image_base']
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        rows = {entry: decode(cs, body) for entry, body in functions.items()}
        words = {at - base: int.from_bytes(raw, 'little') - base for at, raw in pointer_words(frozen)}
        self.assertEqual(words, {0xb75ba8: FRAME, 0xb72070: 0x7a1640, 0xb72078: 0x7a1640, 0xb72080: 0xbe860})
        self.assertEqual(0xb75ba8 - 0xb75ad0, 27 * 8)
        code = bytes.fromhex(forwarder['code_hex'])
        self.assertFalse(forwarder['complete_function'])
        self.assertEqual(hashlib.sha256(code).hexdigest(), forwarder['body_sha256'])
        self.assertEqual(words[forwarder['anchor_word']], forwarder['entry_rva'])
        self.assertEqual([(i.mnemonic, i.op_str) for i in cs.disasm(code, forwarder['entry_rva'])],
                         [('mov', 'rax, qword ptr [rcx + 8]'), ('mov', 'rcx, qword ptr [rcx + 0x10]'), ('jmp', 'rax')])

        def rip_target(entry, at):
            ins = rows[entry][at]
            op, = [o.mem for o in ins.operands if o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP]
            return at + ins.size + op.disp

        def imported(entry, at, name):
            self.assertEqual(frozen['imports'][hex(rip_target(entry, at))], name)

        def check(entry, at, mnemonic, operands):
            ins = rows[entry][at]
            self.assertEqual((ins.mnemonic, ins.op_str), (mnemonic, operands), hex(at))

        imported(0x7a00a0, 0x7a099a, 'CreateEventA')
        check(0x7a00a0, 0x7a09a0, 'mov', 'qword ptr [rsi + 0xea668], rax')
        imported(0x7a00a0, 0x7a09b5, 'CreateEventA')
        check(0x7a00a0, 0x7a09bb, 'mov', 'qword ptr [rsi + 0xea670], rax')
        self.assertEqual(rip_target(0x7a00a0, 0x7a0a4d), 0xb72070)
        self.assertEqual(rip_target(0x7a00a0, 0x7a0a59), WORKER)
        check(0x7a00a0, 0x7a0a60, 'mov', 'qword ptr [rsp + 0x68], rax')
        check(0x7a00a0, 0x7a0a65, 'mov', 'qword ptr [rsp + 0x70], rsi')
        check(0x7a00a0, 0x7a0a9e, 'lea', 'rcx, [rsi + 0xea658]')
        check(0x7a00a0, 0x7a0aac, 'call', '0x7d1320')
        self.assertEqual(rip_target(0x7d1320, 0x7d13b0), 0x7d14b0)
        imported(0x7d1320, 0x7d13bb, '_beginthreadex')
        check(0x7d14b0, 0x7d14cc, 'call', 'qword ptr [rax + 0x10]')
        imported(WORKER, 0x7a1425, 'GetCurrentThreadId')
        check(WORKER, 0x7a142b, 'mov', 'dword ptr [rsi + 0xea648], eax')
        check(WORKER, 0x7a1455, 'mov', 'rcx, qword ptr [rsi + 0xea668]')
        imported(WORKER, 0x7a145c, 'WaitForSingleObject')
        check(WORKER, 0x7a14fa, 'mov', 'rcx, qword ptr [rsi + 0xea670]')
        imported(WORKER, 0x7a1501, 'SetEvent')
        imported(FRAME, 0x7ebdf9, 'SetEvent')
        self.assertEqual(rip_target(0x761100, 0x7611ca), ROOT_SLOT)
        check(0x761100, 0x7611d6, 'mov', 'dl, 1')
        check(0x761100, 0x7611d8, 'mov', 'rcx, r14')
        check(0x761100, 0x7611db, 'call', '0x7a0d20')
        imported(STOP, 0x7a0d44, 'SetEvent')
        imported(STOP, 0x7a0d78, '_Thrd_join')
        check(0x7e55d0, 0x7e562e, 'lea', 'rcx, [rbx + 0x40]')
        check(0x7e55d0, 0x7e5635, 'call', '0x79fff0')
        check(0x79fff0, 0x79fff9, 'mov', 'rcx, qword ptr [rcx + 0xea630]')
        imported(0x79fff0, 0x7a0005, 'CloseHandle')
        check(0x79fff0, 0x7a0016, 'mov', 'rcx, qword ptr [rbx + 0xea628]')
        imported(0x79fff0, 0x7a0022, 'CloseHandle')
        imported(0x79fff0, 0x7a005d, '_Thrd_join')

    @private_evidence
    def test_thread_creation_copies_callback_and_receiver_then_publication_forwards_them(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_R9, UC_X86_REG_R14, UC_X86_REG_RAX,
                                      UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RDX, UC_X86_REG_RIP,
                                      UC_X86_REG_RSI, UC_X86_REG_RSP)

        frozen, functions, forwarder = worker_original()
        base = frozen['preferred_image_base']
        clone, = frozen['leaf_sequences']
        words = [*pointer_words(frozen), (base + clone['entry'], bytes.fromhex(clone['code_hex'])),
                 (base + forwarder['entry_rva'], bytes.fromhex(forwarder['code_hex']))]
        uc = emulator(frozen, functions, (0x7d1320, 0x7d14b0, WORKER), words)
        uc.mem_map(RENDERER, 0xeb000)
        for address in (STACK, DEFINITION, HEAP):
            uc.mem_map(address, 0x1000)
        holder = DEFINITION + 0x100
        store(uc, DEFINITION + 0x38, holder)
        store(uc, holder, base + 0xb72070)
        store(uc, holder + 8, base + WORKER)
        store(uc, holder + 0x10, RENDERER)
        publication = RENDERER + 0xea658
        for register, expected in ((UC_X86_REG_RAX, HEAP), (UC_X86_REG_RSI, DEFINITION),
                                   (UC_X86_REG_RSP, STACK + 0x800), (UC_X86_REG_R14, publication), (UC_X86_REG_RDI, 0)):
            uc.reg_write(register, expected)

        def inert_start(machine, address, size, _):
            self.assertEqual([machine.reg_read(r) for r in (UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_R8, UC_X86_REG_R9)],
                             [0, 0, base + 0x7d14b0, HEAP])
            rsp = machine.reg_read(UC_X86_REG_RSP)
            self.assertEqual(value(machine, rsp + 0x20, 4), 0)
            store(machine, value(machine, rsp + 0x28), THREAD_ID, 4)
            machine.reg_write(UC_X86_REG_RAX, THREAD_HANDLE)
            machine.reg_write(UC_X86_REG_RIP, address + size)

        site = base + 0x7d13bb
        uc.hook_add(UC_HOOK_CODE, inert_start, begin=site, end=site)
        stop = base + 0x7d13e6
        bounded_run(uc, base + 0x7d136a, stop, timeout=100000, count=100)
        self.assertEqual(uc.reg_read(UC_X86_REG_RIP), stop)
        self.assertEqual((value(uc, publication), value(uc, publication + 8, 4)), (THREAD_HANDLE, THREAD_ID))
        self.assertEqual([value(uc, HEAP + i) for i in (0, 8, 0x10, 0x38)],
                         [base + 0xb72070, base + WORKER, RENDERER, HEAP])
        uc.reg_write(UC_X86_REG_RCX, HEAP)
        uc.reg_write(UC_X86_REG_RSP, STACK + 0x808)
        bounded_run(uc, base + 0x7d14b0, base + WORKER, timeout=100000, count=40)
        self.assertEqual(uc.reg_read(UC_X86_REG_RIP), base + WORKER)
        self.assertEqual(uc.reg_read(UC_X86_REG_RCX), RENDERER)

    @private_evidence
    def test_frame_wakes_after_updating_generation_on_each_selected_present_path(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_R8, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP

        frozen, functions, _ = worker_original()
        base = frozen['preferred_image_base']
        for allowed, sync, generation, hresult in ((0, 0, 3, 0), (1, 0, 5, 0x887a0005), (1, 1, 0xffffffff, 0)):
            with self.subTest(allowed=allowed, sync=sync, generation=generation):
                uc = emulator(frozen, functions, (FRAME,))
                uc.mem_map(RENDERER, 0xeb000)
                uc.mem_map(MESH, 0x1000)
                uc.mem_map(STACK, 0x1000)
                store(uc, RENDERER + 0xea7d8, MESH)
                store(uc, RENDERER + 0xea830, allowed, 1)
                store(uc, RENDERER + 0xea650, generation, 4)
                store(uc, RENDERER + 0xea668, WAKE_HANDLE)
                store(uc, MESH, MESH)
                observed = []

                def inert_call(machine, address, size, _):
                    if address == base + 0x7ebddd:
                        observed.append(('present', machine.reg_read(UC_X86_REG_RCX), machine.reg_read(UC_X86_REG_RDX),
                                         machine.reg_read(UC_X86_REG_R8)))
                        machine.reg_write(UC_X86_REG_RAX, hresult)
                    else:
                        observed.append(('wake', machine.reg_read(UC_X86_REG_RCX), value(machine, RENDERER + 0xea654, 1),
                                         value(machine, RENDERER + 0xea650, 4)))
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (0x7ebddd, 0x7ebdf9):
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                uc.reg_write(UC_X86_REG_RCX, RENDERER)
                uc.reg_write(UC_X86_REG_RDX, sync)
                uc.reg_write(UC_X86_REG_RSP, STACK + 0x808)
                stop = base + 0x7ebdff
                bounded_run(uc, base + FRAME, stop, timeout=100000, count=35)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), stop)
                self.assertEqual(observed, [('present', MESH, sync, 0x200 if allowed and sync == 0 else 0),
                                            ('wake', WAKE_HANDLE, 1, (generation + 1) & 0xffffffff)])

    @private_evidence
    def test_guarded_join_and_forced_dispatch_have_distinct_paths(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP

        frozen, functions, _ = worker_original()
        release, release_functions = original()
        base = frozen['preferred_image_base']
        functions[0x7a1550] = release_functions[0x7a1550]
        functions[0x765e10] = release_functions[0x765e10]
        scenarios = (
            (1, 0, THREAD_ID, 30, 0, 0, ('wake', 'thread', 'join', 'delete'), 0x7a0dd3),
            (1, 1, THREAD_ID, 30, 0, 0, ('delete',), 0x7a0dd3),
            (0, 0, THREAD_ID, 30, 0, 0, ('delete',), 0x7a0dd3),
            (1, 0, 0, 30, 0, 0, ('wake', 'delete'), 0x7a0dd3),
            (1, 0, THREAD_ID, THREAD_ID, 0, 0, ('wake', 'thread'), 0x7a0e01),
            (1, 0, THREAD_ID, 30, 2, 0, ('wake', 'thread', 'join'), 0x7a0df6),
            (1, 0, THREAD_ID, 30, 0, 1, ('wake', 'thread', 'join'), 0x7a0de1),
        )
        for request, stop_flag, thread, current, join_result, drain_gate, expected, end in scenarios:
            with self.subTest(request=request, stop_flag=stop_flag, thread=thread, current=current,
                              join_result=join_result, drain_gate=drain_gate):
                uc = emulator(frozen, functions, (STOP, 0x7a1550, 0x765e10), pointer_words(release))
                uc.mem_map(RENDERER, 0xeb000)
                uc.mem_map(MESH, 0x1000)
                uc.mem_map(STACK, 0x1000)
                handle = THREAD_HANDLE if thread else 0
                record = RENDERER + 0x40
                store(uc, RENDERER, base + 0xb75ad0)
                store(uc, MESH, base + 0xb707c8)
                store(uc, RENDERER + 0xea668, WAKE_HANDLE)
                store(uc, RENDERER + 0xea644, stop_flag, 1)
                store(uc, RENDERER + 0xea655, drain_gate, 1)
                store(uc, RENDERER + 0xea658, handle)
                store(uc, RENDERER + 0xea660, thread, 4)
                store(uc, RENDERER + 0xea650, 42, 4)
                store(uc, record, 2, 4)
                store(uc, record + 8, MESH)
                store(uc, record + 0x10, 1, 4)
                store(uc, record + 0x14, 42, 4)
                observed = []

                def inert_call(machine, address, size, _):
                    at = address - base
                    rcx = machine.reg_read(UC_X86_REG_RCX)
                    if at == 0x7a0d44:
                        self.assertEqual(rcx, WAKE_HANDLE)
                        self.assertEqual(value(machine, RENDERER + 0xea644, 1), 1)
                        observed.append('wake')
                    elif at == 0x7a0d53:
                        machine.reg_write(UC_X86_REG_RAX, current)
                        observed.append('thread')
                    else:
                        self.assertEqual((value(machine, rcx), value(machine, rcx + 8, 4)), (handle, thread))
                        self.assertEqual(machine.reg_read(UC_X86_REG_RDX), 0)
                        machine.reg_write(UC_X86_REG_RAX, join_result)
                        observed.append('join')
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                def inert_deletion(machine, _address, _size, _):
                    self.assertEqual((machine.reg_read(UC_X86_REG_RCX), machine.reg_read(UC_X86_REG_RDX)), (MESH, 1))
                    observed.append('delete')
                    rsp = machine.reg_read(UC_X86_REG_RSP)
                    machine.reg_write(UC_X86_REG_RSP, rsp + 8)
                    machine.reg_write(UC_X86_REG_RIP, value(machine, rsp))

                for site in (0x7a0d44, 0x7a0d53, 0x7a0d78):
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                uc.hook_add(UC_HOOK_CODE, inert_deletion, begin=base + 0x765e10, end=base + 0x765e10)
                uc.reg_write(UC_X86_REG_RCX, RENDERER)
                uc.reg_write(UC_X86_REG_RDX, request)
                uc.reg_write(UC_X86_REG_RSP, STACK + 0x808)
                bounded_run(uc, base + STOP, base + end, timeout=100000, count=140)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), base + end)
                self.assertEqual(tuple(observed), expected)
                joined = 'join' in expected and join_result == 0
                self.assertEqual((value(uc, RENDERER + 0xea658), value(uc, RENDERER + 0xea660, 4)),
                                 (0, 0) if joined else (handle, thread))
                self.assertEqual((value(uc, record, 4), value(uc, record + 8)), (0, 0) if 'delete' in expected else (2, MESH))

    @private_evidence
    def test_subobject_cleanup_closes_both_event_fields_before_residual_join(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP

        frozen, functions, _ = worker_original()
        base = frozen['preferred_image_base']
        cases = ((0, 30, 0, 0x7a0080), (THREAD_ID, 30, 0, 0x7a0080),
                 (THREAD_ID, 30, 2, 0x7a0086), (THREAD_ID, THREAD_ID, 0, 0x7a0091))
        for thread, current, join_result, end in cases:
            with self.subTest(thread=thread, current=current, join_result=join_result):
                uc = emulator(frozen, functions, (0x79fff0,))
                uc.mem_map(RENDERER, 0xeb000)
                uc.mem_map(STACK, 0x1000)
                store(uc, RENDERER + 0xea668, WAKE_HANDLE)
                store(uc, RENDERER + 0xea670, ACK_HANDLE)
                handle = THREAD_HANDLE if thread else 0
                store(uc, RENDERER + 0xea658, handle)
                store(uc, RENDERER + 0xea660, thread, 4)
                observed = []

                def inert_call(machine, address, size, _):
                    at = address - base
                    rcx = machine.reg_read(UC_X86_REG_RCX)
                    if at in (0x7a0005, 0x7a0022):
                        observed.append(('close', rcx))
                        machine.reg_write(UC_X86_REG_RAX, 0)
                    elif at == 0x7a003c:
                        observed.append(('thread', current))
                        machine.reg_write(UC_X86_REG_RAX, current)
                    else:
                        observed.append(('join', value(machine, rcx), value(machine, rcx + 8, 4)))
                        self.assertEqual(machine.reg_read(UC_X86_REG_RDX), 0)
                        machine.reg_write(UC_X86_REG_RAX, join_result)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (0x7a0005, 0x7a0022, 0x7a003c, 0x7a005d):
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                uc.reg_write(UC_X86_REG_RCX, RENDERER + 0x40)
                uc.reg_write(UC_X86_REG_RSP, STACK + 0x808)
                bounded_run(uc, base + 0x79fff0, base + end, timeout=100000, count=100)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), base + end)
                expected = [('close', ACK_HANDLE), ('close', WAKE_HANDLE)]
                if thread:
                    expected.append(('thread', current))
                    if current != thread:
                        expected.append(('join', handle, thread))
                self.assertEqual(observed, expected)
                self.assertEqual((value(uc, RENDERER + 0xea668), value(uc, RENDERER + 0xea670)), (0, 0))
                retained = (0, 0) if end == 0x7a0080 else (handle, thread)
                self.assertEqual((value(uc, RENDERER + 0xea658), value(uc, RENDERER + 0xea660, 4)), retained)


if __name__ == '__main__':
    unittest.main()
