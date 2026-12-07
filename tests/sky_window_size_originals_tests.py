"""Replay selected Sky WM_SIZE branches and verify their original resize routing."""
import hashlib
from itertools import product
import json
from pathlib import Path
import struct
import unittest

from publication_fixtures import private_evidence
from scene_actor_spatial_originals_tests import machine
from trace_engine_calls import analyze_barrier


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixtures/sky_window_size_originals.json'
STATE = 0x200000000

WINDOWS = {
    'sky1': dict(callback=0x6975a0, case=0x697634, shared_exit=0x697e09, framework=0x8ff030,
                 registration=0x698870, callback_load=0x698c74, register_call=0x698cb2,
                 resize=0x697fe0, renderer=0x5079a0, renderer_global=0x8ff010, slot=0x805d30,
                 swap_chain_offset=0xea820),
    'sky2': dict(callback=0x7c6de0, case=0x7c6e74, shared_exit=0x7c76a2, framework=0xc60ec0,
                 registration=0x7c8130, callback_load=0x7c84b8, register_call=0x7c84f8,
                 resize=0x7c7880, renderer=0x63c2e0, renderer_global=0xc60ea0, slot=0xb1e150,
                 swap_chain_offset=0x3f8),
}


def profiles():
    fixture = json.loads(FIXTURE.read_bytes())
    if (fixture['format'], fixture['version']) != ('fdkss.sky-window-size-originals', 1):
        raise ValueError('Unexpected original window fixture format')
    rows = fixture['profiles']
    if {row['game'] for row in rows} != WINDOWS.keys() or len(rows) != len(WINDOWS):
        raise ValueError('Expected both selected Sky window profiles')
    pins = {row['id']: row['sha256'] for row in json.loads((ROOT / 'tools/game_test_profiles.json').read_bytes())['profiles']}
    for row in rows:
        game, switch, frozen = row['game'], row['switch'], row['frozen']
        if switch['executable_sha256'] != pins[game] or frozen['executable_sha256'] != pins[game]:
            raise ValueError('Original window fixture executable pins differ')
        yield WINDOWS[game], switch, frozen


def decode(decoder, function):
    start = int(function['walk']['function_rva'], 16)
    raw = bytes.fromhex(function['code_hex'])
    if hashlib.sha256(raw).hexdigest() != function['walk']['body_sha256']:
        raise ValueError('Original window fixture body hash differs')
    instructions = {}
    for row in function['instructions']:
        at = int(row['rva'], 16)
        offset, size = at - start, row['size']
        if not 0 <= offset < offset + size <= len(raw):
            raise ValueError('Original window instruction leaves its recorded body')
        instructions[at] = next(decoder.disasm(raw[offset:offset+size], at, count=1))
    return instructions


class SkyWindowOriginals(unittest.TestCase):
    @private_evidence
    def test_each_callback_and_resize_use_their_own_original_abi(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True

        def rip_target(instruction):
            operand, = [op.mem for op in instruction.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
            return instruction.address + instruction.size + operand.disp

        for expected, switch, frozen in profiles():
            callback, = switch['functions']
            selector, = switch['switch_cases']
            case = expected['case']
            self.assertEqual(int(callback['walk']['function_rva'], 16), expected['callback'])
            self.assertEqual((selector['input_u32'], int(selector['selected_rva'], 16)), (5, case))
            self.assertFalse(callback['walk']['complete_static_walk'])
            self.assertTrue(selector['projected_walk']['complete_static_walk'])
            self.assertEqual(selector['projected_walk']['body_sha256'], callback['walk']['body_sha256'])
            args = {(i.mnemonic, i.op_str) for at, i in decode(decoder, callback).items() if at < case}
            self.assertTrue({('mov', 'rsi, r8'), ('mov', 'r15, rcx')} <= args)
            raw = bytes.fromhex(callback['code_hex'])
            offset = case - expected['callback']
            self.assertEqual(rip_target(next(decoder.disasm(raw[offset:offset+7], case, count=1))), expected['framework'])
            functions = {row['entry']: row['function'] for row in frozen['fixtures']}
            self.assertTrue(all(f['walk']['complete_static_walk'] for f in functions.values()))
            imports = frozen['imports']
            registration = decode(decoder, functions[expected['registration']])
            load = registration[expected['callback_load']]
            self.assertEqual(rip_target(load), expected['callback'])
            self.assertEqual(registration[load.address + load.size].op_str, 'qword ptr [rbp - 0x58], rax')
            self.assertEqual(imports[hex(rip_target(registration[expected['register_call']]))], 'RegisterClassExA')
            resize = list(decode(decoder, functions[expected['resize']]).values())
            names = {imports.get(hex(rip_target(i))) for i in resize if i.mnemonic == 'call' and
                     any(op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP for op in i.operands)}
            self.assertEqual(names, {'GetClientRect', 'ClipCursor'})
            calls = [i for i, ins in enumerate(resize) if ins.mnemonic == 'call' and ins.op_str == 'qword ptr [rax + 0x18]']
            self.assertEqual(len(calls), 2)
            for i in calls:
                self.assertEqual(rip_target(resize[i-4]), expected['renderer_global'])
                self.assertEqual([ins.op_str for ins in resize[i-3:i]], ['r8d, edi', 'edx, ebx', 'rax, qword ptr [rcx]'])
            word, = frozen['pointer_words']
            self.assertEqual(word['rva'], expected['slot'])
            self.assertEqual(int.from_bytes(bytes.fromhex(word['code_hex']), 'little') - frozen['preferred_image_base'], expected['renderer'])
            renderer = functions[expected['renderer']]
            decoded = list(decode(decoder, renderer).values())
            field = f"rcx, qword ptr [rbx + {expected['swap_chain_offset']:#x}]"
            self.assertEqual(sum(i.mnemonic == 'mov' and i.op_str == field for i in decoded), 2)
            slot, = [i for i in decoded if (i.mnemonic, i.op_str) == ('mov', 'r10, qword ptr [rax + 0x68]')]
            call, = [i for i in decoded if (i.mnemonic, i.op_str) == ('call', 'r10')]
            self.assertTrue(analyze_barrier(renderer, slot.address, call.address)['barrier_on_every_static_path'])
            self.assertFalse(analyze_barrier(renderer, expected['renderer'], call.address)['barrier_on_every_static_path'])

    @private_evidence
    def test_selected_wm_size_branches_on_synthetic_state_without_game_calls(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_R15, UC_X86_REG_RCX, UC_X86_REG_RIP, UC_X86_REG_RSI

        def stop_at_resize(emu, address, size, context):
            emu.emu_stop()

        for expected, switch, frozen in profiles():
            callback, = switch['functions']
            raw = bytes.fromhex(callback['code_hex'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), callback['walk']['body_sha256'])
            base = frozen['preferred_image_base']
            start = base + expected['case']
            resize_call = start + 0x46
            offset = expected['case'] - expected['callback'] + 0x46
            self.assertEqual(raw[offset], 0xe8)
            self.assertEqual(resize_call + 5 + struct.unpack_from('<i', raw, offset + 1)[0], base + expected['resize'])
            shared_exit = base + expected['shared_exit']
            window = 0x1234
            for minimized, cached, enabled, blocked in product((0, 1), repeat=4):
                uc = machine(raw, base + expected['callback'], [(base + expected['framework'], struct.pack('<Q', STATE))])
                uc.mem_map(STATE, 0x1000)
                uc.mem_write(STATE + 8, bytes([enabled, 0xa5, blocked, cached]))
                uc.reg_write(UC_X86_REG_RSI, minimized)
                uc.reg_write(UC_X86_REG_R15, window)
                uc.hook_add(UC_HOOK_CODE, stop_at_resize, begin=resize_call, end=resize_call)
                uc.emu_start(start, shared_exit, timeout=100000, count=20)
                will_resize = not minimized and not cached and enabled and not blocked
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), resize_call if will_resize else shared_exit)
                self.assertEqual(bytes(uc.mem_read(STATE + 8, 4)), bytes([enabled, 0xa5, blocked, minimized]))
                if will_resize:
                    self.assertEqual(uc.reg_read(UC_X86_REG_RCX), window)


if __name__ == '__main__':
    unittest.main()
