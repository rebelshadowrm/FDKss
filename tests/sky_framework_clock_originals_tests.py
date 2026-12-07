"""Replay the selected original Sky Framework clock calculations with an inert clock."""
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest

from daybreak1_framework_timing_originals_tests import dominates
from framework_timing import EXTERNAL_SKY_PROFILES, PROFILES, verify_originals
from framework_timing_originals_tests import f32
from pn_meshbatch_release_originals_tests import emulator
from pn_meshbatch_worker_originals_tests import pointer_words
from publication_fixtures import private_evidence
from run_game_tests import select_profile
from sky_window_size_originals_tests import decode


@dataclass(frozen=True)
class SkyClock:
    sha256: str
    root: int
    table: int
    constructor: int
    table_load: int
    publication: int
    owner: int
    root_load: int
    frame_call: int
    frame: int
    timer_call: int
    timer: int
    sample_begin: int
    sample_end: int
    skipped: int
    ring: int
    capacity: int
    scale: int
    force: int
    constants: tuple


CLOCKS = {
    'sky1': SkyClock('4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf',
                     0x8ff030, 0x802d80, 0x480f30, 0x481ee9, 0x481f9e, 0x698870, 0x698e51, 0x6990f2,
                     0x490230, 0x4902ab, 0x480c10, 0x4902b0, 0x4903c4, 0x49061d,
                     0x40, 2, 0x3c, 0x8a, ((0x490297, 0x814d90, '<d', 1.),
                                             (0x490315, 0x814bb0, '<f', 1.))),
    'sky2': SkyClock('d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf',
                     0xc60ec0, 0xb1ad08, 0x5ab8e0, 0x5ac60f, 0x5ac6e3, 0x7c8130, 0x7c869e, 0x7c8861,
                     0x5bc5f0, 0x5bc650, 0x5ab350, 0x5bc655, 0x5bc79d, 0x5bca09,
                     0x44, 15, 0x40, 0xc3, ((0x5bc63f, 0xb2dd40, '<d', 1.),
                                              (0x5bc6bc, 0xb2db44, '<f', 1.),
                                              (0x5bc76c, 0xb2da84, '<f', .8),
                                              (0x5bc774, 0xb2d868, '<f', .2))),
}
FIXTURES = Path(__file__).parent / 'fixtures'
RECEIVER = 0x200000000


def originals(game):
    value = json.loads((FIXTURES / f'{game}_framework_clock_originals.json').read_bytes())
    identity = (value['format'], value['version'], value['executable_sha256'])
    if identity != ('fdkss.frozen_engine_evidence', 1, CLOCKS[game].sha256):
        raise ValueError('Unexpected original Sky clock fixture identity')
    return value, {row['entry']: row['function'] for row in value['fixtures']}


def expected(game, spec, data, observed, minimum, smooth):
    before, = struct.unpack_from('<d', data, 0x10)
    delta = observed - before
    if delta < minimum and not data[spec.force]:
        return data, spec.skipped
    result = bytearray(data)
    average_at = spec.ring + 4 * spec.capacity
    next_at, count_at = average_at + 4, average_at + 8
    next_slot, count = struct.unpack_from('<II', data, next_at)
    upper_rate, = struct.unpack_from('<I', data, 0x28)
    scale, = struct.unpack_from('<f', data, spec.scale)
    counters, = struct.unpack_from('<I', data, 0x18)
    elapsed, = struct.unpack_from('<d', data, 0x20)
    elapsed += delta
    counters += 1
    if elapsed >= 1.:
        struct.pack_into('<f', result, 0x30, f32(counters))
        elapsed, counters = 0., 0
    struct.pack_into('<dI', result, 0x10, observed, counters)
    struct.pack_into('<d', result, 0x20, elapsed)
    raw = max(f32(minimum), min(f32(delta), f32(1. / f32(upper_rate))))
    struct.pack_into('<f', result, 0x34, f32(raw * scale))
    struct.pack_into('<f', result, spec.ring + next_slot * 4, raw)
    count = min(count + 1, spec.capacity)
    next_slot = (next_slot + (-1 if game == 'sky1' else 1)) % spec.capacity
    struct.pack_into('<II', result, next_at, next_slot, count)
    denominator = count if game == 'sky1' else spec.capacity
    total = 0.
    for (number,) in struct.iter_unpack('<f', result[spec.ring:spec.ring + denominator * 4]):
        total = f32(total + number)
    average = f32(total / denominator)
    struct.pack_into('<f', result, average_at, average)
    if game == 'sky2':
        previous, = struct.unpack_from('<f', data, 0x3c)
        smoothed = f32(f32(previous * f32(.8)) + f32(raw * f32(.2))) if smooth else raw
        struct.pack_into('<f', result, 0x3c, smoothed)
    else:
        smoothed = average
    struct.pack_into('<f', result, 0x38, f32(smoothed * scale))
    return result, spec.sample_end


class SkyFrameworkClockOriginals(unittest.TestCase):
    @private_evidence
    def test_each_root_publication_receiver_and_frame_body_is_independently_pinned(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        for game, spec in CLOCKS.items():
            with self.subTest(game=game):
                value, bodies = originals(game)
                self.assertTrue(all(row['walk']['complete_static_walk'] for row in bodies.values()))
                rows = {entry: decode(cs, body) for entry, body in bodies.items()}

                def check(entry, at, mnemonic, operands):
                    ins = rows[entry][at]
                    self.assertEqual((ins.mnemonic, ins.op_str), (mnemonic, operands), hex(at))

                def rip_target(entry, at):
                    ins = rows[entry][at]
                    operand, = [op.mem for op in ins.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
                    return at + ins.size + operand.disp

                self.assertEqual(rip_target(spec.constructor, spec.table_load), spec.table)
                self.assertEqual(rip_target(spec.constructor, spec.publication), spec.root)
                self.assertEqual(rip_target(spec.owner, spec.root_load), spec.root)
                table_store = spec.table_load + rows[spec.constructor][spec.table_load].size
                check(spec.constructor, table_store, 'mov', 'qword ptr [rbx], rax')
                check(spec.owner, spec.frame_call, 'call', hex(spec.frame))
                register = 'rsi' if game == 'sky1' else 'r14'
                check(spec.owner, spec.frame_call - 3, 'mov', 'rcx, ' + register)
                self.assertTrue(dominates(bodies[spec.owner], spec.root_load, spec.frame_call))
                for address, ins in rows[spec.owner].items():
                    if spec.root_load < address < spec.frame_call:
                        writes = {ins.reg_name(reg) for reg in ins.regs_access()[1]}
                        aliases = ('rsi', 'esi', 'si', 'sil') if game == 'sky1' else ('r14', 'r14d', 'r14w', 'r14b')
                        self.assertTrue(writes.isdisjoint(aliases), hex(address))
                check(spec.frame, spec.timer_call, 'call', hex(spec.timer))
                check(spec.frame, 0x49025a if game == 'sky1' else 0x5bc61a, 'mov', 'rbx, rcx')
                words = {row['rva']: bytes.fromhex(row['code_hex']) for row in value['pointer_words']}
                self.assertEqual(struct.unpack('<Q', words[spec.table])[0] - value['preferred_image_base'],
                                 0x48f8d0 if game == 'sky1' else 0x5bbba0)
                for at, rva, fmt, scalar in spec.constants:
                    self.assertEqual(rip_target(spec.frame, at), rva)
                    self.assertEqual(words[rva][:struct.calcsize(fmt)], struct.pack(fmt, scalar))
                profile = select_profile(game, 'core-lifecycle')
                own = EXTERNAL_SKY_PROFILES[game]
                self.assertNotIn(game, PROFILES)
                self.assertEqual((own['sha256'], own['root'], own['table'], own['ring']),
                                 (spec.sha256, spec.root, spec.table, spec.ring))
                self.assertEqual(own['fields'], (None, 0x34, spec.ring + 4 * spec.capacity + 4, spec.capacity))
                self.assertEqual(own.get('scale', 0x3c), spec.scale)
                self.assertEqual(bool(own.get('has_capacity_word')), game == 'sky2')
                self.assertEqual({entry for entry, _, _ in own['pins']}, {spec.constructor, spec.owner, spec.frame, spec.timer})
                base = value['preferred_image_base']
                memory = words | {entry: bytes.fromhex(body['code_hex']) for entry, body in bodies.items()}
                process = SimpleNamespace(base=base, read=lambda address, size: memory[address - base][:size])
                verify_originals(process, profile, external=True)
                memory[spec.frame] = bytes(len(memory[spec.frame]))
                with self.assertRaisesRegex(ValueError, 'original constructor/producer differs'):
                    verify_originals(process, profile, external=True)
                if game == 'sky1':
                    check(spec.constructor, 0x481eaa, 'mov', 'ecx, 0x90')
                    check(spec.constructor, 0x481f19, 'lea', 'rdx, [rcx + 8]')
                    check(spec.frame, 0x490351, 'and', 'eax, 1')
                else:
                    check(spec.constructor, 0x5ac64d, 'lea', 'rdx, [rcx + 0x3c]')
                    check(spec.constructor, 0x5ac657, 'mov', 'dword ptr [rcx + 0x48], 0xf')
                    check(spec.frame, 0x5bc701, 'div', 'r8d')
                    check(spec.frame, 0x5bc765, 'je', '0x5bc780')

    @private_evidence
    def test_selected_original_clock_writes_and_bypass_match_independent_model(self):
        from unicorn.x86_const import UC_X86_REG_MXCSR, UC_X86_REG_RBX, UC_X86_REG_RIP, UC_X86_REG_XMM0, UC_X86_REG_XMM6

        for game, spec in CLOCKS.items():
            original, bodies = originals(game)
            base = original['preferred_image_base']
            words = pointer_words(original) + [(base + spec.root - 0x20, bytes(0x80))]
            for elapsed, force, mode in product((1. / 128, .03125, .125, .5), (False, True), (0, 1, 2)):
                with self.subTest(game=game, elapsed=elapsed, force=force, mode=mode):
                    uc = emulator(original, bodies, (spec.frame,), words)
                    uc.mem_map(RECEIVER, 0x1000)
                    data = bytearray([0xa5]) * 0x1000
                    before, lower, upper = 2., (1. / 60., 1. / 30., 1. / 120.)[mode], (30, 60, 90)[mode]
                    observed = before + elapsed
                    struct.pack_into('<dI', data, 0x10, before, 9)
                    struct.pack_into('<dI', data, 0x20, (.625, .9375, 0.)[mode], upper)
                    struct.pack_into('<f', data, spec.scale, (0., .5, -1.)[mode])
                    ring_values = [0. if mode == 0 else f32((i + 1) / 32.) for i in range(spec.capacity)]
                    struct.pack_into('<' + 'f' * spec.capacity, data, spec.ring, *ring_values)
                    next_pos = spec.ring + 4 * spec.capacity + 4
                    struct.pack_into('<II', data, next_pos, (0, spec.capacity - 1, 1)[mode],
                                     (0, spec.capacity - 1, spec.capacity)[mode])
                    data[spec.force] = int(force)
                    if game == 'sky2':
                        struct.pack_into('<f', data, 0x3c, .25)
                        struct.pack_into('<I', data, 0x8c, spec.capacity)
                        data[0xc1] = int(mode != 0)
                    want, stop = expected(game, spec, data, observed, lower, mode != 0)
                    uc.mem_write(RECEIVER, bytes(data))
                    uc.reg_write(UC_X86_REG_RBX, RECEIVER)
                    for register, number in ((UC_X86_REG_XMM0, observed), (UC_X86_REG_XMM6, lower)):
                        uc.reg_write(register, struct.unpack('<Q', struct.pack('<d', number))[0])
                    uc.reg_write(UC_X86_REG_MXCSR, 0x1f80)
                    uc.emu_start(base + spec.sample_begin, base + stop, timeout=1000000, count=400)
                    self.assertEqual(uc.reg_read(UC_X86_REG_RIP), base + stop)
                    self.assertEqual(bytes(uc.mem_read(RECEIVER, 0x1000)), bytes(want))


if __name__ == '__main__':
    unittest.main()
