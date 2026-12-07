"""Opt-in Kyoto original Framework timing and populated-slot proof.

Reconstruct with freeze_engine_evidence.py on the pinned executable. Select
entries 3daa0, 4e9a00, 4f7f10, 6e6dd0, 4c68f0 and words a3bd38, a4e318,
a4e18c, a4e5b0, b6ddd8, b6dd88. The initialized receiver and input timestamp
are supplied test buffers. The game timer, allocator and engine calls are not
executed. The published FPS word is covered only as a write canary/result.
The selected Present tests supply a synthetic swap-chain return and stop
before the original OS call.
"""

import hashlib
from itertools import product
import json
from pathlib import Path
import re
import struct
import unittest

from framework_timing_originals_tests import divide, f32, selected
from horizon_framework_timing_originals_tests import dominates, instructions_on_routes
from publication_fixtures import private_evidence
from scene_actor_spatial_originals_tests import machine


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixtures/kyoto_framework_timing_originals.json'
SHA = '3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610'
SIZES = {0x3daa0: 1995, 0x4e9a00: 3508, 0x4f7f10: 1075, 0x6e6dd0: 2411, 0x4c68f0: 208}
RECEIVER = 0x200000000


def originals():
    value = json.loads(FIXTURE.read_text(encoding='utf8'))
    if value['executable_sha256'] != SHA or value['runtime_profile_accepted'] is not False:
        raise ValueError('Unexpected Kyoto original evidence scope')
    functions = {row['entry']: row['function'] for row in value['fixtures']}
    words = {word['rva']: bytes.fromhex(word['code_hex']) for word in value['pointer_words']}
    return value['preferred_image_base'], functions, words


class KyotoTimingOriginals(unittest.TestCase):
    @private_evidence
    def test_complete_pinned_families_and_normal_receiver_paths(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP
        import framework_timing

        base, functions, words = originals()
        self.assertEqual(set(functions), set(SIZES))
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        decoded = {}
        for entry, fn in functions.items():
            raw = bytes.fromhex(fn['code_hex'])
            self.assertEqual(len(raw), SIZES[entry])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), fn['walk']['body_sha256'])
            self.assertTrue(fn['walk']['complete_static_walk'])
            self.assertEqual(fn['walk']['unresolved'], [])
            for row in fn['instructions']:
                at = int(row['rva'], 16)
                decoded[at] = next(decoder.disasm(raw[at - entry:at - entry + row['size']], at, count=1))
        sites = {
            0x3dae6: ('call', '0x4e9a00'), 0x4e9a51: ('xor', 'esi, esi'),
            0x4ea67d: ('mov', 'rbx, rax'), 0x4ea6d3: ('mov', 'qword ptr [rbx], rax'),
            0x4ea6d6: ('mov', 'dword ptr [rbx + 8], 0'),
            0x4ea70d: ('mov', 'qword ptr [rcx + 0x44], rsi'),
            0x4ea775: ('mov', 'byte ptr [rbx + 0xc2], 0'),
            0x4f7f3a: ('mov', 'rbx, rcx'), 0x4f7f70: ('call', '0x4c68f0'),
            0x4f7f84: ('jae', '0x4f7f93'), 0x4f7f8d: ('je', '0x4f82fa'),
            0x4f8006: ('movss', 'dword ptr [rbx + 0x34], xmm0'),
            0x4f800b: ('movss', 'dword ptr [rcx + rax*4], xmm3'),
            0x4f8019: ('and', 'eax, 0xf'), 0x4f801f: ('mov', 'dword ptr [rcx + 0x44], eax'),
            0x4f802e: ('mov', 'dword ptr [rcx + 0x48], r8d'),
            0x4f8050: ('addss', 'xmm1, dword ptr [rcx]'),
            0x4f8089: ('mov', 'rdi, qword ptr [rip + 0x675cf8]'),
            0x4f8090: ('movss', 'dword ptr [rbx + 0x38], xmm1'),
            0x4f82a6: ('mov', 'rax, qword ptr [rip + 0x675adb]'),
            0x4f82b5: ('mov', 'rcx, rdi'), 0x4f82b8: ('mov', 'r9, qword ptr [rdi]'),
            0x4f82bb: ('movzx', 'r8d, byte ptr [rax + 0x3b4]'), 0x4f82c7: ('call', 'qword ptr [r9 + 0xe0]'),
            0x4f82e8: ('mov', 'rcx, qword ptr [rbx + 0xb0]'), 0x4f82ef: ('mov', 'edx, 0xffffffff'),
            0x4f82f4: ('call', 'qword ptr [rip + 0x2dddf6]'),
            0x6e75cf: ('mov', 'rcx, rsi'), 0x6e75d2: ('call', '0x4f7f10'),
        }
        for at, signature in sites.items():
            self.assertEqual((decoded[at].mnemonic, decoded[at].op_str), signature, hex(at))
        for at, target in [(0x4ea6cc, 0xa3bd38), (0x4ea79c, 0xb6dd80), (0x6e7423, 0xb6dd80),
                           (0x4f7f5f, 0xa4e318), (0x4f7fa5, 0xa4e318), (0x4f7fde, 0xa4e18c),
                           (0x4c69b2, 0xa4e5b0), (0x4f8089, 0xb6dd88),
                           (0x4f82a6, 0xb6dd88), (0x4f82f4, 0x7d60f0)]:
            ins = decoded[at]
            rip_targets = [ins.address + ins.size + op.mem.disp for op in ins.operands
                           if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
            self.assertEqual(rip_targets, [target])
        rsi = {'rsi', 'esi', 'si', 'sil'}
        rdi = {'rdi', 'edi', 'di', 'dil'}
        routes = [(0x6e6dd0, 0x6e7423, 0x6e75d2, rsi), (0x4e9a00, 0x4e9a51, 0x4ea689, rsi),
                  (0x4f7f10, 0x4f8089, 0x4f82c7, rdi)]
        for entry, source, target, aliases in routes:
            fn = functions[entry]
            self.assertTrue(dominates(fn, source, target))
            route = instructions_on_routes(fn, source, target)
            self.assertIn(target, route)
            for at in route - {source}:
                instruction = decoded[at]
                writes = {instruction.reg_name(reg) for reg in instruction.regs_access()[1]}
                self.assertFalse(writes & aliases, hex(at))
        self.assertEqual(struct.unpack('<Q', words[0xa3bd38])[0] - base, 0x4f74c0)
        self.assertEqual(struct.unpack('<d', words[0xa4e318])[0], 1.)
        self.assertEqual(struct.unpack_from('<f', words[0xa4e18c])[0], 1.)
        self.assertEqual(struct.unpack('<d', words[0xa4e5b0])[0], 1000000.)
        own = framework_timing.PROFILES['kyoto']
        self.assertEqual(own['sha256'], SHA)
        self.assertEqual(own['owned_frame'], 0x4f7f10)
        self.assertEqual((decoded[own['owned_frame']].mnemonic, decoded[own['owned_frame']].size,
                          decoded[own['owned_frame']].op_str), ('mov', 5, 'qword ptr [rsp + 0x18], rbx'))
        self.assertEqual((own['root'], own['table'], own['one'], own['double_one'], own['ring']),
                         (0xb6dd80, 0xa3bd38, 0xa4e18c, 0xa4e318, 0x40))
        self.assertEqual(framework_timing.field_layout(own), (None, 0x34, 0x84, 16))
        for entry, size, digest in own['pins']:
            self.assertEqual(size, SIZES[entry])
            self.assertEqual(digest, functions[entry]['walk']['body_sha256'])
        native_header = (ROOT / 'src/windows/framework_timing.h').read_text(encoding='utf8')
        native_pins = {int(entry, 16): (int(size), digest) for entry, size, digest in
                       re.findall(r'\{0x([0-9a-f]+),([0-9]+),"([a-f0-9]{64})"\}', native_header)}
        for entry in (0x4e9a00, 0x6e6dd0):
            self.assertEqual(native_pins[entry], (SIZES[entry], functions[entry]['walk']['body_sha256']), hex(entry))

    def initialized_receiver(self, base, functions):
        from unicorn.x86_const import UC_X86_REG_RBX, UC_X86_REG_RSI
        receiver = RECEIVER
        raw = bytes.fromhex(functions[0x4e9a00]['code_hex'])
        ctor = machine(raw, base + 0x4e9a00)
        ctor.mem_map(receiver, 0x1000)
        canary = bytes([0xa5]) * 0x1000
        ctor.mem_write(receiver, canary)
        ctor.reg_write(UC_X86_REG_RBX, receiver)
        ctor.reg_write(UC_X86_REG_RSI, 0)
        ctor.emu_start(base + 0x4ea689, base + 0x4ea711, timeout=100000, count=100)
        initial = bytearray(canary)
        struct.pack_into('<Q', initial, 0, base + 0xa3bd38)
        initial[8:0x28] = bytes(0x20)
        struct.pack_into('<IIIf', initial, 0x28, 60, 60, 0, 0.)
        struct.pack_into('<ff', initial, 0x38, 0., 1.)
        initial[0x40:0xc8] = bytes(0x88)
        self.assertEqual(bytes(ctor.mem_read(receiver, 0x1000)), bytes(initial))
        return initial

    @private_evidence
    def test_selected_constructor_writes_owned_defaults(self):
        base, functions, _ = originals()
        self.initialized_receiver(base, functions)

    @private_evidence
    def test_selected_frame_entry_guards_on_separate_window_and_framework_flags(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_RIP

        base, functions, _ = originals()
        entry = 0x4f7f10
        frame = bytes.fromhex(functions[entry]['code_hex'])
        owner = RECEIVER + 0x1000
        active, skip = base + 0x4f7f59, base + 0x4f82fa

        def stop(emu, address, size, context):
            emu.emu_stop()

        for flag_nine, flag_twelve, owner_flag, minimized in product((0, 1), repeat=4):
            uc = machine(frame, base + entry, [(base + 0xb6a1c8, struct.pack('<Q', owner))])
            uc.mem_map(RECEIVER, 0x2000)
            uc.mem_write(RECEIVER + 9, bytes([flag_nine, 0, minimized, flag_twelve]))
            uc.mem_write(owner + 0xd9, bytes([owner_flag]))
            uc.reg_write(UC_X86_REG_RCX, RECEIVER)
            uc.hook_add(UC_HOOK_CODE, stop, begin=skip, end=skip)
            uc.emu_start(base + 0x4f7f36, active, timeout=100000, count=16)
            expected = active if any((flag_nine, flag_twelve, owner_flag)) else skip
            self.assertEqual(uc.reg_read(UC_X86_REG_RIP), expected,
                             (flag_nine, flag_twelve, owner_flag, minimized))

    @private_evidence
    def test_selected_frame_dispatch_reaches_present_and_publishes_cpu_generation(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_RBP, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_EDX,
                                      UC_X86_REG_R8D, UC_X86_REG_RDI, UC_X86_REG_RIP, UC_X86_REG_RSP)
        from trace_engine_calls import analyze_barrier

        base, functions, _ = originals()
        renderer = json.loads((FIXTURE.parent / 'kyoto_renderdevice_event_originals.json').read_bytes())
        self.assertEqual((renderer['executable_sha256'], renderer['preferred_image_base']), (SHA, base))
        self.assertEqual(renderer['imports']['0x7d60f0'], 'WaitForSingleObject')
        present = next(row['function'] for row in renderer['fixtures'] if row['entry'] == 0x577d10)
        present_word = next(bytes.fromhex(row['code_hex']) for row in renderer['pointer_words'] if row['rva'] == 0xa3f1e8)
        self.assertEqual(struct.unpack('<Q', present_word)[0], base + 0x577d10)
        frame = functions[0x4f7f10]
        self.assertTrue(analyze_barrier(frame, 0x4f82a6, 0x4f82c7)['barrier_on_every_static_path'])
        self.assertFalse(analyze_barrier(frame, 0x4f7f10, 0x4f82c7)['barrier_on_every_static_path'])
        self.assertTrue(analyze_barrier(frame, 0x4f82c7, 0x4f82f4)['barrier_on_every_static_path'])
        held_renderer, option_renderer, swap_chain, swap_vtable = (RECEIVER + n * 0x1000 for n in range(1, 5))
        stack, present_stub = RECEIVER + 0x5000, RECEIVER + 0x6000
        handle = 0x1234

        cases = product((0, 1), (0, 1, 3), (0, 1), (0, 0x887a0001), (False, True))
        for override, sync, tearing, hresult, different_option_receiver in cases:
            option_receiver = option_renderer if different_option_receiver else held_renderer
            fixed_words = [
                (base + 0x577d10, bytes.fromhex(present['code_hex'])),
                (base + 0xa3f1e8, present_word),
                (base + 0xb6dd88, struct.pack('<Q', option_receiver)),
                (present_stub, b'\xb8' + struct.pack('<I', hresult) + b'\xc3'),
            ]
            uc = machine(bytes.fromhex(frame['code_hex']), base + 0x4f7f10, fixed_words)
            uc.mem_map(RECEIVER, 0x6000)
            uc.mem_write(RECEIVER + 0xc2, bytes([override]))
            uc.mem_write(held_renderer, struct.pack('<Q', base + 0xa3f108))
            uc.mem_write(held_renderer + 0x3f8, struct.pack('<Q', swap_chain))
            uc.mem_write(held_renderer + 0x90, struct.pack('<IBB', 0xffffffff, 0, 0xa5))
            uc.mem_write(held_renderer + 0xa8, struct.pack('<Q', handle))
            uc.mem_write(option_receiver + 0x3b4, bytes([sync]))
            uc.mem_map(held_renderer + 0x14000, 0x1000)
            uc.mem_write(held_renderer + 0x144a0, bytes([tearing]))
            uc.mem_write(swap_chain, struct.pack('<Q', swap_vtable))
            uc.mem_write(swap_vtable + 0x40, struct.pack('<Q', present_stub))
            uc.reg_write(UC_X86_REG_RBX, RECEIVER)
            uc.reg_write(UC_X86_REG_RDI, held_renderer)
            uc.reg_write(UC_X86_REG_RBP, 0)
            uc.reg_write(UC_X86_REG_RSP, stack + 0x800)
            invocation = []

            def save_present_arguments(emu, address, size, context):
                invocation.append(tuple(emu.reg_read(reg) for reg in (UC_X86_REG_RCX, UC_X86_REG_EDX, UC_X86_REG_R8D)))

            uc.hook_add(UC_HOOK_CODE, save_present_arguments, begin=present_stub, end=present_stub)
            signal_call = base + 0x577d67
            uc.emu_start(base + 0x4f82a6, signal_call, timeout=100000, count=64)
            self.assertEqual(uc.reg_read(UC_X86_REG_RIP), signal_call)
            expected_sync = 0 if override else sync
            expected_flags = 0x200 if expected_sync == 0 and tearing else 0
            self.assertEqual(invocation, [(swap_chain, expected_sync, expected_flags)])
            self.assertEqual(bytes(uc.mem_read(held_renderer + 0x90, 6)), struct.pack('<IBB', 0, 1, 0xa5))
            self.assertEqual(uc.reg_read(UC_X86_REG_RCX), handle)

    @private_evidence
    def test_selected_original_frame_gate_and_latest_populated_slot(self):
        from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
        from unicorn.x86_const import (UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RIP,
                                      UC_X86_REG_XMM0, UC_X86_REG_MXCSR)
        base, functions, original_words = originals()
        receiver = RECEIVER
        words = [(base + rva, raw) for rva, raw in original_words.items()]
        initial = self.initialized_receiver(base, functions)
        frame = bytes.fromhex(functions[0x4f7f10]['code_hex'])
        cases = [(1 / 120, 30, 144, 1., count % 16, count, False, 0.) for count in range(17)]
        cases.extend((.02, 30, 120, .5, index, 16, False, .99) for index in range(16))
        cases.extend((delta, 30, 120, scale, 7, 16, force, elapsed) for delta, scale, force, elapsed in
                     [(-1., 1., False, 0.), (-1., 2., True, 0.), (-0., -0., True, 0.),
                      (1e-8, -1., False, 0.), (1e-8, -1., True, 0.), (2., 32., False, 0.),
                      (float('inf'), 1., True, 0.), (float('nan'), 1., True, 0.)])
        cases.extend((delta, a, b, 2., 0, 0, force, 0.) for delta, a, b, force in
                     [(1., 0, 120, False), (1., 30, 0, False), (1., 30, 0, True), (1., 0xffffffff, 0xffffffff, False)])
        skips = fps_publications = 0
        for delta, a, b, scale, index, count, force, elapsed in cases:
            now = 1. + delta
            relative = now - 1.
            lower_double = 1. / b if b else float('inf')
            will_publish = (relative >= lower_double) or force
            data = bytearray(initial)
            struct.pack_into('<dI', data, 0x10, 1., 23)
            struct.pack_into('<dIIffff', data, 0x20, elapsed, a, b, 55., .1, .2, scale)
            history = [f32((slot + 1) / 512) for slot in range(16)]
            struct.pack_into('<16ffII', data, 0x40, *history, 0., index, count)
            data[0xc2] = int(force)
            uc = machine(frame, base + 0x4f7f10, words)
            uc.mem_map(receiver, 0x1000)
            uc.mem_write(receiver, bytes(data))
            uc.reg_write(UC_X86_REG_RBX, receiver)
            uc.reg_write(UC_X86_REG_RCX, receiver)
            uc.reg_write(UC_X86_REG_MXCSR, 0x1f80)
            uc.emu_start(base + 0x4f7f59, base + 0x4f7f70, timeout=100000, count=50)
            uc.reg_write(UC_X86_REG_XMM0, struct.unpack('<Q', struct.pack('<d', now))[0])
            stop = base + 0x4f82fa

            def skip(emu, address, size, context):
                emu.emu_stop()

            def check_write(emu, access, address, size, value, context):
                assert receiver + 0x10 <= address < address + size <= receiver + 0x8c, hex(address)

            uc.hook_add(UC_HOOK_CODE, skip, begin=stop, end=stop)
            uc.hook_add(UC_HOOK_MEM_WRITE, check_write)
            uc.emu_start(base + 0x4f7f75, base + 0x4f8095, timeout=100000, count=1000)
            if not will_publish:
                skips += 1
                assert uc.reg_read(UC_X86_REG_RIP) == stop
                assert bytes(uc.mem_read(receiver, 0x1000)) == bytes(data)
                continue

            assert uc.reg_read(UC_X86_REG_RIP) == base + 0x4f8095
            if not (elapsed + relative >= 1.):
                struct.pack_into('<I', data, 0x18, 24)
                struct.pack_into('<d', data, 0x20, elapsed + relative)
            else:
                struct.pack_into('<I', data, 0x18, 0)
                struct.pack_into('<d', data, 0x20, 0.)
                struct.pack_into('<f', data, 0x30, 24.)
                fps_publications += 1
            struct.pack_into('<d', data, 0x10, now)
            bounded = selected(f32(lower_double), selected(f32(relative), divide(1., f32(a)), True), False)
            history[index] = bounded
            count = min(count + 1, 16)
            total = 0.
            for item in history[:count]:
                total = f32(total + item)
            average = divide(total, f32(count))
            struct.pack_into('<ff', data, 0x34, f32(bounded * scale), f32(average * scale))
            struct.pack_into('<16ffII', data, 0x40, *history, average, (index + 1) % 16, count)
            actual = bytes(uc.mem_read(receiver, 0x1000))
            assert actual == bytes(data), (delta, a, b, scale, index, count, force, elapsed,
                                           [(hex(i), actual[i], data[i]) for i in range(len(data)) if actual[i] != data[i]][:16])
            latest = ((struct.unpack_from('<I', actual, 0x84)[0] - 1) & 15)
            assert actual[0x40 + 4 * latest:0x44 + 4 * latest] == struct.pack('<f', bounded)

        self.assertEqual(len(cases), 45)
        self.assertEqual(skips, 3)
        self.assertEqual(fps_publications, 21)


if __name__ == '__main__':
    unittest.main()
