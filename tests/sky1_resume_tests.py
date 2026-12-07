"""Opt-in Sky1 native startup/save-selection evidence, not gameplay acceptance.

Reconstruct the private fixture from the exact build, its recorded 17 primary
entries, pointer/data ranges and two bounded leaves. No game is launched here.
"""
import hashlib
import json
from pathlib import Path
import struct
import unittest

from publication_fixtures import private_evidence


BUILD = '4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf'
PINS = {
    0x2a420: (2075, '062fe530ef69ddbbd14e900f5960d923eb9e2851976cbf27d1f61a17add818fe'),
    0x2ad80: (542, 'a02457f1c1972dbb764724051ce22356e2cffb41d84e8291acc68fbf5d9d457c'),
    0x2ee70: (566, '105acebad0d8e1093fa39d8979effd95c2244026d8bbdda04e04f139e4c2821b'),
    0x2f850: (275, '5d1aba5846a861df713d4fc24e0f8724fbcd72f849a15c4a8f4d3436ca7b0d45'),
    0x2f970: (322, '8121f3acf0863930a43fe034bd047d582b5e48a321b06f28a7a65f8d6bcb951d'),
    0x357070: (389, 'ff25a2dccf2b037cfb51a0e930673bfbb8bdcfa78c0d63e2ed0b102f00a946d9'),
    0x357b40: (94, 'bad39bd1b541be0d295bebfd1d87c945c726bc7691cbe4a3d7a3dda37dd08d1f'),
    0x35d4c0: (99, '3bd29dd2a15f3104181c222d0b902305aac451f14bc1878bdbfa035256031cf6'),
    0x361350: (741, '5de20a7195d3f10f98e2bbfc3543c65f983efae0dcdb8a2d255598caba48f5a5'),
    0x363bb0: (771, 'fc38c23e85f6cf56f0a9d52e4abb31b8c8d70c5d3985a3c67d74de3c2d019833'),
    0x3639d0: (465, 'f9eafe0112d633008e29c1044b92c2c26f08f30d241753ca0bd66e5c2a4b8798'),
    0x55c340: (891, 'f047361da6c46e625ee8661dcbc21be70e77480d12722c0953eb6be6f0d1951d'),
    0x55d140: (150, 'f8b908f99d531e58a8f16932de5ee0a366557008b3fa445a64f53e0647b4c17c'),
    0x55e490: (504, 'ac249ac694b2f64a9a751f13cd4ac28e19a9bbf753a9f7f5c23d903be7cb5893'),
    0x5661b0: (60, '49b13323619b9b9c620a602b64305a7aed9f4a5f59880b922e777dc5d9929bb7'),
    0x5606e0: (9040, '85b0582505294a559706a216e89310315a883c6a74f990eadf921b2b4cf3cdd2'),
    0x244140: (91, 'defdaf65d6e114ff989639253ef2907a90f5ab8b4e58009982df9ee1b17d73ec'),
}


class Sky1ResumeTests(unittest.TestCase):
    def evidence(self):
        # Import the private decoder only after the decorator has opted in.
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        value = json.loads((Path(__file__).parent / 'fixtures/sky1_resume_originals.json').read_text(encoding='utf-8'))
        self.assertEqual(value['executable_sha256'], BUILD)
        self.assertFalse(value['runtime_profile_accepted'])
        self.rows = {row['entry']: row['function'] for row in value['fixtures']}
        self.assertEqual(set(self.rows), set(PINS))
        self.ins = {}
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        for entry, row in self.rows.items():
            raw = bytes.fromhex(row['code_hex'])
            size, digest = PINS[entry]
            self.assertEqual((len(raw), hashlib.sha256(raw).hexdigest()), (size, digest))
            self.assertEqual(row['walk']['body_sha256'], digest)
            self.assertTrue(row['walk']['complete_static_walk'])
            self.assertEqual(row['walk']['unresolved'], [])
            decoded = {i.address: i for i in decoder.disasm(raw, entry)}
            self.assertEqual(sum(i.size for i in decoded.values()), size)
            # Decode originals again; recorded instruction labels are not the oracle.
            for instruction in row['instructions']:
                at = int(instruction['rva'], 16)
                self.assertIn(at, decoded)
                self.assertEqual(decoded[at].bytes.hex(), instruction['code_hex'])
            self.ins.update(decoded)
        return value

    def op(self, address, mnemonic, operands):
        instruction = self.ins[address]
        self.assertEqual((instruction.mnemonic, instruction.op_str), (mnemonic, operands), hex(address))
        return instruction

    def rip(self, address, target):
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP
        instruction = self.ins[address]
        targets = [instruction.address + instruction.size + o.mem.disp for o in instruction.operands
                   if o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP]
        self.assertEqual(targets, [target], hex(address))

    def reachable(self, entry, start, target, choices):
        """Selected ordinary CFG paths; calls return, exceptional edges unmodeled."""
        row = self.rows[entry]
        allowed = {int(i['rva'], 16) for i in row['instructions']}
        todo, visited = [start], set()
        while todo:
            at = todo.pop()
            if at == target:
                return True
            if at in visited or at not in allowed:
                continue
            visited.add(at)
            instruction = self.ins[at]
            mnemonic = instruction.mnemonic
            after = at + instruction.size
            if mnemonic in ('ret', 'int3'):
                continue
            if mnemonic.startswith('j'):
                self.assertTrue(instruction.op_str.startswith('0x'))
                destination = int(instruction.op_str, 16)
                if mnemonic == 'jmp':
                    todo.append(destination)
                elif at in choices:
                    todo.append(destination if choices[at] else after)
                else:
                    todo.extend((after, destination))
            else:
                todo.append(after)
        return False

    @private_evidence
    def test_registered_argument_consumer_and_one_shot_startup(self):
        value = self.evidence()
        words = {r['rva']: bytes.fromhex(r['code_hex']) for r in value['selected_pointer_words']}
        self.assertEqual(struct.unpack('<Q', words[0x7da5b0])[0] - 0x140000000, 0x2ad80)
        self.rip(0x2a46c, 0x7da5a8)  # constructor's actual Application table
        self.rip(0x2a473, 0x8fba70)
        data = {r['rva']: bytes.fromhex(r['code_hex']) for r in value['selected_data']}
        self.assertEqual(data[0x7d9f98], b'-resume_latest\0')
        self.rip(0x2adcb, 0x7d9f98)
        self.op(0x2aedd, 'call', '0x760200')
        self.op(0x2aee2, 'test', 'eax, eax')
        self.op(0x2aee4, 'jne', '0x2aeed')
        self.op(0x2aed8, 'je', '0x2aeed')  # null argument also skips the flag
        self.op(0x2aee6, 'mov', 'byte ptr [rsi + 0x911], 1')
        self.op(0x2f01b, 'cmp', 'byte ptr [rbx + 0x911], 0')
        self.op(0x2f031, 'je', '0x2f07e')
        self.op(0x2f06c, 'mov', 'dword ptr [rbx + rcx*4 + 0x174], 5')
        self.op(0x2f077, 'mov', 'byte ptr [rbx + 0x911], 0')
        self.assertFalse(self.reachable(0x2ee70, 0x2f01b, 0x2f06c, {0x2f031: True}))
        self.assertTrue(self.reachable(0x2ee70, 0x2f01b, 0x2f06c, {0x2f031: False}))
        # Callback2 consumes startup; callback5 queries; callback6 requests load.
        for site, store, callback, offset in ((0x2a8af, 0x2a8b6, 0x2ee70, 2),
                                             (0x2a8d9, 0x2a8e0, 0x2f850, 5),
                                             (0x2a8e7, 0x2a8ee, 0x2f970, 6)):
            self.rip(site, callback)
            self.rip(store, 0x8fbba8 + offset * 8)

    @private_evidence
    def test_query_completion_and_failure_cannot_request_load(self):
        self.evidence()
        self.op(0x2f87d, 'call', '0x357b40')
        self.op(0x357b4a, 'mov', 'rbx, qword ptr [rcx + 0x5dc288]')
        self.op(0x357b88, 'mov', 'dword ptr [rbx + rcx*4 + 0x84], 9')
        self.op(0x2f8a4, 'cmp', 'dword ptr [rcx + rax*4 + 8], 0xd')
        self.op(0x2f8a9, 'jne', '0x2f93b')
        self.op(0x2f8af, 'cmp', 'dword ptr [rcx + 0x1f4500], 1')
        self.op(0x2f8b6, 'jne', '0x2f8ff')
        self.op(0x2f8b8, 'cmp', 'dword ptr [rcx + 0x1f451c], -1')
        self.op(0x2f8bf, 'je', '0x2f8ff')
        self.op(0x2f8f2, 'mov', 'dword ptr [rbx + rcx*4 + 0x174], 6')
        self.op(0x2f930, 'mov', 'dword ptr [rbx + rcx*4 + 0x174], 3')
        good = {0x2f8a9: False, 0x2f8b6: False, 0x2f8bf: False}
        self.assertTrue(self.reachable(0x2f850, 0x2f887, 0x2f8f2, good))
        for guard in good:
            self.assertFalse(self.reachable(0x2f850, 0x2f887, 0x2f8f2, good | {guard: True}))

    @private_evidence
    def test_own_native_query_registration_and_worker_result(self):
        value = self.evidence()
        self.op(0x357133, 'call', '0x55c340')
        self.op(0x35713d, 'mov', 'qword ptr [rbx + 0x5dc2b8], rax')
        self.op(0x3571cb, 'mov', 'rdx, qword ptr [rbx + 0x5dc2b8]')
        self.op(0x3571d5, 'call', '0x361350')
        self.op(0x361367, 'mov', 'qword ptr [rcx], rdx')
        self.rip(0x361571, 0x363bb0)
        self.op(0x361578, 'mov', 'qword ptr [rdi + 0x58], rax')  # callback9
        self.rip(0x55c36e, 0x80ab90)
        self.op(0x55c375, 'mov', 'qword ptr [r14], rax')
        words = {r['rva']: r for r in value['pointer_words']}
        for address, target in ((0x80abe0, 0x55d140), (0x80abe8, 0x55d1e0),
                                (0x80abf0, 0x55d200), (0x80ab08, 0x5661b0)):
            self.assertEqual(struct.unpack('<Q', bytes.fromhex(words[address]['code_hex']))[0] - 0x140000000, target)
        self.op(0x55d173, 'mov', 'qword ptr [rcx + 0x37b8], rdx')
        self.op(0x55d187, 'mov', 'qword ptr [rcx + 0x37c0], r8')
        self.op(0x55d1c4, 'mov', 'edx, 0xd')
        self.rip(0x55c60c, 0x55e490)
        self.op(0x55c613, 'mov', 'qword ptr [r14 + 0x720], rax')  # callback13
        self.rip(0x55e510, 0x80aaf8)
        self.op(0x5661cb, 'call', '0x5606e0')
        self.op(0x5661d4, 'mov', 'dword ptr [rdx + 0x30f0], eax')
        self.op(0x5661e0, 'xchg', 'byte ptr [rcx + 0x37c8], al')
        # Completion leaves are entry-anchored through RET, not guessed families.
        leaf_pins = {0x55d1e0: (30, 'b6dc444626a5befe930672cf3fd50b4d96964b57643033e9f6573252010944dc'),
                     0x55d200: (7, 'eb46a78ac705cc78f0b27f0e4f7783178dfb2551258b491edf7fd2609c830e83')}
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        for leaf in value['selected_leaves']:
            raw = bytes.fromhex(leaf['code_hex']); entry = int(leaf['entry'], 16)
            self.assertEqual((len(raw), hashlib.sha256(raw).hexdigest()), leaf_pins[entry])
            decoded = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(raw, entry))
            self.assertEqual(decoded[-1].mnemonic, 'ret')
            self.assertEqual(sum(i.size for i in decoded), len(raw))
            self.ins.update({i.address: i for i in decoded})
        self.op(0x55d1f2, 'cmp', 'dword ptr [rdx + rcx*4 + 0x80], 0xe')
        self.op(0x55d200, 'mov', 'eax, dword ptr [rcx + 0x30f0]')

    @private_evidence
    def test_save_query_numeric_ranges_and_system_data_exclusion(self):
        value = self.evidence()
        data = {r['rva']: bytes.fromhex(r['code_hex']) for r in value['selected_data']}
        self.assertEqual(data[0x7fa01c], b'save\0')
        self.rip(0x363c07, 0x7fa01c)
        self.op(0x363c58, 'mov', 'dword ptr [rbx + 0x1f4448], 1')  # metadata time
        self.op(0x363c62, 'mov', 'word ptr [rbx + 0x1f444c], 0')  # descending; no regroup
        self.op(0x363c4e, 'mov', 'dword ptr [rbx + 0x1f4454], 0xb4')
        for address, operands in ((0x363c79, 'dword ptr [rsp + 0x20], edx'),
                                  (0x363c7d, 'dword ptr [rsp + 0x24], 0xa9'),
                                  (0x363cae, 'dword ptr [rsp + 0x20], 0xab'),
                                  (0x363cb6, 'dword ptr [rsp + 0x24], 0xb3'),
                                  (0x363cf4, 'dword ptr [rsp + 0x20], 0xaa'),
                                  (0x363cfc, 'dword ptr [rsp + 0x24], 0xaa')):
            self.op(address, 'mov', operands)
        self.op(0x363c6b, 'xor', 'edx, edx')
        # Digit test precedes numeric conversion; sdmem000[4] is 'm', not a slot.
        self.op(0x5610c5, 'mov', 'ecx, dword ptr [rax + 0xd4]')
        self.op(0x5610f0, 'add', 'rbx, rcx')
        self.op(0x5610f3, 'movsx', 'ecx, byte ptr [rbx]')
        self.op(0x5610f6, 'call', '0x7440e0')
        self.op(0x5610fd, 'je', '0x561d22')
        self.op(0x561106, 'call', '0x7432b4')
        self.op(0x56110e, 'cmp', 'eax, -1')
        self.op(0x561111, 'je', '0x561d22')
        # Inclusive unsigned ranges include 0/169/170/171/179, exclude180/-1.
        self.op(0x561140, 'cmp', 'r9d, dword ptr [rdx]')
        self.op(0x561143, 'jb', '0x561151')
        self.op(0x561149, 'cmp', 'r9d, dword ptr [rdx + 4]')
        self.op(0x56114d, 'cmovbe', 'r8d, r13d')
        self.op(0x56115d, 'je', '0x561d22')

    @private_evidence
    def test_timestamp_descending_then_first_name_becomes_selected_slot(self):
        value = self.evidence()
        data = {r['rva']: bytes.fromhex(r['code_hex']) for r in value['selected_data']}
        for site, address, text in ((0x5612c7, 0x80a7f0, b'detail.json\0'),
                                    (0x561349, 0x80a884, b'Time\0'),
                                    (0x5613ba, 0x80a8b8, b'year\0'),
                                    (0x561446, 0x80a8c0, b'month\0'),
                                    (0x5614c6, 0x80a8ac, b'day\0'),
                                    (0x561544, 0x80a8b0, b'hour\0'),
                                    (0x5615c2, 0x7ffd04, b'minute\0'),
                                    (0x561640, 0x7ffd0c, b'second\0'),
                                    (0x561956, 0x80aa10, b'%d%02d%02d%02d%02d%02d\0')):
            self.rip(site, address); self.assertEqual(data[address], text)
        self.op(0x56196d, 'call', '0x7432e0')
        self.op(0x561972, 'mov', 'qword ptr [rsp + 0x950], rax')
        self.op(0x5619dc, 'cmp', 'eax, 1')
        self.op(0x5619f2, 'mov', 'rax, qword ptr [rsp + 0x950]')
        self.op(0x5619fa, 'cmp', 'qword ptr [rdx + rcx + 0x510], rax')
        self.op(0x561a02, 'setl', 'bl')  # old timestamp < new timestamp
        self.op(0x561bb5, 'cmp', 'bl, byte ptr [rax + 4]')  # descending flag0
        self.op(0x561bb8, 'jne', '0x561cb5')
        self.op(0x561cb5, 'mov', 'ebx, edi')
        self.op(0x561ccd, 'call', '0x564880')  # insert name before older entry
        self.op(0x561ce8, 'call', '0x564700')  # same metadata position
        self.op(0x363d88, 'cmp', 'qword ptr [rbx + 0x1f44d0], 0')
        self.op(0x363d92, 'mov', 'dword ptr [rbx + 0x1f451c], 0xffffffff')
        self.op(0x363da1, 'mov', 'rcx, qword ptr [rbx + 0x1f44c8]')  # first name
        self.op(0x363db0, 'lea', 'rdi, [rcx + 4]')
        self.op(0x363e29, 'call', '0x7432b4')
        self.op(0x363e2e, 'mov', 'dword ptr [rbx + 0x1f451c], eax')
        # Equality does not establish a deterministic tie order. The accepted
        # experiment must isolate one eligible save, not trust filesystem times.

    @private_evidence
    def test_selected_slot_reaches_load_and_failed_load_skips_saved_field(self):
        value = self.evidence()
        self.op(0x2f9a8, 'mov', 'edx, dword ptr [rdx + 0x1f451c]')
        self.op(0x2f9ae, 'call', '0x35d4c0')
        self.op(0x35d4d5, 'mov', 'dword ptr [rax + 0x1f4518], edx')
        self.op(0x35d515, 'mov', 'dword ptr [rdi + rcx*4 + 0x7c], 7')
        self.rip(0x361566, 0x3639d0)
        self.op(0x36156d, 'mov', 'qword ptr [rdi + 0x48], rax')  # callback7
        data = {r['rva']: bytes.fromhex(r['code_hex']) for r in value['selected_data']}
        self.assertEqual(data[0x7fa010], b'user.dat\0')
        self.rip(0x363a17, 0x7fa01c)
        self.rip(0x363a5b, 0x7fa010)
        self.op(0x363acc, 'mov', 'edx, dword ptr [rbx + 0x1f4518]')
        self.op(0x363ad2, 'call', 'qword ptr [rax + 0x38]')
        self.op(0x363af5, 'cmp', 'eax, 1')
        self.op(0x363af8, 'je', '0x363b76')
        self.op(0x363b83, 'call', '0x364670')
        self.op(0x2f9d5, 'cmp', 'dword ptr [rcx + rax*4 + 8], 0xd')
        self.op(0x2f9da, 'jne', '0x2fa8a')
        self.op(0x2f9e0, 'cmp', 'dword ptr [rcx + 0x1f4500], 1')
        self.op(0x2f9ee, 'jne', '0x2f9f7')
        self.op(0x2f9f0, 'call', '0x244140')
        self.op(0x244164, 'add', 'rdx, 0x41414')
        self.op(0x244191, 'call', '0x23ca00')
        self.op(0x2fa7f, 'mov', 'dword ptr [rbx + rcx*4 + 0x174], 4')
        self.assertTrue(self.reachable(0x2f970, 0x2f9b8, 0x2f9f0, {0x2f9da: False, 0x2f9ee: False}))
        self.assertFalse(self.reachable(0x2f970, 0x2f9b8, 0x2f9f0, {0x2f9da: False, 0x2f9ee: True}))
        self.assertFalse(self.reachable(0x2f970, 0x2f9b8, 0x2f9f0, {0x2f9da: True}))
        # App4 can also follow fallback. A phase ID alone never proves fixture load.


if __name__ == '__main__':
    unittest.main()
