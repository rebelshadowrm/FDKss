"""Opt-in Horizon originals for the stored Framework clock and median.

Reconstruct with freeze_engine_evidence.py on the pinned kai.exe. Select entries
62efe0, 670b20, 6717b0, 671ab0, 671cf0, acfdb0, ad20c0, ad21f0 and words b67c50,
b18a30, b19720, d2e680, acce98, ab3720, ab3728, ab3730, bc20c0. The producer takes a
supplied double. Its original memmove thunk dispatches to a bounded test model.
No OS timer, allocator, CRT implementation, exceptional path or game runs here.
"""

import hashlib
import json
from pathlib import Path
import struct
import unittest

from daybreak1_framework_timing_originals_tests import dominates
from framework_timing_originals_tests import divide, f32, selected
from publication_fixtures import private_evidence
from scene_actor_spatial_originals_tests import machine


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixtures/horizon_framework_timing_originals.json'
SHA = 'd9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b'
SIZES = {0x62efe0: 1189, 0x670b20: 415, 0x6717b0: 765, 0x671ab0: 573, 0x671cf0: 176,
         0xacfdb0: 7013, 0xad20c0: 294, 0xad21f0: 1123}


def originals():
    value = json.loads(FIXTURE.read_text(encoding='utf8'))
    if value['executable_sha256'] != SHA or value['runtime_profile_accepted'] is not False:
        raise ValueError('Unexpected Horizon original evidence scope')
    functions = {row['entry']: row['function'] for row in value['fixtures']}
    words = {word['rva']: bytes.fromhex(word['code_hex']) for word in value['pointer_words']}
    return value, functions, words


def reachable(edges, start):
    pending = [start]
    visited = {start}
    while pending:
        for address in edges.get(pending.pop(), ()):
            if address not in visited:
                visited.add(address)
                pending.append(address)
    return visited


def instructions_on_routes(function, source, target):
    forward, reverse = {}, {}
    for edge in function['walk']['edges']:
        if not edge['external']:
            start, end = int(edge['source'], 16), int(edge['destination'], 16)
            forward.setdefault(start, []).append(end)
            reverse.setdefault(end, []).append(start)
    return reachable(forward, source) & reachable(reverse, target)


def expected(timer, a, b, scale, history, index, count):
    low, high = divide(1., f32(b)), divide(1., f32(a))
    clamped = selected(low, selected(f32(timer), high, True), False)
    history = list(history)
    history[index] = clamped
    count = min(count + 1, 30)
    ordered = sorted(history[:count])
    middle = count // 2
    median = ordered[middle] if count % 2 else f32(f32(ordered[middle - 1] + ordered[middle]) * .5)
    return history, (index + 1) % 30, count, clamped, f32(clamped * scale), median, f32(median * scale)


class HorizonTimingOriginals(unittest.TestCase):
    @private_evidence
    def test_pinned_families_root_to_receiver_and_median_dependencies(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        value, functions, words = originals()
        self.assertEqual(set(functions), set(SIZES))
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        decoded = {}
        for entry, function in functions.items():
            raw = bytes.fromhex(function['code_hex'])
            self.assertEqual(len(raw), SIZES[entry])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), function['walk']['body_sha256'])
            self.assertTrue(function['walk']['complete_static_walk'])
            self.assertEqual(function['walk']['unresolved'], [])
            for row in function['instructions']:
                at = int(row['rva'], 16)
                decoded[at] = next(decoder.disasm(raw[at - entry:at - entry + row['size']], at, count=1))

        sites = {
            0x62f449: ('mov', 'ecx, 0x140'), 0x62f45f: ('call', '0x670b20'),
            0x670b3e: ('mov', 'qword ptr [rcx], rax'), 0x670c1d: ('mov', 'dword ptr [rdi + 0x104], esi'),
            0xad13f1: ('call', '0xad20c0'), 0xad13f6: ('mov', 'r14, rax'),
            0xad168e: ('mov', 'rcx, r14'), 0xad1691: ('call', '0xad21f0'),
            0xad16a0: ('movsd', 'xmm1, qword ptr [r14]'),
            0xad2113: ('movabs', 'r14, 0x3f91111111111111'), 0xad2123: ('mov', 'qword ptr [rax], r14'),
            0xad21ff: ('mov', 'rdi, rcx'), 0xad24fa: ('movsd', 'qword ptr [rdi], xmm2'),
            0xad16a5: ('mov', 'rcx, rsi'), 0xad16a8: ('call', '0x671cf0'),
            0xad17b1: ('mov', 'rcx, rsi'), 0xad17b4: ('call', '0x6717b0'),
            0x6717e8: ('movss', 'xmm1, dword ptr [rsi + 0x40]'),
            0x671b5d: ('cmp', 'rcx, 0x20'), 0x671b61: ('jbe', '0x671bb2'),
            0x671b2a: ('call', '0xacce98'), 0x671c1d: ('call', '0xacce98'),
            0x671c9f: ('mov', 'dword ptr [r13 + 0x78], eax'),
            0x671cbd: ('movss', 'dword ptr [r13 + 0x78], xmm0'),
            0x671d2e: ('movss', 'dword ptr [rcx + 0x104], xmm3'),
            0x671d3e: ('movss', 'dword ptr [rcx + 0x3c], xmm0'),
            0x671d64: ('mov', 'edx, 0x1e'), 0x671d83: ('call', '0x671ab0'),
            0x671d95: ('movss', 'dword ptr [rbx + 0x40], xmm0'),
        }
        for at, signature in sites.items():
            self.assertEqual((decoded[at].mnemonic, decoded[at].op_str), signature, hex(at))
        for at, target in [(0x62f467, 0xd61418), (0xad1285, 0xd61418), (0x670b37, 0xb67c50),
                           (0x671cfc, 0xb18a30), (0x671cb5, 0xb19720), (0x671abc, 0xd2e680),
                           (0xad24f2, 0xbc20c0)]:
            ins = decoded[at]
            rip_targets = [ins.address + ins.size + op.mem.disp for op in ins.operands
                           if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
            self.assertEqual(rip_targets, [target])
        main = functions[0xacfdb0]
        self.assertTrue(dominates(main, 0xad1691, 0xad16a8))
        rsi = {'rsi', 'esi', 'si', 'sil'}
        r14 = {'r14', 'r14d', 'r14w', 'r14b'}
        for source, target, aliases in [(0xad1285, 0xad16a8, rsi),
                                        (0xad1285, 0xad17b4, rsi),
                                        (0xad13f6, 0xad16a8, r14)]:
            self.assertTrue(dominates(main, source, target))
            route = instructions_on_routes(main, source, target)
            self.assertIn(target, route)
            for at in route - {source}:
                instruction = decoded[at]
                writes = {instruction.reg_name(reg) for reg in instruction.regs_access()[1]}
                self.assertFalse(writes & aliases, hex(at))
        self.assertEqual(struct.unpack_from('<f', words[0xb18a30])[0], 1.)
        self.assertEqual(struct.unpack_from('<f', words[0xb19720])[0], .5)
        self.assertEqual(struct.unpack('<d', words[0xbc20c0])[0], 1e9)
        self.assertEqual(struct.unpack('<Q', words[0xb67c50])[0] - value['preferred_image_base'], 0x670d70)
        thunk = next(decoder.disasm(words[0xacce98], 0xacce98, count=1))
        self.assertEqual(thunk.mnemonic, 'jmp')
        self.assertEqual(thunk.operands[0].mem.base, X86_REG_RIP)
        iat = thunk.address + thunk.size + thunk.operands[0].mem.disp
        self.assertEqual(iat, 0xb17d10)
        self.assertEqual(value['imports'][hex(iat)], 'memmove')
        import framework_timing
        profile = framework_timing.PROFILES['horizon']
        self.assertEqual(profile['sha256'], SHA)
        self.assertEqual((profile['root'], profile['table'], profile['one'], profile['half']),
                         (0xd61418, 0xb67c50, 0xb18a30, 0xb19720))
        self.assertEqual(framework_timing.field_layout(profile), (0x104, 0x3c, 0xc4, 30))
        header = (ROOT / 'src/windows/framework_timing.h').read_text(encoding='utf8')
        self.assertIn('0xd61418,0xb67c50,0xd6135c,0xb18a30,0x104,0x3c,0xc4,30', header)
        self.assertIn('0xb19720', header)
        for entry, size, digest in profile['pins']:
            self.assertEqual(size, SIZES[entry])
            self.assertEqual(digest, functions[entry]['walk']['body_sha256'])
            self.assertIn(f'{{{entry:#x},{size},"{digest}"}}', header)

    @private_evidence
    def test_selected_initializer_slices_stay_within_owned_buffer(self):
        from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RSI

        value, functions, words = originals()
        base = value['preferred_image_base']
        receiver = 0x200000000
        initial = bytes([0xa5]) * 0x1000
        uc = machine(bytes.fromhex(functions[0x670b20]['code_hex']), base + 0x670b20)
        uc.mem_map(receiver, 0x1000)
        uc.mem_write(receiver, initial)
        uc.reg_write(UC_X86_REG_RCX, receiver)
        uc.emu_start(base + 0x670b37, base + 0x670bb5, timeout=100000, count=100)
        wanted = bytearray(initial)
        struct.pack_into('<Q', wanted, 0, base + 0xb67c50)
        wanted[8:13] = bytes(5)
        wanted[0x10:0x1c] = bytes(12)
        wanted[0x20:0xcc] = bytes(0xac)
        struct.pack_into('<IIf', wanted, 0x30, 60, 60, 0.)
        struct.pack_into('<f', wanted, 0x44, 1.)
        self.assertEqual(bytes(uc.mem_read(receiver, 0x1000)), bytes(wanted))
        uc.reg_write(UC_X86_REG_RDI, receiver)
        uc.reg_write(UC_X86_REG_RSI, 0)
        uc.emu_start(base + 0x670c1d, base + 0x670c23, timeout=100000, count=5)
        wanted[0x104:0x108] = bytes(4)
        self.assertEqual(bytes(uc.mem_read(receiver, 0x1000)), bytes(wanted))

    @private_evidence
    def test_original_producer_publishes_median_over_thirty_slot_history(self):
        from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
        from unicorn.x86_const import (UC_X86_REG_MXCSR, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX,
                                       UC_X86_REG_R8, UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_XMM1)

        value, functions, words = originals()
        base = value['preferred_image_base']
        receiver, stack, stub = 0x200000000, 0x210000000, 0x220000000
        end = stub + 0x100
        code = bytes.fromhex(functions[0x671cf0]['code_hex'])
        dependencies = [(base + rva, words[rva]) for rva in (0xb18a30, 0xb19720, 0xd2e680, 0xacce98)]
        cookie = b''.join(words[rva] for rva in (0xab3720, 0xab3728, 0xab3730))
        dependencies.extend([(base + 0x671ab0, bytes.fromhex(functions[0x671ab0]['code_hex'])),
                             (base + 0xab3720, cookie), (base + 0xb17d10, struct.pack('<Q', stub)),
                             (stub, b'\xc3'), (end, b'\xcc')])
        cases = [(1/70, 30, 120, 1., count % 30, count) for count in range(31)]
        cases.extend((.02, 30, 144, .5, index, 30) for index in range(30))
        cases.extend((step, 30, 120, scale, 7, 30) for step, scale in
                     [(-1., 2.), (-0., -0.), (1e-8, -1.), (2., 32.), (float('nan'), 1.),
                      (float('inf'), 1.), (-float('inf'), 1.)])
        cases.extend((1., a, b, 2., 0, 0) for a, b in [(0, 120), (30, 0), (0xffffffff, 0xffffffff)])

        for timer, a, b, scale, index, count in cases:
            with self.subTest(timer=timer, a=a, b=b, scale=scale, index=index, count=count):
                history = [f32(((slot * 13) % 31 + 1) / 512) for slot in range(30)]
                initial = bytearray([0xa5] * 0x1000)
                struct.pack_into('<II', initial, 0x30, a, b)
                struct.pack_into('<f', initial, 0x44, scale)
                struct.pack_into('<30f', initial, 0x48, *history)
                struct.pack_into('<II', initial, 0xc4, index, count)
                uc = machine(code, base + 0x671cf0, dependencies)
                uc.mem_map(receiver, 0x1000)
                uc.mem_map(stack, 0x2000)
                uc.mem_write(receiver, bytes(initial))
                entry_rsp = stack + 0x1008
                uc.mem_write(entry_rsp, struct.pack('<Q', end))
                uc.reg_write(UC_X86_REG_RSP, entry_rsp)
                uc.reg_write(UC_X86_REG_RCX, receiver)
                uc.reg_write(UC_X86_REG_XMM1, struct.unpack('<Q', struct.pack('<d', timer))[0])
                uc.reg_write(UC_X86_REG_MXCSR, 0x1f80)
                calls = []

                def memmove(emu, address, size, context):
                    destination = emu.reg_read(UC_X86_REG_RCX)
                    origin = emu.reg_read(UC_X86_REG_RDX)
                    length = emu.reg_read(UC_X86_REG_R8)
                    self.assertTrue(length % 4 == 0 and 0 < length <= 120)
                    self.assertTrue(stack <= destination <= stack + 0x2000 - length)
                    self.assertTrue(stack <= origin <= stack + 0x2000 - length or
                                    origin == receiver + 0x48)
                    emu.mem_write(destination, bytes(emu.mem_read(origin, length)))
                    emu.reg_write(UC_X86_REG_RAX, destination)
                    calls.append(length)

                def check_write(emu, access, address, size, data, context):
                    ranges = [(receiver + 0x3c, receiver + 0x44), (receiver + 0x48, receiver + 0xcc),
                              (receiver + 0x104, receiver + 0x108), (stack, stack + 0x2000)]
                    self.assertTrue(any(start <= address < address + size <= stop for start, stop in ranges))

                uc.hook_add(UC_HOOK_CODE, memmove, begin=stub, end=stub)
                uc.hook_add(UC_HOOK_MEM_WRITE, check_write)
                uc.emu_start(base + 0x671cf0, end, timeout=100000, count=15000)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), end)
                self.assertEqual(uc.reg_read(UC_X86_REG_RSP), entry_rsp + 8)
                new_history, next_index, population, raw, scaled, median, smoothed = expected(timer, a, b, scale, history, index, count)
                self.assertEqual(calls[0], population * 4)
                wanted = bytearray(initial)
                struct.pack_into('<ff', wanted, 0x3c, scaled, smoothed)
                struct.pack_into('<30f', wanted, 0x48, *new_history)
                struct.pack_into('<fII', wanted, 0xc0, median, next_index, population)
                struct.pack_into('<f', wanted, 0x104, raw)
                self.assertEqual(bytes(uc.mem_read(receiver, 0x1000)), bytes(wanted))


if __name__ == '__main__':
    unittest.main()
