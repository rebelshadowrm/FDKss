"""Replay the original renderer paths up to and after inert Present calls."""
import hashlib
from itertools import product
import json
from pathlib import Path
import struct
import unittest
from uuid import UUID

from daybreak1_framework_timing_originals_tests import dominates
from inspect_renderer_present import binding
from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RENDERER, RETURN, emulator, store, value
from pn_meshbatch_worker_originals_tests import pointer_words
from publication_fixtures import private_evidence
from renderer_accounting_originals_tests import originals as renderer_originals
from run_game_tests import select_profile
from sky_window_size_originals_tests import decode
from trace_engine_ownership import analyze_aliases


FIXTURE = Path(__file__).parent / 'fixtures/renderer_present_originals.json'
SWAP_CHAIN = 0x205000000
SWAP_TABLE = SWAP_CHAIN + 0x1000
PRESENT_STUB = SWAP_CHAIN + 0x2000
EVENT_STUB = SWAP_CHAIN + 0x3000
EVENT_HANDLE = 0x7ab


def originals():
    value = json.loads(FIXTURE.read_bytes())
    if (value['format'], value['version']) != ('fdkss.renderer-present-originals', 1):
        raise ValueError('Unexpected renderer Present originals')
    return value['profiles']


class RendererPresentOriginals(unittest.TestCase):
    @private_evidence
    def test_typed_present_and_factory_slot_publication(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        profiles = originals()
        parents = renderer_originals()
        self.assertEqual(profiles.keys(), parents.keys())
        for game, item in profiles.items():
            with self.subTest(game=game):
                frozen = item['frozen']
                parent = parents[game]
                self.assertEqual(frozen['executable_sha256'], parent['frozen']['executable_sha256'])
                self.assertEqual(item['table'], parent['table'])
                self.assertEqual(item['base_ctor'], parent['base_ctor'])
                bodies = {row['entry']: row['function'] for row in frozen['fixtures']}
                self.assertTrue(all(body['walk']['complete_static_walk'] for body in bodies.values()))
                reader = binding(select_profile(game, 'core-lifecycle'))
                self.assertEqual(int(reader['primary_table_rva'], 16), item['table'])
                self.assertEqual(reader['present_slot'], item['present_slot'])
                self.assertEqual(int(reader['present_counter_offset'], 16), item['counter_offset'])
                present_body = bytes.fromhex(bodies[item['present']]['code_hex'])
                expected_pins = [('present', item['present'], present_body)]
                for index, helper in enumerate(item['present_helpers'], start=1):
                    expected_pins.append((f'present-helper-{index}', helper['entry'], bytes.fromhex(helper['code_hex'])))
                self.assertEqual([pin for pin in reader['originals'] if pin['role'].startswith('present')],
                                 [dict(role=role, rva=hex(rva), bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                                  for role, rva, raw in expected_pins])
                base = frozen['preferred_image_base']
                words = {at - base: raw for at, raw in pointer_words(frozen)}
                locator = int.from_bytes(words[item['table'] - 8], 'little') - base
                signature, displacement, constructor, descriptor, _, self_rva = struct.unpack('<6I',
                    b''.join(words[locator + offset] for offset in (0, 8, 16)))
                self.assertEqual((signature, displacement, constructor, self_rva), (1, 0, 0, locator))
                name = b''.join(words[descriptor + 16 + offset] for offset in (0, 8, 16, 24)).split(b'\0')[0]
                self.assertEqual(name, b'.?AVRenderDeviceDX11@fdk@@')
                for kind in ('setup', 'present'):
                    slot = item['table'] + 8 * item[kind + '_slot']
                    self.assertEqual(int.from_bytes(words[slot], 'little') - base, item[kind])

                setup = bodies[item['setup']]
                rows = decode(cs, setup)
                factory = rows[item['factory_call']]
                if item['factory_thunk'] is not None:
                    entry = item['factory_thunk']
                    self.assertEqual(factory.operands[0].imm, entry)
                    factory = next(cs.disasm(words[entry], entry, count=1))
                    self.assertEqual(factory.mnemonic, 'jmp')
                else:
                    self.assertEqual(factory.mnemonic, 'call')
                operand = factory.operands[0]
                self.assertEqual((operand.type, operand.mem.base), (X86_OP_MEM, X86_REG_RIP))
                iat = factory.address + factory.size + operand.mem.disp
                self.assertEqual(frozen['imports'][hex(iat)], 'CreateDXGIFactory1')
                guid_rva = item['factory_guid']
                guid = UUID(bytes_le=words[guid_rva] + words[guid_rva + 8])
                self.assertEqual(guid, UUID('770aae78-f26f-4dba-a829-253c83d1b387'))
                guid_loads = [ins for ins in rows.values() if item['factory_call'] - 32 <= ins.address < item['factory_call'] and
                              ins.mnemonic == 'lea' and ins.reg_name(ins.operands[0].reg) == 'rcx' and
                              ins.operands[1].mem.base == X86_REG_RIP]
                self.assertTrue(guid_loads)
                guid_load = guid_loads[-1]
                self.assertEqual(guid_load.address + guid_load.size + guid_load.operands[1].mem.disp, guid_rva)
                create = rows[item['swap_create']]
                self.assertEqual((create.mnemonic, create.operands[0].mem.disp), ('call', 0x50))
                out = rows[item['swap_out']]
                self.assertEqual((out.mnemonic, out.reg_name(out.operands[0].reg), out.operands[1].mem.disp),
                                 ('lea', 'r9', item['swap_offset']))
                self.assertTrue(dominates(setup, item['factory_call'], create.address))
                hypothesis = 0x180000
                slot = hypothesis + item['swap_offset']
                aliases = analyze_aliases(setup, [(slot, 8)], hypothesis)
                self.assertTrue(any(row['rva'] == hex(create.address) and row['register_addresses'].get('r9') == [hex(slot)]
                                    for row in aliases['escapes'] if 'register_addresses' in row))

                paths = decode(cs, bodies[item['present']])
                for site in item['present_calls']:
                    self.assertEqual((paths[site].mnemonic, paths[site].operands[0].mem.disp), ('call', 0x40))
                helpers = item['present_helpers']
                for fragment in helpers:
                    raw = bytes.fromhex(fragment['code_hex'])
                    self.assertEqual(hashlib.sha256(raw).hexdigest(), fragment['sha256'])
                    self.assertIs(fragment['registered'], False)
                    anchor = paths[fragment['anchor_rva']]
                    self.assertEqual(anchor.bytes.hex(), fragment['anchor_hex'])
                    self.assertEqual(anchor.operands[0].imm, fragment['entry'])
                    decoded = list(cs.disasm(raw, fragment['entry']))
                    self.assertEqual(decoded[-1].address + decoded[-1].size, fragment['end'])
                    paths.update((ins.address, ins) for ins in decoded)
                update, = [ins for ins in paths.values() if ins.mnemonic == 'lock inc']
                self.assertEqual((update.operands[0].size, update.operands[0].mem.disp), (4, item['counter_offset']))
                signals = [ins for ins in paths.values() if ins.mnemonic in ('call', 'jmp') and ins.operands[0].type == X86_OP_MEM
                           and ins.operands[0].mem.base == X86_REG_RIP and
                           ins.address + ins.size + ins.operands[0].mem.disp == item['event_iat']]
                self.assertEqual(len(signals), 1)
                self.assertEqual(frozen['imports'][hex(item['event_iat'])], 'SetEvent')

    @private_evidence
    def test_present_arguments_generation_order_and_event_use(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_R8, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX

        for game, item in originals().items():
            frozen = item['frozen']
            base = frozen['preferred_image_base']
            bodies = {row['entry']: row['function'] for row in frozen['fixtures']}
            entry = item['present']
            offsets = [item[key] for key in ('swap_offset', 'tearing_offset', 'counter_offset', 'event_offset')]
            swap, tearing, generation, event = (RENDERER + offset for offset in offsets)
            flag_offset = item['flag_offset']
            flag = generation + 4 if flag_offset is None else RENDERER + flag_offset
            words = [(SWAP_CHAIN, SWAP_TABLE.to_bytes(8, 'little')), (SWAP_TABLE + 0x40, PRESENT_STUB.to_bytes(8, 'little')),
                     (PRESENT_STUB, b'\xc3'), (EVENT_STUB, b'\xc3'), (base + item['event_iat'], EVENT_STUB.to_bytes(8, 'little'))]
            words.extend((base + helper['entry'], bytes.fromhex(helper['code_hex'])) for helper in item['present_helpers'])
            for sync, allow_tearing, hresult in product((0, 1, 255), (0, 1), (0, 0x887a0005)):
                with self.subTest(game=game, sync=sync, allow_tearing=allow_tearing, hresult=hresult):
                    uc = emulator(frozen, bodies, (entry,), words)
                    for page in sorted({address & ~0xfff for address in (swap, tearing, generation, event, flag)}):
                        uc.mem_map(page, 0x1000)
                    store(uc, swap, SWAP_CHAIN)
                    store(uc, tearing, allow_tearing, 1)
                    store(uc, generation, 0xffffffff, 4)
                    store(uc, flag, 0x5a, 1)
                    store(uc, event, EVENT_HANDLE)
                    set_stack(uc)
                    uc.reg_write(UC_X86_REG_RCX, RENDERER)
                    uc.reg_write(UC_X86_REG_RDX, 0x12345600 | sync)
                    calls = []
                    expected_flag = 0x5a if flag_offset is None else 1

                    def present(machine, _address, _size, _):
                        calls.append(('present', machine.reg_read(UC_X86_REG_RCX), machine.reg_read(UC_X86_REG_RDX),
                                      machine.reg_read(UC_X86_REG_R8), value(machine, generation, 4), value(machine, flag, 1)))
                        machine.reg_write(UC_X86_REG_RAX, hresult)

                    def signal(machine, _address, _size, _):
                        calls.append(('signal', machine.reg_read(UC_X86_REG_RCX),
                                      value(machine, generation, 4), value(machine, flag, 1)))
                        machine.reg_write(UC_X86_REG_RAX, 0 if hresult else 1)

                    uc.hook_add(UC_HOOK_CODE, present, begin=PRESENT_STUB, end=PRESENT_STUB)
                    uc.hook_add(UC_HOOK_CODE, signal, begin=EVENT_STUB, end=EVENT_STUB)
                    bounded_run(uc, base + entry, RETURN)
                    self.assertEqual(calls, [
                        ('present', SWAP_CHAIN, sync, 0x200 if allow_tearing and sync == 0 else 0, 0xffffffff, 0x5a),
                        ('signal', EVENT_HANDLE, 0, expected_flag),
                    ])
                    self.assertEqual(uc.reg_read(UC_X86_REG_RAX), 0)
                    self.assertEqual(value(uc, generation, 4), 0)
                    self.assertEqual(value(uc, flag, 1), expected_flag)


if __name__ == '__main__':
    unittest.main()
