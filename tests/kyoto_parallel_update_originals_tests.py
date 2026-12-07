"""Check the original Kyoto ParallelUpdate handoff with synthetic thread primitives."""
import json
from pathlib import Path
import struct
import unittest

from publication_fixtures import private_evidence


FIXTURE = Path(__file__).resolve().parent / 'fixtures/kyoto_parallel_update_originals.json'
EXE_SHA = '3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610'
WORKER = 0x4f8350
APPLICATION_SLOT = 0xb6a1c8
APPLICATION_UPDATE = 0xa08d48
THREAD_ID, WAIT, CREATE, RELEASE = 0x7d6078, 0x7d60f0, 0x7d6108, 0x7d6110
FRAME, RESET_EVENT, SET_EVENT = 0x4f7f10, 0x7d60e8, 0x7d60e0


def originals():
    frozen = json.loads(FIXTURE.read_bytes())
    return frozen, {row['entry']: row['function'] for row in frozen['fixtures']}


class KyotoParallelUpdateOriginals(unittest.TestCase):
    @private_evidence
    def test_worker_and_main_handoff_are_separate_call_paths(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP
        from sky_window_size_originals_tests import decode
        from trace_engine_calls import analyze_barrier

        # Regenerate with freeze_engine_evidence.py using EXE_SHA, the entries
        # below and eight-byte words for APPLICATION_SLOT, APPLICATION_UPDATE
        # and each of the four import slots.
        frozen, bodies = originals()
        self.assertEqual(frozen['executable_sha256'], EXE_SHA)
        self.assertIs(frozen['runtime_profile_accepted'], False)
        self.assertIs(frozen['receiver_verified'], False)
        self.assertEqual(set(bodies), {
            0x4e9a00, 0x4f7600, 0x4f7ab0, 0x4f7f10, WORKER, 0x5569d0, 0x556be0, 0x4cef0,
        })
        words = {word['rva']: bytes.fromhex(word['code_hex']) for word in frozen['pointer_words']}
        self.assertEqual(int.from_bytes(words[APPLICATION_UPDATE], 'little'),
                         frozen['preferred_image_base'] + 0x43470)
        self.assertEqual(words[APPLICATION_SLOT], bytes(8))
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        instructions = {}
        for body in bodies.values():
            self.assertTrue(body['walk']['complete_static_walk'])
            instructions.update(decode(decoder, body))

        for at, target in {
            0x4ea73e: CREATE, 0x4ea758: CREATE,
            0x4f7628: THREAD_ID, 0x4f762e: 0xb6b048, 0x4f79d3: WORKER,
            0x4f7b00: RELEASE, 0x4f81c2: RELEASE, 0x4f82f4: WAIT,
            0x4f8368: THREAD_ID, 0x4f838c: WAIT, 0x4f839b: APPLICATION_SLOT, 0x4f83be: RELEASE,
        }.items():
            instruction = instructions[at]
            memory, = (op.mem for op in instruction.operands
                       if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP)
            self.assertEqual(at + instruction.size + memory.disp, target, hex(at))
        for at, name in {
            THREAD_ID: 'GetCurrentThreadId', WAIT: 'WaitForSingleObject',
            CREATE: 'CreateSemaphoreA', RELEASE: 'ReleaseSemaphore',
        }.items():
            self.assertIn(at, words)
            self.assertEqual(frozen['imports'][hex(at)], name)

        for at, expected in {
            0x4ea724: ('movups', 'xmmword ptr [rbx + 0x90], xmm0'),
            0x4ea72b: ('mov', 'dword ptr [rbx + 0xa0], esi'),
            0x4ea734: ('xor', 'edx, edx'),
            0x4ea738: ('mov', 'r8d, 1'),
            0x4ea744: ('mov', 'qword ptr [rbx + 0xa8], rax'),
            0x4ea74e: ('xor', 'edx, edx'),
            0x4ea752: ('mov', 'r8d, 1'),
            0x4ea75e: ('mov', 'qword ptr [rbx + 0xb0], rax'),
            0x4f7625: ('mov', 'rdi, rcx'),
            0x4f79da: ('mov', 'qword ptr [rsp + 0x78], rax'),
            0x4f79df: ('mov', 'qword ptr [rbp - 0x80], rdi'),
            0x4f79f5: ('call', '0x4cef0'),
            0x4f7a50: ('lea', 'rcx, [rdi + 0x90]'),
            0x4f7a5b: ('call', '0x5569d0'),
            0x556a70: ('call', '0x7a3014'),
            0x556a92: ('movups', 'xmmword ptr [rbp], xmm1'),
            0x556bf5: ('call', 'qword ptr [rax + 0x10]'),
            0x4f7ae8: ('mov', 'byte ptr [rcx + 0xc0], 1'),
            0x4f7af9: ('mov', 'rcx, qword ptr [rcx + 0xa8]'),
            0x4f7b44: ('movups', 'xmm0, xmmword ptr [r15 + 0x90]'),
            0x4f7b58: ('call', '0x7bb0d8'),
            0x4f7b5f: ('jne', '0x4f7ef9'),
            0x4f7b68: ('movups', 'xmmword ptr [r15 + 0x90], xmm0'),
            0x4f81bb: ('mov', 'rcx, qword ptr [rbx + 0xa8]'),
            0x4f82e8: ('mov', 'rcx, qword ptr [rbx + 0xb0]'),
            0x4f82fa: ('xor', 'eax, eax'),
        }.items():
            instruction = instructions[at]
            self.assertEqual((instruction.mnemonic, instruction.op_str), expected, hex(at))
        frame = analyze_barrier(bodies[FRAME], 0x4f81c2, 0x4f82f4)
        self.assertTrue(frame['barrier_on_every_static_path'])
        self.assertFalse(frame['runtime_synchronization_verified'])

    @private_evidence
    def test_owner_signal_and_completion_outcomes_in_the_original_frame(self):
        from pn_framework_shutdown_originals_tests import RETURN, bounded_run, set_stack
        from pn_meshbatch_release_originals_tests import emulator, store, value
        from unicorn import UC_HOOK_CODE
        import unicorn.x86_const as regs

        frozen, bodies = originals()
        self.assertEqual(frozen['executable_sha256'], EXE_SHA)
        self.assertEqual(frozen['imports'][hex(RESET_EVENT)], 'ResetEvent')
        self.assertEqual(frozen['imports'][hex(SET_EVENT)], 'SetEvent')
        base = frozen['preferred_image_base']
        framework, app, renderer, wrapper, generic, table, app_table, marker, stubs = (
            0x264000000 + n * 0x10000 for n in range(9)
        )
        release, wait, reset, signal, noop, render = (stubs + n * 0x10 for n in range(6))
        clock, app_pre, lock, unlock, warn, cookie = (
            base + address for address in (0x4c68f0, 0x4eadd0, 0x7bb2b0, 0x7bb2d8, 0x4b30b0, 0x6e8160)
        )
        request, completion, gate = 0x111, 0x222, 0x333
        words = [(base + address, struct.pack('<Q', pointer)) for address, pointer in {
            APPLICATION_SLOT: app, 0xb0d040: 0,
            0xb6ddd8: wrapper, 0xb6ddb0: wrapper, 0xb6dd90: wrapper,
            0xb6dd38: wrapper, 0xb6ddb8: wrapper, 0xb6dd98: generic,
            0xb6dd40: marker, 0xb6dd88: renderer, 0xb6dda0: marker,
            RELEASE: release, WAIT: wait, RESET_EVENT: reset, SET_EVENT: signal,
        }.items()]
        words.extend((base + address, data) for address, data in (
            (0xa4e318, struct.pack('<d', 1.0)), (0xa4e18c, struct.pack('<f', 1.0)),
            (0xa50220, struct.pack('<4f', 0.0, 0.0, 0.0, 1.0)),
        ))
        helpers = (release, wait, reset, signal, noop, render, clock, app_pre, lock, unlock, warn, cookie)
        words.extend((address, b'\xc3') for address in helpers)
        normal = ['release', 'reset', 'render', 'signal', 'wait']
        for name, active, elapsed, signal_ok, gate_ok, wait_result, expected in (
            ('success', True, 0.25, True, True, 0, normal),
            ('failed request', True, 0.25, False, True, 0, ['release', 'warning', *normal[1:]]),
            ('failed completion', True, 0.25, True, True, 0xffffffff, normal),
            ('unexpected completion', True, 0.25, True, True, 0x102, normal),
            ('failed renderer event', True, 0.25, True, False, 0, normal),
            ('inactive frame', False, 0.25, True, True, 0, []),
            ('frame below cadence', True, 1 / 120, True, True, 0, []),
        ):
            with self.subTest(case=name):
                uc = emulator(frozen, bodies, (FRAME,), words)
                for pointer in (framework, app, renderer, wrapper, generic, table, app_table, marker):
                    uc.mem_map(pointer, 0x3000)
                for address, pointer in {
                    framework + 0xa8: request, framework + 0xb0: completion, framework + 0xb8: gate,
                    app: app_table, renderer: table, renderer + 0x18: generic,
                    wrapper + 8: generic, generic: table,
                    table + 0x10: noop, table + 0x18: noop, table + 0xe0: noop,
                    app_table + 0x28: noop, app_table + 0x38: noop,
                    app_table + 0x40: noop, app_table + 0x58: render,
                }.items():
                    store(uc, address, pointer)
                store(uc, framework + 0x28, 60, 4)
                store(uc, framework + 0x2c, 60, 4)
                store(uc, framework + 0x3c, 0x3f800000, 4)
                store(uc, app + 0xd8, 1, 1)
                store(uc, app + 0xd9, int(active), 1)
                set_stack(uc)
                uc.reg_write(regs.UC_X86_REG_RCX, framework)
                calls = []

                def dispatch(machine, at, _size, _user):
                    rcx = machine.reg_read(regs.UC_X86_REG_RCX)
                    if at == clock:
                        machine.reg_write(regs.UC_X86_REG_XMM0, int.from_bytes(struct.pack('<d', elapsed), 'little'))
                    elif at == lock:
                        self.assertEqual(rcx, renderer + 0x1c8)
                        machine.reg_write(regs.UC_X86_REG_EAX, 0)
                    elif at == release:
                        self.assertEqual(rcx, request)
                        self.assertEqual(machine.reg_read(regs.UC_X86_REG_EDX), 1)
                        self.assertNotEqual(machine.reg_read(regs.UC_X86_REG_R8), 0)
                        self.assertEqual(value(machine, marker + 0x2480, 1), 1)
                        calls.append('release')
                        machine.reg_write(regs.UC_X86_REG_EAX, int(signal_ok))
                    elif at == warn:
                        self.assertEqual(rcx, 3)
                        calls.append('warning')
                    elif at in (reset, signal):
                        self.assertEqual(rcx, gate)
                        self.assertEqual(value(machine, framework + 0xc1, 1), 0)
                        calls.append('reset' if at == reset else 'signal')
                        machine.reg_write(regs.UC_X86_REG_EAX, int(gate_ok))
                    elif at == render:
                        self.assertEqual(rcx, app)
                        self.assertEqual(value(machine, framework + 0xc1, 1), 1)
                        calls.append('render')
                    elif at == unlock:
                        self.assertEqual(rcx, renderer + 0x1c8)
                        self.assertEqual(value(machine, marker + 0x2480, 1), 0)
                    elif at == wait:
                        self.assertEqual(rcx, completion)
                        self.assertEqual(machine.reg_read(regs.UC_X86_REG_EDX), 0xffffffff)
                        self.assertEqual(value(machine, marker + 0x2480, 1), 0)
                        calls.append('wait')
                        machine.reg_write(regs.UC_X86_REG_EAX, wait_result)

                for address in helpers:
                    uc.hook_add(UC_HOOK_CODE, dispatch, begin=address, end=address)
                bounded_run(uc, base + FRAME, RETURN, 500)
                self.assertEqual(calls, expected)
                self.assertEqual(uc.reg_read(regs.UC_X86_REG_EAX), 0)
                self.assertEqual(value(uc, framework + 0xc1, 1), 0)
                self.assertEqual(value(uc, marker + 0x2480, 1), 0)

    @private_evidence
    def test_worker_dispatch_and_stop_with_controlled_wait_results(self):
        from pn_framework_shutdown_originals_tests import RETURN, bounded_run, set_stack
        from pn_meshbatch_release_originals_tests import emulator, store, value
        from unicorn import UC_HOOK_CODE
        import unicorn.x86_const as regs

        frozen, bodies = originals()
        base = frozen['preferred_image_base']
        framework, app, table, stubs = (0x240000000 + n * 0x1000 for n in range(4))
        tid_stub, wait_stub, app_stub, release_stub = (stubs + n * 0x10 for n in range(4))
        request, completion, tid = 0x111, 0x222, 321
        delta = 0x3e800000  # 0.25f
        words = [(base + at, struct.pack('<Q', ptr)) for at, ptr in {
            APPLICATION_SLOT: app, THREAD_ID: tid_stub, WAIT: wait_stub,
            RELEASE: release_stub, 0xb0d040: 0,
        }.items()]
        # The security cookie routine and external calls are controlled stubs.
        words.extend((addr, b'\xc3') for addr in (
            tid_stub, wait_stub, app_stub, release_stub, base + 0x6e8160,
        ))
        for case, wait_status, stopped, stop_on_wait, expected in (
            ('normal request', 0, False, False, ['tid', 'wait', 'app', 'release']),
            ('failed wait', 0xffffffff, False, False, ['tid', 'wait', 'app', 'release']),
            ('stop while waiting', 0, False, True, ['tid', 'wait']),
            ('already stopping', 0, True, False, ['tid']),
        ):
            with self.subTest(case=case):
                uc = emulator(frozen, bodies, (WORKER,), words)
                uc.mem_map(framework, 0x3000)
                store(uc, framework + 0x38, delta, 4)
                store(uc, framework + 0xa8, request)
                store(uc, framework + 0xb0, completion)
                store(uc, framework + 0xc0, int(stopped), 1)
                store(uc, app, table)
                store(uc, table + 0x30, app_stub)
                set_stack(uc)
                uc.reg_write(regs.UC_X86_REG_RCX, framework)
                calls = []

                def dispatch(machine, at, size, _):
                    if at == tid_stub:
                        calls.append('tid')
                        machine.reg_write(regs.UC_X86_REG_EAX, tid)
                    elif at == wait_stub:
                        calls.append('wait')
                        self.assertEqual(value(machine, framework + 0xa0, 4), tid)
                        self.assertEqual(machine.reg_read(regs.UC_X86_REG_RCX), request)
                        self.assertEqual(machine.reg_read(regs.UC_X86_REG_EDX), 0xffffffff)
                        machine.reg_write(regs.UC_X86_REG_EAX, wait_status)
                        if stop_on_wait:
                            store(machine, framework + 0xc0, 1, 1)
                    elif at == app_stub:
                        calls.append('app')
                        self.assertEqual(machine.reg_read(regs.UC_X86_REG_RCX), app)
                        self.assertEqual(machine.reg_read(regs.UC_X86_REG_XMM1) & 0xffffffff, delta)
                    elif at == release_stub:
                        calls.append('release')
                        self.assertEqual(machine.reg_read(regs.UC_X86_REG_RCX), completion)
                        self.assertEqual(machine.reg_read(regs.UC_X86_REG_EDX), 1)
                        self.assertNotEqual(machine.reg_read(regs.UC_X86_REG_R8), 0)
                        machine.reg_write(regs.UC_X86_REG_EAX, 1)
                        store(machine, framework + 0xc0, 1, 1)

                uc.hook_add(UC_HOOK_CODE, dispatch, begin=tid_stub, end=release_stub)
                bounded_run(uc, base + WORKER, RETURN)
                self.assertEqual(calls, expected)
                self.assertEqual(value(uc, framework + 0xa0, 4), tid)


if __name__ == '__main__':
    unittest.main()
