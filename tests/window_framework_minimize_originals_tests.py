"""Check selected WM_SIZE arguments and Framework frame gates without game calls."""
import hashlib
from itertools import product
import json
from pathlib import Path
import struct
import unittest

from publication_fixtures import private_evidence
from scene_actor_spatial_originals_tests import machine
from sky_window_size_originals_tests import ROOT, decode
from verify_framework_restoration import PROFILES


FIXTURE = ROOT / 'tests/fixtures/window_framework_minimize_originals.json'
FRAMEWORK, WINDOW, STACK = 0x200000000, 0x200001000, 0x200002000
SELECTED = {
    'ysx': dict(window=0xd0bb18, publish=0x787219, factory=0x990ed0,
                setter=0x6a9320, resize=0x784b40, case_exit=0x785d41,
                gate=0x6a8d05, active=0x6a8d36, fallback=0x6a8d14, optional_window=False),
    'ysxpn': dict(window=0xe26850, publish=0x846a15, factory=0xa66a80,
                  setter=0x7619c0, resize=0x843710, case_exit=0x844aa6,
                  gate=0x761535, active=0x761566, fallback=0x761544, optional_window=True),
    'daybreak1': dict(window=0x90eda8, publish=0x4cefc2, factory=0x71c600,
                     setter=0x4003d0, resize=0x4cd040, case_exit=0x4cda34,
                     gate=0x3ffdc5, active=0x3ffdf6, fallback=0x3ffdd4, optional_window=False),
    'daybreak2': dict(window=0xa7ebc8, publish=0x66d2b6, factory=0x870ec0,
                     setter=0x5874d0, resize=0x66ad10, case_exit=0x66c046,
                     gate=0x586e58, active=0x586e86, fallback=0x586e64, optional_window=False),
    'horizon': dict(window=0xdb4b28, publish=0xad0ff5, factory=0xad53b0,
                    setter=0x6716a0, resize=0xacf490, case_exit=0xacfc5b,
                    gate=0x6717b6, active=0x6717e8, fallback=0x6717c5, optional_window=True),
}


def selections():
    data = json.loads(FIXTURE.read_bytes())
    if (data['format'], data['version']) != ('fdkss.window-framework-minimize-originals', 1):
        raise ValueError('Unexpected original minimize fixture format')
    rows = data['profiles']
    if {row['game'] for row in rows} != SELECTED.keys() or len(rows) != len(SELECTED):
        raise ValueError('Expected all five selected minimize profiles')
    for record in rows:
        frozen = record['frozen']
        profile = PROFILES[Path(frozen['executable']).name.lower()]
        functions = {f['entry']: f['function'] for f in frozen['fixtures']}
        frame = functions[profile['frame']]
        if frozen['executable_sha256'] != profile['sha256'] or frame['walk']['body_sha256'] != profile['body_hash']:
            raise ValueError('Minimize fixture pins differ from the accepted Framework profile')
        yield record, SELECTED[record['game']], profile, functions


class FrameworkMinimizeOriginals(unittest.TestCase):
    @private_evidence
    def test_selected_window_case_arguments_and_resize_guard(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_IMM, X86_OP_MEM, X86_REG_RIP
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_EDX, UC_X86_REG_R14, UC_X86_REG_RCX,
                                      UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP)

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True

        def rip_target(instruction):
            operand, = [op.mem for op in instruction.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
            return instruction.address + instruction.size + operand.disp

        total_cases = 0
        for record, expected, framework, functions in selections():
            case, callback, frozen, window = (record[k] for k in ('case', 'callback', 'frozen', 'window'))
            self.assertEqual(case['input_u32'], 5)
            self.assertEqual(case['projected_walk']['body_sha256'], callback['walk']['body_sha256'])
            self.assertEqual(window['class_name'], '.?AVWindowWin32@os@ph3lib@@')
            base = frozen['preferred_image_base']
            raw = bytes.fromhex(callback['code_hex'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), callback['walk']['body_sha256'])
            start = int(callback['walk']['function_rva'], 16)
            at = int(case['selected_rva'], 16)
            offset = at - start
            selected = []
            for ins in cs.disasm(raw[offset:offset+96], at):
                selected.append(ins)
                if ins.mnemonic == 'jmp':
                    break
            self.assertEqual((selected[0].mnemonic, selected[1].mnemonic, selected[1].op_str), ('cmp', 'setne', 'bl'))
            wparam = {'rsi': UC_X86_REG_RSI, 'r14': UC_X86_REG_R14}[cs.reg_name(selected[0].operands[0].reg)]
            self.assertEqual(selected[0].operands[1].imm, 1)
            self.assertEqual([rip_target(ins) for ins in selected if ins.mnemonic == 'mov' and ins.op_str.startswith('rcx, qword ptr [rip')],
                             [expected['window'], framework['root']])
            calls = [ins for ins in selected if ins.mnemonic == 'call']
            self.assertEqual(calls[0].op_str, 'qword ptr [rax + 0x30]')
            self.assertTrue(all(ins.operands[0].type == X86_OP_IMM for ins in calls[1:]))
            self.assertEqual([ins.operands[0].imm for ins in calls[1:]], [expected['setter'], expected['resize']])
            resize_call = base + calls[2].address
            self.assertTrue(functions[expected['resize']]['walk']['complete_static_walk'])
            word, = frozen['pointer_words']
            table, virtual = int(window['table'], 16), int(window['target'], 16)
            slot = table + 0x30
            self.assertEqual(word['rva'], slot)
            pointer = bytes.fromhex(word['code_hex'])
            self.assertEqual(int.from_bytes(pointer, 'little'), base + virtual)
            factory = list(decode(cs, functions[expected['factory']]).values())
            table_loads = [ins for ins in factory if ins.mnemonic == 'lea' and ins.op_str.startswith('rcx, [rip')]
            self.assertEqual([rip_target(ins) for ins in table_loads], [table])
            self.assertIn(('mov', 'qword ptr [rax], rcx'), [(ins.mnemonic, ins.op_str) for ins in factory])
            publish = expected['publish']
            registration, = [f for f in functions.values()
                             if int(f['walk']['function_rva'], 16) <= publish < int(f['walk']['end_rva'], 16)]
            publication = list(decode(cs, registration).values())
            publish_index = next(i for i, ins in enumerate(publication) if ins.address == publish)
            self.assertEqual(rip_target(publication[publish_index]), expected['window'])
            self.assertEqual((publication[publish_index - 4].mnemonic, publication[publish_index - 4].op_str),
                             ('call', hex(expected['factory'])))
            virtual_body = decode(cs, functions[virtual])
            setter_body = decode(cs, functions[expected['setter']])
            for body in (virtual_body, setter_body):
                cursor_imports = {frozen['imports'].get(hex(rip_target(ins))) for ins in body.values()
                                  if ins.mnemonic == 'call' and ins.op_str.startswith('qword ptr [rip')}
                self.assertIn('ShowCursor', cursor_imports)

            presence = (False, True) if expected['optional_window'] else (True,)
            for minimized, window_present in product((False, True), presence):
                words = [(base + expected['window'], struct.pack('<Q', WINDOW if window_present else 0)),
                         (base + framework['root'], struct.pack('<Q', FRAMEWORK)), (base + slot, pointer),
                         (base + virtual, b'\xc3'), (base + expected['setter'], b'\xc3')]
                uc = machine(raw, base + start, words)
                uc.mem_map(FRAMEWORK, 0x3000)
                uc.mem_write(WINDOW, struct.pack('<Q', base + table))
                uc.reg_write(UC_X86_REG_RSP, STACK + 0x800)
                uc.reg_write(wparam, int(minimized))
                received = []

                def capture(emu, address, size, context):
                    received.append((address - base, emu.reg_read(UC_X86_REG_RCX), emu.reg_read(UC_X86_REG_EDX)))

                def stop(emu, address, size, context):
                    emu.emu_stop()

                for target in (virtual, expected['setter']):
                    site = base + target
                    uc.hook_add(UC_HOOK_CODE, capture, begin=site, end=site)
                uc.hook_add(UC_HOOK_CODE, stop, begin=resize_call, end=resize_call)
                end = base + expected['case_exit']
                uc.emu_start(base + at, end, timeout=100000, count=48)
                flag = int(not minimized)
                expected_calls = [(virtual, WINDOW, flag)] if window_present else []
                expected_calls.append((expected['setter'], FRAMEWORK, flag))
                self.assertEqual(received, expected_calls)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), end if minimized else resize_call)
                total_cases += 1
        self.assertEqual(total_cases, 14)

    @private_evidence
    def test_original_framework_write_feeds_the_first_frame_guard(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_RCX, UC_X86_REG_RIP, UC_X86_REG_RSP

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True

        def stop(emu, address, size, context):
            emu.emu_stop()

        total_cases = 0
        for record, expected, framework, functions in selections():
            base = record['frozen']['preferred_image_base']
            setter, frame = expected['setter'], framework['frame']
            setter_function, frame_function = functions[setter], functions[frame]
            original = decode(cs, setter_function)
            self.assertEqual((original[setter + 4].mnemonic, original[setter + 4].op_str), ('mov', 'byte ptr [rcx + 9], dl'))
            self.assertEqual((original[setter + 7].mnemonic, original[setter + 7].op_str), ('test', 'dl, dl'))
            zero_tail = base + original[setter + 9].operands[0].imm
            first_call = base + next(ins.address for ins in original.values() if ins.mnemonic == 'call')
            gate = decode(cs, frame_function)[expected['gate']]
            self.assertEqual((gate.mnemonic, gate.op_str), ('cmp', 'byte ptr [rcx + 9], 0'))
            active, fallback = base + expected['active'], base + expected['fallback']
            original_frame = [(base + frame, bytes.fromhex(frame_function['code_hex']))]
            for flag, alternate in product((0, 1), repeat=2):
                uc = machine(bytes.fromhex(setter_function['code_hex']), base + setter, original_frame)
                uc.mem_map(FRAMEWORK, 0x3000)
                uc.mem_write(FRAMEWORK + 8, bytes([0xa5, 0xa5, 0xa5, 0xa5, alternate]))
                uc.reg_write(UC_X86_REG_RSP, STACK + 0x800)
                uc.reg_write(UC_X86_REG_RCX, FRAMEWORK)
                uc.reg_write(UC_X86_REG_EDX, flag)
                uc.hook_add(UC_HOOK_CODE, stop, begin=zero_tail, end=zero_tail)
                uc.emu_start(base + setter, first_call, timeout=100000, count=16)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), first_call if flag else zero_tail)
                self.assertEqual(bytes(uc.mem_read(FRAMEWORK + 8, 5)), bytes([0xa5, flag, 0xa5, 0xa5, alternate]))
                uc.reg_write(UC_X86_REG_RCX, FRAMEWORK)
                uc.hook_add(UC_HOOK_CODE, stop, begin=fallback, end=fallback)
                uc.emu_start(base + expected['gate'], active, timeout=100000, count=16)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), active if flag or alternate else fallback)
                total_cases += 1
        self.assertEqual(total_cases, 20)


if __name__ == '__main__':
    unittest.main()
