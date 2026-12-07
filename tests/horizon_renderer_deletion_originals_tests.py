"""Replay typed Horizon renderer-accounting deletion routes using inert calls."""
from itertools import product
import json
from pathlib import Path
import struct
from typing import NamedTuple
import unittest

from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RENDERER, RETURN, emulator, store, value
from pn_meshbatch_worker_originals_tests import pointer_words
from publication_fixtures import private_evidence
from renderer_accounting_originals_tests import signed_dword
from sky_window_size_originals_tests import decode
from freeze_engine_evidence import fixed_rcx_tail_target
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).parent / 'fixtures/horizon_renderer_deletion_originals.json'
ROOT, COUNTER_OFFSET = 0xd61450, 0x2bf3a8
OBJECT, TEXTURE_ADJUSTOR, SIZED_DELETE = 0x200800000, 0x67e068, 0xab3680
GRAPHICS_TABLE, RESOURCE_TABLE, TEXTURE_SECONDARY_TABLE = 0xb3e388, 0xb67418, 0xb6ae18


class DeletingRoute(NamedTuple):
    name: str
    entry: int
    table: int
    amount: int
    counter: int
    size: int
    free_call: int
    final_table: int


TEXTURE_ROUTE = DeletingRoute('Texture', 0x67e2a0, 0xb6ade0, 0x50, 0, 0x58, 0x67e308, RESOURCE_TABLE)
ROUTES = (
    DeletingRoute('GPUBuffer', 0x67e0b0, 0xb6ae88, 8, 1, 0x20, 0x67e0f6, GRAPHICS_TABLE),
    DeletingRoute('IndexBuffer', 0x67e140, 0xb6ae60, 0xc, 1, 0x20, 0x67e17c, 0xb6ae60),
    TEXTURE_ROUTE,
    DeletingRoute('VertexBuffer', 0x67e320, 0xb6ae38, 0xc, 1, 0x20, 0x67e35c, 0xb6ae38),
)


def originals():
    frozen = json.loads(FIXTURE.read_bytes())
    if (frozen['format'], frozen['version'], frozen['executable_sha256']) != (
            'fdkss.frozen_engine_evidence', 1, PROFILES['kai.exe']['sha256']):
        raise ValueError('Unexpected Horizon renderer deletion fixture identity')
    return frozen, {row['entry']: row['function'] for row in frozen['fixtures']}


class HorizonRendererDeletionOriginals(unittest.TestCase):
    @private_evidence
    def test_typed_tables_and_selected_original_code_routes(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        frozen, bodies = originals()
        self.assertEqual(set(bodies), {route.entry for route in ROUTES})
        self.assertTrue(all(body['walk']['complete_static_walk'] for body in bodies.values()))
        base = frozen['preferred_image_base']
        words = {at - base: raw for at, raw in pointer_words(frozen)}

        def pointer(at):
            return int.from_bytes(words[at], 'little') - base

        def table_type(table, name, expected_offset, entry):
            locator = pointer(table - 8)
            raw = b''.join(words[locator + at] for at in range(0, 24, 8))
            signature, offset, constructor, descriptor, _, self_rva = struct.unpack('<6I', raw)
            self.assertEqual((signature, offset, constructor, self_rva), (1, expected_offset, 0, locator))
            name_bytes = f'.?AV{name}@fdk@@'.encode('ascii') + b'\0'
            raw_name = b''.join(words[descriptor + 16 + at] for at in range(0, len(name_bytes), 8))
            self.assertEqual(raw_name[:len(name_bytes)], name_bytes)
            self.assertEqual(pointer(table), entry)

        for route in ROUTES:
            table_type(route.table, route.name, 0, route.entry)
        table_type(TEXTURE_SECONDARY_TABLE, 'Texture', 16, TEXTURE_ADJUSTOR)
        table_type(GRAPHICS_TABLE, 'GraphicsResource', 0, 0x3711c0)
        table_type(RESOURCE_TABLE, 'ResourceBase', 0, 0x65eec0)
        thunk, = frozen['tail_thunks']
        self.assertEqual(thunk['entry'], TEXTURE_ADJUSTOR)
        self.assertEqual(fixed_rcx_tail_target(bytes.fromhex(thunk['code_hex']), TEXTURE_ADJUSTOR, 16), TEXTURE_ROUTE.entry)

        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        for route in ROUTES:
            with self.subTest(route=route.name):
                code = decode(decoder, bodies[route.entry])
                reads = [i.address + i.size + op.mem.disp for i in code.values() if i.mnemonic == 'mov'
                         for op in i.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
                self.assertEqual(reads, [ROOT])
                amount, = [i for i in code.values() if i.mnemonic == 'mov' and i.op_str.startswith('eax, dword ptr [rbx +')]
                self.assertEqual((amount.operands[1].size, amount.operands[1].mem.disp), (4, route.amount))
                update, = [i for i in code.values() if i.mnemonic == 'lock add']
                self.assertEqual((update.operands[0].size, update.operands[0].mem.disp),
                                 (8, COUNTER_OFFSET + route.counter * 8))
                self.assertEqual([i.op_str for i in code.values() if i.mnemonic == 'neg'], ['eax'])
                self.assertEqual(code[route.free_call].op_str, hex(SIZED_DELETE))

    @private_evidence
    def test_counter_arithmetic_canaries_and_optional_deallocation(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP

        frozen, bodies = originals()
        base = frozen['preferred_image_base']
        table_words = pointer_words(frozen)
        thunk, = frozen['tail_thunks']
        thunk_bytes = bytes.fromhex(thunk['code_hex'])
        counter = RENDERER + COUNTER_OFFSET
        cases = [(route, False) for route in ROUTES] + [(TEXTURE_ROUTE, True)]
        for selected, renderer, flag, amount in product(cases, (False, True), range(4), (0, 1, 0x7fffffff, 0x80000000, 0xffffffff)):
            route, secondary = selected
            with self.subTest(route=route.name, secondary=secondary, renderer=renderer, flag=flag, amount=amount):
                words = table_words + [(base + ROOT, (RENDERER if renderer else 0).to_bytes(8, 'little'))]
                if secondary:
                    words += [(base + TEXTURE_ADJUSTOR, thunk_bytes)]
                uc = emulator(frozen, bodies, (route.entry,), words)
                uc.mem_map(OBJECT, 0x1000)
                uc.mem_map(counter & ~0xfff, 0x1000)
                data = bytearray(b'\xa5' * 0x100)
                struct.pack_into('<I', data, route.amount, amount)
                uc.mem_write(OBJECT, bytes(data))
                initial = [2**64 - 2, 3, 0x54]
                expected = initial.copy()
                if renderer:
                    expected[route.counter] = (expected[route.counter] + signed_dword((-amount) & 0xffffffff)) % 2**64
                for index, raw in enumerate(initial):
                    store(uc, counter + index * 8, raw)
                store(uc, counter - 8, 0xfedc)
                store(uc, counter + 24, 0x1234)
                set_stack(uc)
                uc.reg_write(UC_X86_REG_RCX, OBJECT + (16 if secondary else 0))
                uc.reg_write(UC_X86_REG_RDX, flag)
                calls = []

                def inert_delete(machine, address, size, _):
                    calls.append((machine.reg_read(UC_X86_REG_RCX), machine.reg_read(UC_X86_REG_RDX)))
                    self.assertEqual(value(machine, OBJECT), base + route.final_table)
                    self.assertEqual([value(machine, counter + i * 8) for i in range(3)], expected)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                start = TEXTURE_ADJUSTOR if secondary else route.entry
                uc.hook_add(UC_HOOK_CODE, inert_delete, begin=base + route.free_call, end=base + route.free_call)
                bounded_run(uc, base + start, RETURN)
                self.assertEqual(calls, [(OBJECT, route.size)] if flag & 1 else [])
                self.assertEqual(uc.reg_read(UC_X86_REG_RAX), OBJECT)
                self.assertEqual([value(uc, counter + at) for at in (-8, 0, 8, 16, 24)], [0xfedc, *expected, 0x1234])
                struct.pack_into('<Q', data, 0, base + route.final_table)
                if route.name == 'Texture':
                    struct.pack_into('<2Q', data, 8, 0, base + GRAPHICS_TABLE)
                self.assertEqual(bytes(uc.mem_read(OBJECT, len(data))), data)


if __name__ == '__main__':
    unittest.main()
