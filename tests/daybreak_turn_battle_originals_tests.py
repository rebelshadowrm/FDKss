"""Replay pinned Daybreak mode reads and writes using only synthetic storage.

Regenerate each local fixture with freeze_engine_evidence.py for the recorded
executable SHA, one --entry for every routine in ``entries``, and --word for
the manager slot, table and table minus eight. The original writer and reader
spans run independently of surrounding allocation and callbacks.
"""
import hashlib
import json
from pathlib import Path
import unittest

from publication_fixtures import private_evidence


ROOT = Path(__file__).resolve().parents[1]
CASES = {
    'daybreak1': dict(
        sha='089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a',
        slot=0x90d480, table=0x7bc050, flag=0x3638, destructor=0x75690,
        entries=(0x338c0, 0x33cc0, 0x75150, 0x75690, 0x774c0, 0x7e800, 0x807e0),
        ctor=0x75150, type_write=0x75167, init=0x75538, zero_init='rbp',
        start=0x7e800, on=0x8066c, start_manager='rsi', start_adjacent=0,
        end=0x807e0, off=0x811ff, end_manager='r14', end_zeros={0x8117f},
        reader=0x774c0, join=0x774ed, controllers=(0x3560, 0x3568), targets=(0x1c8, 0x15d8),
        publish=0x33f43, published_ctor=0x33f39, retire=0x33a91, delete=0x33a8f,
    ),
    'daybreak2': dict(
        sha='2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27',
        slot=0xa7e3b8, table=0x90c3a0, flag=0x3ab8, destructor=0x87990,
        entries=(0x32150, 0x32500, 0x87300, 0x87990, 0x87a10, 0x899b0, 0x94060, 0x96080),
        ctor=0x87300, type_write=0x8731c, init=0x877b9, zero_init='rsi',
        start=0x94060, on=0x95a5a, start_manager='r14', start_adjacent=0xa5,
        end=0x96080, off=0x96a0d, end_manager='rdi', end_zeros={0x966e1},
        reader=0x899b0, join=0x899dd, controllers=(0x39c0, 0x39c8), targets=(0x228, 0x1608),
        publish=0x327e6, published_ctor=0x327dc, retire=0x322d5, delete=0x322d3,
    ),
}


def reaching_writes(body, decoded, at, aliases):
    predecessors = {}
    for edge in body['walk']['edges']:
        if not edge['external']:
            source, destination = (int(edge[key], 16) for key in ('source', 'destination'))
            predecessors.setdefault(destination, []).append(source)
    pending = list(predecessors[at])
    visited, writes = set(), set()
    while pending:
        previous = pending.pop()
        if previous in visited:
            continue
        visited.add(previous)
        instruction = decoded[previous]
        registers = {instruction.reg_name(reg) for reg in instruction.regs_access()[1]}
        if registers & aliases or previous not in predecessors:
            writes.add(previous)
        else:
            pending.extend(predecessors[previous])
    return writes


class DaybreakTurnBattleOriginals(unittest.TestCase):
    @private_evidence
    def test_each_own_manager_and_mode_contract(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP
        from pn_meshbatch_release_originals_tests import emulator, store, value
        from pn_framework_shutdown_originals_tests import set_stack
        from sky_window_size_originals_tests import decode
        from unicorn import UC_PROT_READ, UC_PROT_WRITE
        import unicorn.x86_const as registers

        header = (ROOT / 'src/windows/turn_battle.h').read_text(encoding='utf-8')
        disassembler = Cs(CS_ARCH_X86, CS_MODE_64)
        disassembler.detail = True
        for game, case in CASES.items():
            with self.subTest(game=game):
                fixture = ROOT / 'tests/fixtures' / f'{game}_turn_battle_originals.json'
                frozen = json.loads(fixture.read_bytes())
                self.assertEqual(frozen['executable_sha256'], case['sha'])
                self.assertIs(frozen['runtime_profile_accepted'], False)
                base = frozen['preferred_image_base']
                bodies = {row['entry']: row['function'] for row in frozen['fixtures']}
                self.assertEqual(set(bodies), set(case['entries']))
                decoded = {}
                for entry, body in bodies.items():
                    raw = bytes.fromhex(body['code_hex'])
                    checksum = hashlib.sha256(raw).hexdigest()
                    self.assertEqual(checksum, body['walk']['body_sha256'])
                    self.assertTrue(body['walk']['complete_static_walk'])
                    self.assertIn(f'{{{entry:#x},{len(raw)},"{checksum}"}}', header)
                    decoded.update(decode(disassembler, body))
                self.assertIn(','.join(f'{case[key]:#x}' for key in ('slot','table','flag')), header)
                words = {row['rva']: bytes.fromhex(row['code_hex']) for row in frozen['pointer_words']}
                self.assertEqual(int.from_bytes(words[case['table']], 'little'), base + case['destructor'])

                def rip(at):
                    ins = decoded[at]
                    mem, = (op.mem for op in ins.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP)
                    return at + ins.size + mem.disp

                self.assertEqual(rip(case['type_write']), case['table'])
                self.assertEqual(rip(case['publish']), case['slot'])
                self.assertEqual(rip(case['retire']), case['slot'])
                self.assertEqual(decoded[case['published_ctor']].op_str, hex(case['ctor']))
                self.assertEqual(decoded[case['delete']].op_str, 'qword ptr [rax]')
                self.assertEqual(case['delete']+decoded[case['delete']].size, case['retire'])
                definitions = reaching_writes(bodies[case['end']], decoded, case['off'], {'r15', 'r15d', 'r15w', 'r15b'})
                self.assertEqual(definitions, case['end_zeros'])
                for at in definitions:
                    self.assertEqual((decoded[at].mnemonic, decoded[at].op_str), ('xor', 'r15d, r15d'))

                uc = emulator(frozen, bodies, case['entries'], [(base+at, raw) for at, raw in words.items()])
                uc.mem_protect((base+case['slot']) & ~0xfff, 0x1000, UC_PROT_READ | UC_PROT_WRITE)
                manager, field, turn = 0x240000000, 0x240010000, 0x240020000
                field_target, turn_target = 0x240030000, 0x240040000
                for at in (manager, field, turn):
                    uc.mem_map(at, 0x5000)

                def register(name, amount):
                    uc.reg_write(getattr(registers, 'UC_X86_REG_' + name.upper()), amount)

                def run(start, end):
                    uc.emu_start(base+start, base+end, timeout=100000, count=32)
                    self.assertEqual(uc.reg_read(registers.UC_X86_REG_RIP), base+end)

                def instruction(at):
                    run(at,at+decoded[at].size)

                def check_write(at, alias, zero, initial, expected):
                    flag = manager + case['flag']
                    uc.mem_write(flag-1, b'\xa5' + initial + b'\xa5')
                    register(alias, manager)
                    if zero:
                        register(zero, 0)
                    instruction(at)
                    self.assertEqual(bytes(uc.mem_read(flag-1, 4)), b'\xa5' + expected + b'\xa5')

                register('rcx', manager)
                type_write = case['type_write']
                run(type_write, type_write + 14)
                self.assertEqual((value(uc, manager), value(uc, manager+8)), (base+case['table'], manager))
                check_write(case['init'], 'rdi', case['zero_init'], b'\xff\xa5', b'\0\0')
                check_write(case['on'], case['start_manager'], None, b'\0\xa5', bytes((1,case['start_adjacent'])))
                check_write(case['off'], case['end_manager'], 'r15', b'\1\xa5', b'\0\xa5')
                register('rax', manager)
                instruction(case['publish'])
                self.assertEqual(value(uc, base+case['slot']), manager)
                register('rsi', 0)
                instruction(case['retire'])
                self.assertEqual(value(uc, base+case['slot']), 0)

                for offset, at in zip(case['controllers'], (field, turn)):
                    store(uc, manager+offset, at)
                for at, offset, selected in zip((field,turn),case['targets'],(field_target,turn_target)):
                    store(uc, at+offset, selected)
                set_stack(uc)
                stack = uc.reg_read(registers.UC_X86_REG_RSP)
                for flag in (0,1,2,255):
                    register('rcx', manager)
                    register('rsp', stack)
                    store(uc, manager+case['flag'], flag, 1)
                    run(case['reader'],case['join'])
                    self.assertEqual(uc.reg_read(registers.UC_X86_REG_RCX), turn_target if flag else field_target)


if __name__ == '__main__':
    unittest.main()
