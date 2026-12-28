"""Replay the selected Proud Nordics MeshBatch job-group submission and wait."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import unittest

from checked_emulation import bounded_run
from pn_framework_shutdown_originals_tests import set_stack
from pn_meshbatch_release_originals_tests import MESH, RETURN, STACK, emulator, store, value
from publication_fixtures import private_evidence
from scene_actor_spatial_originals_tests import machine
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).parent / 'fixtures/engine_global_jobs_pn.json'
LIFECYCLE = FIXTURE.with_name('pn_global_holder_lifecycle_originals.json')
CLOSURE = FIXTURE.with_name('pn_meshbatch_closure_originals.json')
GROUP_MANAGER_ROOT = 0xe26968
MANAGER = 0x200700000
REPLACEMENT = 0x200800000
DESCRIPTOR = 0x200900000
SUBMIT = 0x7a4ff0
MESH_BATCH = 0x766fc0
WORKER = 0x7a4c30
RECYCLE_GROUP = 0x38360
SWAP_HOLDER = 0x3f840
STOP_MANAGER = 0x7a49d0


def original_groups(path=FIXTURE):
    frozen = json.loads(path.read_bytes())
    if frozen['executable_sha256'] != PROFILES['ysx_pn.exe']['sha256']:
        raise ValueError('Unexpected Proud Nordics group fixture identity')
    if any(not r['function']['walk']['complete_static_walk'] for r in frozen['fixtures']):
        raise ValueError('Incomplete Proud Nordics group function')
    return frozen, {r['entry']: r['function'] for r in frozen['fixtures']}


class ProudNordicsMeshBatchGroupOriginals(unittest.TestCase):
    @private_evidence
    def test_zero_count_discards_the_descriptor_and_group_sequence_skips_wrapped_zero(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R9, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX,
                                      UC_X86_REG_RIP, UC_X86_REG_RSP)

        frozen, functions = original_groups()
        base = frozen['preferred_image_base']
        for count, sequence, holder_present in ((0, 11, False), (0, 11, True), (1, 0, True),
                                                (3, 10, True), (2, 0xffffffff, True)):
            with self.subTest(count=count, sequence=sequence, holder_present=holder_present):
                uc = emulator(frozen, functions, (SUBMIT,), [(base + 0xc87680, b'\0' * 8)])
                for address in (MANAGER, DESCRIPTOR, STACK):
                    uc.mem_map(address, 0x1000)
                store(uc, MANAGER + 0x148, sequence, 4)
                store(uc, MANAGER + 0x58, 0x77777777)
                store(uc, MANAGER + 0x60, 7)
                if holder_present:
                    store(uc, DESCRIPTOR, DESCRIPTOR + 0x80)
                    store(uc, DESCRIPTOR + 0x38, DESCRIPTOR)
                seen = []

                def inert_call(machine, address, size, _):
                    rcx = machine.reg_read(UC_X86_REG_RCX)
                    if address == base + 0x7a5041:
                        seen.append('destroy-holder')
                        self.assertEqual(rcx, DESCRIPTOR)
                        self.assertEqual(machine.reg_read(UC_X86_REG_RDX) & 0xff, 0)
                    else:
                        seen.append('mutex-lock')
                        self.assertEqual(rcx, MANAGER + 0x98)
                        machine.reg_write(UC_X86_REG_RAX, 0)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (0x7a5041, 0x7a5060):
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                uc.reg_write(UC_X86_REG_RCX, MANAGER)
                uc.reg_write(UC_X86_REG_RDX, DESCRIPTOR)
                uc.reg_write(UC_X86_REG_R9, count)
                uc.reg_write(UC_X86_REG_RSP, STACK + 0x808)
                stop = base + (0x7a50a0 if count else 0x7a5340)
                bounded_run(uc, base + SUBMIT, stop, timeout=100000, count=100)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), stop)
                self.assertEqual((value(uc, MANAGER + 0x58), value(uc, MANAGER + 0x60)), (0x77777777, 7))
                if count:
                    token = ((sequence + 1) & 0xffffffff) or 1
                    self.assertEqual(seen, ['mutex-lock'])
                    self.assertEqual(value(uc, MANAGER + 0x148, 4), token)
                    self.assertEqual(value(uc, uc.reg_read(UC_X86_REG_RSP) + 0x28, 4), token)
                else:
                    self.assertEqual(seen, ['destroy-holder'] if holder_present else [])
                    self.assertEqual(value(uc, MANAGER + 0x148, 4), sequence)
                    self.assertEqual(value(uc, DESCRIPTOR + 0x38), 0)
                    self.assertEqual(uc.reg_read(UC_X86_REG_RAX), 0)

    @private_evidence
    def test_slot_seven_rescans_the_exact_group_after_wait_and_reloads_the_global(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R9, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX,
                                      UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_XMM0)

        frozen, functions = original_groups()
        base = frozen['preferred_image_base']
        cases = (
            (0, (10,), (), False, 0, ('submit',), 0x767899),
            (10, (), (), False, 0, ('submit', 'lock', 'unlock'), 0x767899),
            (10, (30,), (), False, 0, ('submit', 'lock', 'unlock'), 0x767899),
            (10, (30, 10), (0xffffffff, 0), False, 0,
             ('submit', 'lock', 'unlock', 'wait', 'lock', 'unlock', 'wait', 'lock', 'unlock'), 0x767899),
            (10, (10,), (), False, 5, ('submit', 'lock'), 0x767931),
            (10, (10,), (), True, 0, ('submit', 'lock', 'unlock'), 0x767899),
        )
        for token, ids, wait_results, replace, lock_result, expected, stop_rva in cases:
            with self.subTest(token=token, ids=ids, wait_results=wait_results, replace=replace, lock_result=lock_result):
                root_slot = base + GROUP_MANAGER_ROOT
                uc = emulator(frozen, functions, (MESH_BATCH,), [(root_slot, struct.pack('<Q', MANAGER))])
                for address in (MANAGER, REPLACEMENT, MESH, STACK):
                    uc.mem_map(address, 0x1000)
                store(uc, MANAGER + 0x58, MESH)
                store(uc, MANAGER + 0x60, len(ids))
                store(uc, MANAGER + 0x88, 0x5555)
                store(uc, REPLACEMENT + 0x58, MESH + 0x500)
                store(uc, REPLACEMENT + 0x60, 0)
                for index, group in enumerate(ids):
                    row = MESH + 0x100 + index * 0x20
                    store(uc, MESH + index * 8, row)
                    store(uc, row + 4, group, 4)
                seen = []
                waits = iter(wait_results)

                def inert_call(machine, address, size, _):
                    at = address - base
                    rcx = machine.reg_read(UC_X86_REG_RCX)
                    if at == 0x767344:
                        seen.append('submit')
                        self.assertEqual(rcx, MANAGER)
                        self.assertEqual(machine.reg_read(UC_X86_REG_RDX), STACK + 0x868)
                        self.assertEqual(machine.reg_read(UC_X86_REG_R9), 2)
                        if replace:
                            store(machine, root_slot, REPLACEMENT)
                        machine.reg_write(UC_X86_REG_RAX, token)
                    elif at == 0x7673de:
                        seen.append('wait')
                        self.assertEqual(rcx, 0x5555)
                        self.assertEqual(machine.reg_read(UC_X86_REG_RDX), 0xffffffff)
                        result = next(waits)
                        if result == 0:
                            store(machine, MANAGER + 0x60, 1)
                        machine.reg_write(UC_X86_REG_RAX, result)
                    else:
                        self.assertEqual(rcx, (REPLACEMENT if replace else MANAGER) + 0x98)
                        seen.append('lock' if at == 0x767367 else 'unlock')
                        if at == 0x767367:
                            machine.reg_write(UC_X86_REG_RAX, lock_result)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (0x767344, 0x767367, 0x7673bc, 0x7673cd, 0x7673de):
                    uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                uc.reg_write(UC_X86_REG_XMM0, int.from_bytes(struct.pack('<f', 2.0), 'little'))
                uc.reg_write(UC_X86_REG_RSP, STACK + 0x800)
                bounded_run(uc, base + 0x767333, base + stop_rva, timeout=100000, count=200)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), base + stop_rva)
                self.assertEqual(tuple(seen), expected)
                if replace:
                    self.assertEqual(value(uc, MANAGER + 0x60), 1)
                    self.assertEqual(value(uc, MESH + 0x104, 4), token)

    @private_evidence
    def test_worker_completes_after_callback_without_retiring_the_item_holder(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_RAX, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDI,
                                      UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP, UC_X86_REG_R14,
                                      UC_X86_REG_R15)

        frozen, functions = original_groups()
        helpers, additional = original_groups(LIFECYCLE)
        self.assertEqual(frozen['preferred_image_base'], helpers['preferred_image_base'])
        functions.update(additional)
        base = frozen['preferred_image_base']
        item, holder, group, other = DESCRIPTOR, DESCRIPTOR + 0x100, DESCRIPTOR + 0x200, DESCRIPTOR + 0x220
        free_slots, pending, group_pool = MANAGER + 0x200, MANAGER + 0x300, MANAGER + 0x370
        prev_link, next_link = MANAGER + 0x120, MANAGER + 0x130
        cases = (
            ('nonlast', 2, (group,), holder, 0, ('callback', 'lock', 'unlock'), 0x7a4f09),
            ('last-first', 1, (group, other), holder, 0, ('callback', 'lock', 'move', 'recycle-group', 'signal', 'unlock'), 0x7a4f09),
            ('last-final', 1, (other, group), holder, 0, ('callback', 'lock', 'recycle-group', 'signal', 'unlock'), 0x7a4f09),
            ('missing-group', 1, (other,), holder, 0, ('callback', 'lock', 'recycle-group', 'signal', 'unlock'), 0x7a4f09),
            ('missing-holder', 1, (group,), 0, 0, (), 0x7a4f65),
            ('lock-refusal', 1, (group,), holder, 5, ('callback', 'lock'), 0x7a4fb8),
        )
        for name, count, groups, current_holder, lock_result, expected, stop in cases:
            with self.subTest(name=name):
                uc = emulator(frozen, functions, (WORKER,RECYCLE_GROUP))
                for address in (MANAGER, DESCRIPTOR, STACK):
                    uc.mem_map(address, 0x1000)
                for offset, word in ((0x40, free_slots), (0x48, 1), (0x50, 3), (0x58, pending),
                                     (0x60, len(groups)), (0x70, group_pool), (0x78, 1), (0x80, 2),
                                     (0x88, 0x7654), (0x120, item + 0x58),
                                     (0x128, item + 0x58), (0x130, item + 0x58)):
                    store(uc, MANAGER + offset, word)
                store(uc, free_slots, 0x112233)
                store(uc, group_pool, 0x332211)
                for index, address in enumerate(groups):
                    store(uc, pending + index * 8, address)
                for offset, word in ((0x38, current_holder), (0x40, 0x8765), (0x50, group),
                                     (0x58, prev_link), (0x60, next_link)):
                    store(uc, item + offset, word)
                store(uc, item + 0x48, 27, 4)
                store(uc, holder, DESCRIPTOR + 0x300)
                store(uc, group, count, 4)
                store(uc, group + 4, 17, 4)
                store(uc, other, 9, 4)
                store(uc, other + 4, 30, 4)
                seen = []

                def effect(machine, address, size, _):
                    at = address - base
                    rcx, rdx, r8 = (machine.reg_read(reg) for reg in (UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_R8))
                    if at == 0x7a4d83:
                        seen.append('callback')
                        self.assertEqual((rcx, value(machine, rdx), value(machine, r8, 4)), (holder, 0x8765, 27))
                        self.assertEqual((value(machine, group, 4), value(machine, MANAGER + 0x48)), (count, 1))
                    elif at == 0x7a4d89:
                        seen.append('lock')
                        self.assertEqual(rcx, MANAGER + 0x98)
                        machine.reg_write(UC_X86_REG_RAX, lock_result)
                    elif at == 0x7a4eb6:
                        seen.append('move')
                        self.assertEqual((rcx, rdx, r8), (pending, pending + 8, 8))
                        machine.mem_write(rcx, bytes(machine.mem_read(rdx, r8)))
                    elif at == 0x7a4eef:
                        seen.append('recycle-group')
                        self.assertEqual((rcx, rdx, value(machine, rdx)), (MANAGER + 0x70, item + 0x50, group))
                        self.assertEqual((value(machine, group, 4), value(machine, free_slots + 8)), (0, item))
                        return
                    elif at == 0x7a4efb:
                        seen.append('signal')
                        self.assertEqual(rcx, 0x7654)
                    else:
                        seen.append('unlock')
                        self.assertEqual(rcx, MANAGER + 0x98)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (0x7a4d83, 0x7a4d89, 0x7a4eb6, 0x7a4eef, 0x7a4efb, 0x7a4f04):
                    uc.hook_add(UC_HOOK_CODE, effect, begin=base + site, end=base + site)
                for reg, word in ((UC_X86_REG_RBX, MANAGER), (UC_X86_REG_R14, MANAGER + 0x98),
                                  (UC_X86_REG_R15, next_link), (UC_X86_REG_RSI, item),
                                  (UC_X86_REG_RDI, 0), (UC_X86_REG_RSP, STACK + 0x800)):
                    uc.reg_write(reg, word)
                bounded_run(uc, base + 0x7a4d59, base + stop, timeout=100000, count=200)
                self.assertEqual((uc.reg_read(UC_X86_REG_RIP), tuple(seen)), (base + stop, expected))
                completed = stop == 0x7a4f09
                remaining = tuple(row for row in groups if row != group) if completed and count == 1 else groups
                self.assertEqual(value(uc, MANAGER + 0x60), len(remaining))
                self.assertEqual(tuple(value(uc, pending + i * 8) for i in range(len(remaining))), remaining)
                self.assertEqual(value(uc, group, 4), count - completed)
                self.assertEqual(value(uc, other, 4), 9)
                self.assertEqual(value(uc, MANAGER + 0x48), 1 + completed)
                self.assertEqual(value(uc, free_slots), 0x112233)
                self.assertEqual(value(uc, free_slots + 8), item if completed else 0)
                self.assertEqual(value(uc, item + 0x38), current_holder)
                self.assertEqual(value(uc, group_pool), 0x332211)
                recycled = completed and count == 1
                self.assertEqual(value(uc, group_pool + 8), group if recycled else 0)
                self.assertEqual(value(uc, MANAGER + 0x78), 1 + recycled)

    @private_evidence
    def test_submission_reuses_the_item_and_releases_its_previous_holder(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_RAX, UC_X86_REG_RBP, UC_X86_REG_RBX, UC_X86_REG_RCX,
                                      UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP, UC_X86_REG_R14)

        frozen, functions = original_groups()
        helpers, additional = original_groups(LIFECYCLE)
        self.assertEqual(frozen['preferred_image_base'], helpers['preferred_image_base'])
        functions.update(additional)
        base = frozen['preferred_image_base']
        item, old_external = DESCRIPTOR, DESCRIPTOR + 0x100
        prototype, replacement, table = DESCRIPTOR + 0x200, DESCRIPTOR + 0x300, DESCRIPTOR + 0x800
        stack = STACK + 0x800
        free_slots = MANAGER + 0x200
        for old, new, expected in (
            (old_external, replacement, ('clone-new', 'dispose-previous')),
            (item, replacement, ('clone-new', 'move-inline', 'dispose-inline', 'dispose-previous')),
            (old_external, 0, ('dispose-previous',)),
            (0, replacement, ('clone-new',)),
        ):
            with self.subTest(old=old,new=new):
                uc = emulator(frozen, functions, (SUBMIT,SWAP_HOLDER), [(base + 0xc87680, b'\0' * 8)])
                for address in (MANAGER, DESCRIPTOR, STACK):
                    uc.mem_map(address, 0x1000)
                store(uc, MANAGER + 0x40, free_slots)
                store(uc, MANAGER + 0x48, 1)
                store(uc, free_slots, item)
                store(uc, item + 0x38, old)
                store(uc, item + 0x40, 0x1111)
                for pointer, capture in ((item, 0xa1), (old_external, 0xa1), (prototype, 0xa2), (replacement, 0xa2)):
                    store(uc, pointer, table)
                    store(uc, pointer + 8, capture)
                seen = []

                def effect(machine, address, size, _):
                    at = address - base
                    rcx = machine.reg_read(UC_X86_REG_RCX)
                    rdx = machine.reg_read(UC_X86_REG_RDX)
                    if at == 0x7a523d:
                        seen.append('clone-new')
                        self.assertEqual((rcx, rdx, value(machine, rcx + 8)), (prototype, stack + 0x80, 0xa2))
                        machine.reg_write(UC_X86_REG_RAX, replacement)
                    elif at == 0x3f8e7:
                        seen.append('move-inline')
                        self.assertEqual((rcx, rdx), (item, stack + 0x80))
                        machine.mem_write(rdx, bytes(machine.mem_read(rcx, 16)))
                        machine.reg_write(UC_X86_REG_RAX, rdx)
                    elif at == 0x3f900:
                        seen.append('dispose-inline')
                        self.assertEqual((rcx, rdx & 0xff), (item, 0))
                    elif at == 0x7a5275:
                        seen.append('dispose-previous')
                        self.assertEqual((rcx, rdx & 0xff), (stack + 0x80, 0) if old == item else (old_external, 1))
                        self.assertEqual((value(machine, rcx + 8), value(machine, item + 0x38)), (0xa1, new))
                    else:
                        self.assertEqual(rcx, 0)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (0x7a523d, 0x3f8e7, 0x3f900, 0x7a5275, 0x3f969):
                    uc.hook_add(UC_HOOK_CODE, effect, begin=base + site, end=base + site)
                for reg, word in ((UC_X86_REG_RSI, MANAGER), (UC_X86_REG_RDX, 1), (UC_X86_REG_RBX, 0x12345678),
                                  (UC_X86_REG_RBP, 0), (UC_X86_REG_R14, 7), (UC_X86_REG_RSP, stack),
                                  (UC_X86_REG_R8, prototype if new else 0)):
                    uc.reg_write(reg, word)
                stop = base + 0x7a5284
                bounded_run(uc, base + 0x7a5211, stop, timeout=100000, count=160)
                self.assertEqual((uc.reg_read(UC_X86_REG_RIP), tuple(seen)), (stop, expected))
                self.assertEqual(value(uc, MANAGER + 0x48), 0)
                self.assertEqual(value(uc, item + 0x38), new)
                self.assertEqual((value(uc, item + 0x40), value(uc, item + 0x48, 4), value(uc, item + 0x50)),
                                 (0, 7, 0x12345678))

    @private_evidence
    def test_manager_stop_joins_before_releasing_queued_and_reusable_holders(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP

        frozen, functions = original_groups(LIFECYCLE)
        base = frozen['preferred_image_base']
        slot, = frozen['pointer_words']
        deleting_entry = int.from_bytes(bytes.fromhex(slot['code_hex']), 'little') - base
        self.assertEqual((slot['rva'], deleting_entry), (0xb72508, 0x7a4690))
        queued, cached, indirect = DESCRIPTOR, DESCRIPTOR + 0x100, DESCRIPTOR + 0x200
        thread, table = DESCRIPTOR + 0x300, DESCRIPTOR + 0x800
        thread_rows, events = MANAGER + 0x200, MANAGER + 0x220
        free_items, pending_groups, free_groups = MANAGER + 0x240, MANAGER + 0x280, MANAGER + 0x2c0
        group_a, group_b = DESCRIPTOR + 0x400, DESCRIPTOR + 0x420
        queued_node = queued + 0x58
        complete = ('signal', 'identify', 'join', 'drop-thread', 'drop-events', 'drop-queued-holder',
                    'free-queued', 'drop-cached-holder', 'free-cached', 'free-pending', 'free-group')
        for initial_stop, observer, join_result, expected, end in (
            (0, 7, 0, complete, 0x7a4c0f),
            (1, 7, 0, (), 0x7a4c0f),
            (0, 17, 0, ('signal','identify'), 0x7a4c1b),
            (0, 7, 2, ('signal','identify','join'), 0x7a4c10),
        ):
            with self.subTest(initial_stop=initial_stop,observer=observer,join_result=join_result):
                uc = emulator(frozen, functions, (STOP_MANAGER,))
                for address in (MANAGER, DESCRIPTOR, STACK):
                    uc.mem_map(address, 0x1000)
                store(uc, MANAGER + 8, initial_stop, 1)
                for offset, word in ((0x10, thread_rows), (0x18, 1), (0x28, events), (0x40, free_items), (0x48, 1),
                                     (0x58, pending_groups), (0x60, 1), (0x70, free_groups), (0x78, 1), (0xf0, queued_node)):
                    store(uc, MANAGER + offset, word)
                for at, word in ((thread_rows, thread), (thread, 0x8642), (events, 0x6543), (free_items, cached),
                                 (pending_groups, group_a), (free_groups, group_b), (queued + 0x38, queued),
                                 (cached + 0x38, indirect), (queued, table), (indirect, table),
                                 (queued_node + 8, MANAGER + 0x100), (queued_node + 0x10, queued)):
                    store(uc, at, word)
                store(uc, thread + 8, 17, 4)
                seen = []
                fixed = {
                    0x7a4a36: ('signal', 0x6543, None),
                    0x7a4aa7: ('drop-thread', thread, None),
                    0x7a4ac0: ('drop-events', MANAGER + 0x28, None),
                    0x7a4b1d: ('drop-queued-holder', queued, 0),
                    0x7a4b2c: ('free-queued', queued, 0x70),
                    0x7a4b6a: ('drop-cached-holder', indirect, 1),
                    0x7a4b79: ('free-cached', cached, 0x70),
                    0x7a4bad: ('free-pending', group_a, 8),
                    0x7a4bdd: ('free-group', group_b, 8),
                }

                def effect(machine, address, size, _):
                    at = address - base
                    rcx, rdx = (machine.reg_read(reg) for reg in (UC_X86_REG_RCX, UC_X86_REG_RDX))
                    if at == 0x7a4a6c:
                        seen.append('identify')
                        machine.reg_write(UC_X86_REG_RAX, observer)
                    elif at == 0x7a4a8a:
                        seen.append('join')
                        self.assertEqual((value(machine, rcx), value(machine, rcx + 8, 4), rdx), (0x8642, 17, 0))
                        machine.reg_write(UC_X86_REG_RAX, join_result)
                    else:
                        label, receiver, argument = fixed[at]
                        seen.append(label)
                        self.assertEqual(rcx, receiver)
                        if argument is not None:
                            self.assertEqual(rdx & 0xff, argument)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (*fixed,0x7a4a6c,0x7a4a8a):
                    uc.hook_add(UC_HOOK_CODE, effect, begin=base + site, end=base + site)
                uc.reg_write(UC_X86_REG_RCX, MANAGER)
                uc.reg_write(UC_X86_REG_RSP, STACK + 0x808)
                bounded_run(uc, base + STOP_MANAGER, base + end, timeout=100000, count=250)
                self.assertEqual((uc.reg_read(UC_X86_REG_RIP), tuple(seen)), (base + end, expected))
                retired = expected == complete
                self.assertEqual(value(uc, MANAGER + 8, 1), 1)
                for offset in (0x18,0x48,0x60,0x78):
                    self.assertEqual(value(uc, MANAGER + offset), 0 if retired else 1)
                self.assertEqual(value(uc, queued + 0x38), 0 if retired else queued)
                self.assertEqual(value(uc, cached + 0x38), 0 if retired else indirect)
                self.assertEqual(value(uc, thread_rows), 0 if retired else thread)

    @private_evidence
    def test_exact_meshbatch_closure_copies_the_address_and_deletes_only_its_storage(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX

        frozen, functions = original_groups(CLOSURE)
        base = frozen['preferred_image_base']
        table, copy, invoke, release, sized_delete = 0xb706d0, 0x76be90, 0x76be80, 0x79a80, 0x9319ec
        self.assertEqual({row['rva']: int.from_bytes(bytes.fromhex(row['code_hex']), 'little')-base
                          for row in frozen['pointer_words']},
                         {table:copy, table+8:copy, table+16:invoke, table+32:release})
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        slot = decode(decoder, functions[MESH_BATCH])
        anchor = slot[0x7672c7]
        self.assertEqual(anchor.address+anchor.size+anchor.operands[1].mem.disp, table)
        self.assertEqual(slot[0x7672ab].op_str, 'qword ptr [rbp - 0x10], rdi')
        self.assertEqual(slot[0x7672eb].op_str, 'xmmword ptr [rsp + 0x70], xmm0')
        thunk, = frozen['tail_thunks']
        self.assertEqual((thunk['entry'],thunk['tail_target_rva']), (invoke,0x767960))
        leaf, = frozen['leaf_sequences']
        self.assertEqual(leaf['entry'], copy)
        self.assertEqual([int(row['rva'],16) for row in leaf['anchors']], [table, table+8])
        retirement = frozen['conditional_holder_release']
        dispose = bytes.fromhex(retirement['code_hex'])
        self.assertEqual((retirement['entry'],retirement['end_rva'],retirement['word_rva'],retirement['sized_delete_rva']),
                         (release,release+15,table+32,sized_delete))
        self.assertEqual(sha256(dispose).hexdigest(), retirement['body_sha256'])

        source, target = DESCRIPTOR + 0x100, DESCRIPTOR + 0x200
        # The captured address has no mapped receiver. The closure must treat it as a copied word.
        payload = struct.pack('<Q', MESH) + bytes(range(32))
        copy_machine = machine(bytes.fromhex(leaf['code_hex']),base+copy)
        copy_machine.mem_map(DESCRIPTOR,0x1000)
        set_stack(copy_machine)
        copy_machine.mem_write(source,struct.pack('<Q',base+table)+payload)
        copy_machine.mem_write(target-1,b'\x85'+b'\xee'*0x30+b'\x58')
        copy_machine.reg_write(UC_X86_REG_RCX,source)
        copy_machine.reg_write(UC_X86_REG_RDX,target)
        bounded_run(copy_machine,base+copy,RETURN,count=32)
        self.assertEqual(copy_machine.reg_read(UC_X86_REG_RAX),target)
        self.assertEqual(bytes(copy_machine.mem_read(target-1,0x32)),
                         b'\x85'+struct.pack('<Q',base+table)+payload+b'\x58')
        self.assertEqual(bytes(copy_machine.mem_read(source+8,len(payload))),payload)

        for flag in (0,1,2,0x100):
            with self.subTest(flag=flag):
                # The controlled return models the sized allocator, whose receiver is checked at entry.
                uc = machine(dispose,base+release,[(base+sized_delete,b'\xc3')])
                set_stack(uc)
                seen = []

                def delete(machine, _address, _size, _data):
                    seen.append((machine.reg_read(UC_X86_REG_RCX),machine.reg_read(UC_X86_REG_RDX)))

                uc.hook_add(UC_HOOK_CODE,delete,begin=base+sized_delete,end=base+sized_delete)
                uc.reg_write(UC_X86_REG_RCX,source)
                uc.reg_write(UC_X86_REG_RDX,flag)
                bounded_run(uc,base+release,RETURN,count=16)
                self.assertEqual(seen,[(source,0x30)] if flag & 0xff else [])


if __name__ == '__main__':
    unittest.main()
