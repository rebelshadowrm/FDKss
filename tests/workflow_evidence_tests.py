from publication_fixtures import private_evidence
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from check_checkpoint import check
from freeze_engine_evidence import freeze_functions, freeze_pe, freeze_tail_thunks, freeze_leaf_sequences
from inspect_job_manager import (PROFILES, executable_worker, main as job_manager_main, plan, record_series, report_series,
                                 sample_manager, sample_with_original_worker, select_profile, series_limits,
                                 summarize_series, worker_original)


class CheckpointTests(unittest.TestCase):
    def test_recorded_counts_hashes_and_failed_acceptance_remain_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'index.json').write_text(json.dumps({'next_step': 'Inspect receiver retention.'}))
            (root/'plan.md').write_text('Next: Inspect receiver retention.')
            (root/'artifact').write_bytes(b'original')
            log = root/'tests.txt'
            for passed, encoding in [(12, 'utf-8'), (11, 'utf-16')]:
                log.write_text(f'{round(passed/12*100)}% tests passed, {12-passed} tests failed out of 12\n', encoding=encoding)
                manifest = {'version': 1, 'next_step': 'Inspect receiver retention.',
                            'artifacts': [{'path': 'artifact', 'sha256': hashlib.sha256(b'original').hexdigest()}],
                            'test_runs': [{'kind': 'ctest', 'path': 'tests.txt',
                                'sha256': hashlib.sha256(log.read_bytes()).hexdigest(), 'passed': passed, 'total': 12}]}
                (root/'manifest.json').write_text(json.dumps(manifest))
                result = check(root, 'plan.md', 'index.json', 'manifest.json')
                self.assertEqual(result['artifacts_checked'], 1)
                self.assertEqual(result['all_recorded_test_runs_passed'], passed == 12)
                self.assertFalse(result['runtime_acceptance_verified'])
                manifest['test_runs'][0]['passed'] = 10
                (root/'manifest.json').write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError, 'counts differ'):
                    check(root, 'plan.md', 'index.json', 'manifest.json')
            (root/'artifact').write_bytes(b'replaced')
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                check(root, 'plan.md', 'index.json', 'manifest.json')

    def test_missing_next_step_and_ambiguous_log_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'index').write_text(json.dumps({'next_step': 'new task'}))
            (root/'plan').write_text('old task')
            with self.assertRaisesRegex(ValueError, 'missing from plan'):
                check(root, 'plan', 'index')
            (root/'plan').write_text('new task')
            log = b'100% tests passed, 0 tests failed out of 2\n'*2
            (root/'log').write_bytes(log)
            manifest = dict(version=1, next_step='new task', test_runs=[dict(kind='ctest',
                            path='log', sha256=hashlib.sha256(log).hexdigest(), passed=2, total=2)])
            (root/'manifest').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'unambiguous'):
                check(root, 'plan', 'index', 'manifest')
            self.assertEqual((root/'plan').read_text(), 'new task')
            self.assertFalse(check(root, 'plan', 'index')['runtime_acceptance_verified'])


class JobManagerDiagnosticTests(unittest.TestCase):
    def test_plan_and_copied_mask_follow_each_pinned_build(self):
        import struct
        for game, path, extent, mask in (('sky1', 'sora_1st.exe', 0x150, 0x90),
                                         ('sky2', 'sora_2nd.exe', 0x150, 0x90),
                                         ('ysx', 'ysx.exe', 0x150, 0x90),
                                         ('ysxpn', 'ysx_pn.exe', 0x150, 0x90),
                                         ('daybreak1', 'kuro.exe', 0x150, 0x90),
                                         ('daybreak2', 'kuro2.exe', 0x150, 0x90),
                                         ('kyoto', 'kyoto_xanadu.exe', 0x150, 0x90),
                                         ('horizon', 'kai.exe', 0x190, 0xd0)):
            with self.subTest(game=game):
                profile = PROFILES[path]
                expected = plan(game)
                self.assertEqual(expected['executable'], path)
                self.assertEqual(expected['manager_extent'], extent)
                self.assertFalse(expected['fixture_required'])
                self.assertEqual(expected['worker_body'], dict(bytes=profile['worker_bytes'], sha256=profile['worker_sha256']))
                field = f'worker_mask_{mask:02x}'
                self.assertEqual(expected['members'][field], dict(offset=hex(mask), bytes=4))
                base, pointer = 0x140000000, 0x12340000
                raw = bytearray(extent)
                struct.pack_into('<Q', raw, 0, base + profile['table'])
                struct.pack_into('<I', raw, 0x90, 0x12345678)
                struct.pack_into('<I', raw, 0xd0, 0xfedcba98)
                reads = []

                def read(address, size):
                    reads.append((address, size))
                    if address == base + profile['root']:
                        return struct.pack('<Q', pointer)
                    self.assertEqual(address, pointer)
                    return raw[:size]

                result = sample_manager(read, base, profile)
                self.assertEqual(result['raw_members'][field], 0xfedcba98 if game == 'horizon' else 0x12345678)
                self.assertEqual(result['raw_members'].keys(), expected['members'].keys())
                self.assertEqual(reads, [(base + profile['root'], 8), (pointer, extent), (base + profile['root'], 8), (pointer, 8)])
        with self.assertRaisesRegex(ValueError, 'no pinned global-manager diagnostic profile'):
            plan('unknown')

    def test_worker_disk_pin_and_both_process_reads_are_required(self):
        import struct
        code = b'synthetic worker bytes'
        profile = dict(PROFILES['kai.exe'], worker=0x20, worker_bytes=len(code),
                       worker_sha256=hashlib.sha256(code).hexdigest())
        image = b'\x00' * profile['worker'] + code
        profile['sha256'] = hashlib.sha256(image).hexdigest()
        path = Mock()
        path.read_bytes.return_value = image
        section = SimpleNamespace(VirtualAddress=0x20, Misc_VirtualSize=len(code), SizeOfRawData=len(code), Characteristics=0x20000020)
        pe = Mock()
        pe.FILE_HEADER.Machine = 0x8664
        pe.OPTIONAL_HEADER.Magic = 0x20b
        pe.OPTIONAL_HEADER.SizeOfImage = profile['image_size']
        pe.get_section_by_rva.return_value = section
        pe.get_data.return_value = code
        with patch('pefile.PE', return_value=pe) as parser:
            self.assertEqual(executable_worker(path, profile), code)
            parser.assert_called_once_with(data=image, fast_load=True)
            pe.get_data.assert_called_once_with(profile['worker'], len(code))
            section.SizeOfRawData -= 1
            with self.assertRaisesRegex(ValueError, 'span leaves'):
                executable_worker(path, profile)
            section.SizeOfRawData += 1
            pe.get_data.return_value = code[:-1] + b'!'
            with self.assertRaisesRegex(ValueError, 'bytes differ'):
                executable_worker(path, profile)
            pe.OPTIONAL_HEADER.SizeOfImage += 1
            with self.assertRaisesRegex(ValueError, 'PE image layout changed'):
                executable_worker(path, profile)
            path.read_bytes.return_value = image[:-1]
            with self.assertRaisesRegex(ValueError, 'executable changed'):
                executable_worker(path, profile)

        base, manager = 0x140000000, 0x12345000
        raw = bytearray(profile['extent'])
        struct.pack_into('<Q', raw, 0, base + profile['table'])
        worker_at, root = base + profile['worker'], base + profile['root']
        for mode in ('original', 'changed-before', 'changed-after'):
            with self.subTest(mode=mode):
                body_reads, reads = 0, []

                def read(address, size):
                    nonlocal body_reads
                    reads.append((address, size))
                    if address == worker_at:
                        body_reads += 1
                        if mode == 'changed-before' or mode == 'changed-after' and body_reads == 2:
                            return b'!' + code[1:]
                        return code
                    if address == root:
                        return struct.pack('<Q', manager)
                    self.assertEqual(address, manager)
                    return bytes(raw[:size])

                if mode == 'original':
                    self.assertTrue(sample_with_original_worker(read, base, profile, code)['non_atomic'])
                else:
                    with self.assertRaisesRegex(ValueError, 'Complete original worker body'):
                        sample_with_original_worker(read, base, profile, code)
                expected = [(worker_at, len(code))]
                if mode != 'changed-before':
                    expected.extend([(root, 8), (manager, profile['extent']), (root, 8), (manager, 8), (worker_at, len(code))])
                self.assertEqual(reads, expected)

    def series_fixture(self, executable, *, replace=False, change_worker=False, late=False, recheck=None):
        import struct

        profile = PROFILES[executable]
        base, manager = 0x140000000, 0x12340000
        code = bytes(profile['worker_bytes'])
        identity = dict(pid=23, creation_filetime=42, path='E:\\Games\\' + executable,
                        sha256=profile['sha256'], image_base=base)
        raw = bytearray(profile['extent'])
        struct.pack_into('<Q', raw, 0, base + profile['table'])
        index, now, worker_reads = 0, 0, 0

        def read(address, size):
            nonlocal now, worker_reads
            now += 1000
            if address == base + profile['worker']:
                worker_reads += 1
                self.assertEqual(size, profile['worker_bytes'])
                return b'!' + code[1:] if change_worker and worker_reads == 4 else code
            active = manager + 0x1000 if replace and index else manager
            if address == base + profile['root']:
                return struct.pack('<Q', active)
            self.assertEqual(address, active)
            struct.pack_into('<Q', raw, 0x60, index)
            return bytes(raw[:size])

        def sleep(seconds):
            nonlocal now, index
            index += 1
            now += round(seconds * 1_000_000_000) + (2_000_000_000 if late else 0)

        result = record_series(read, identity, profile, code, series_limits(3, 100), [],
                               (lambda: []) if recheck is None else recheck, clock=lambda: now, sleep=sleep)
        return result, worker_reads

    def test_series_preserves_changing_values_on_one_manager_for_all_eight(self):
        for executable in PROFILES:
            with self.subTest(executable=executable):
                value, worker_reads = self.series_fixture(executable)
                report = summarize_series(value)
                self.assertEqual(worker_reads, 6)
                self.assertEqual(report['status'], 'passed')
                self.assertEqual(report['sample_count'], 3)
                self.assertEqual(report['pending_group_count_range'], [0, 2])
                self.assertEqual(report['elapsed_ns'], 200_018_000)
                self.assertEqual([r['began_ns'] for r in value['samples']], [0, 100_006_000, 200_012_000])

    def test_series_preserves_partial_reads_when_worker_manager_or_attachment_changes(self):
        module = dict(name='fdkss.dll', path='E:\\Stage\\fdkss.dll', base=0x210000000,
                      size=0x1000, sha256='1' * 64)
        for options, status, count, reason in (
            (dict(replace=True), 'refused', 1, 'manager changed'),
            (dict(change_worker=True), 'refused', 1, 'worker body changed'),
            (dict(late=True), 'timed-out', 1, 'exceeded its deadline'),
            (dict(recheck=lambda: [module]), 'refused', 3, 'modules changed'),
        ):
            with self.subTest(options=options):
                result, _ = self.series_fixture('kai.exe', **options)
                self.assertEqual((result['status'], len(result['samples'])), (status, count))
                self.assertIn(reason, result['error']['message'])
                with self.assertRaisesRegex(ValueError, 'complete JobManager'):
                    summarize_series(result)
        for samples, interval in ((1, 100), (33, 50), (5, 1), (32, 1000), (True, 50)):
            with self.subTest(samples=samples, interval=interval), self.assertRaises(ValueError):
                series_limits(samples, interval)

    def test_saved_series_report_checks_identity_members_and_clock(self):
        original, _ = self.series_fixture('kai.exe')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'job-series.json'
            path.write_text(json.dumps(original), encoding='utf-8')
            self.assertEqual(report_series(path)['sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
            for change in (
                lambda r: r['identity'].update(creation_filetime=0),
                lambda r: r['worker_body'].update(bytes=12),
                lambda r: r['limits'].update(maximum_elapsed_ms=99999),
                lambda r: r['samples'].pop(),
                lambda r: r['samples'][1].update(began_ns=1),
                lambda r: r['samples'][-1].update(ended_ns=2_000_000_000),
                lambda r: r['samples'][0]['raw_members'].update(worker_mask_d0=True),
                lambda r: r['samples'][0]['raw_members'].update(worker_mask_90=3),
            ):
                altered = json.loads(path.read_bytes())
                change(altered)
                with self.assertRaises((OSError, ValueError)):
                    summarize_series(altered)

    def test_live_series_cli_reuses_and_releases_the_selected_handle(self):
        import ctypes as C
        from contextlib import redirect_stdout
        import io
        import struct

        profile = PROFILES['kai.exe']
        base, manager = 0x140000000, 0x12340000
        code = bytes(profile['worker_bytes'])
        raw = bytearray(profile['extent'])
        struct.pack_into('<Q', raw, 0, base + profile['table'])
        addresses = {base + profile['worker']: code, base + profile['root']: struct.pack('<Q', manager), manager: bytes(raw)}
        handle = 555
        kernel = Mock()
        kernel.OpenProcess.return_value = handle

        def read(selected, address, buffer, size, copied):
            self.assertEqual(selected, handle)
            data = addresses[address][:size]
            C.memmove(buffer, data, len(data))
            C.cast(copied, C.POINTER(C.c_size_t)).contents.value = len(data)
            return 1

        kernel.ReadProcessMemory.side_effect = read
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            identity_path, output = root / 'identity.json', root / 'series.json'
            identity_path.write_text(json.dumps(dict(pid=23, creation_filetime=42, path=str(root / 'game/kai.exe'),
                                                     sha256=profile['sha256'], image_base=base)), encoding='utf-8')
            argv = ['inspect_job_manager.py', str(identity_path), '--samples', '2', '--interval-ms', '25', '--output', str(output)]
            with (patch.dict(sys.modules, {'windows_process': SimpleNamespace(kernel=kernel)}),
                  patch('inspect_job_manager.executable_worker', return_value=code) as check,
                  patch('inspect_job_manager.process_observation', return_value=([], [])) as observe,
                  patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO())):
                self.assertIsNone(job_manager_main())
                self.assertEqual(check.call_count, 1)
                self.assertEqual(observe.call_count, 2)
            self.assertEqual(report_series(output)['sample_count'], 2)
            kernel.OpenProcess.assert_called_once_with(0x410, False, 23)
            kernel.CloseHandle.assert_called_once_with(handle)
            self.assertEqual(kernel.ReadProcessMemory.call_count, 12)

    @private_evidence
    def test_sky_daybreak_and_kyoto_originals_pin_distinct_manager_anchors(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        anchors = {
            'sky1': (0x481bc4, 0x481bea, 0x481cc9, 0x2b635, 0x48786d, 0x4878d2, 0x4879b4),
            'sky2': (0x5ac2ce, 0x5ac2f4, 0x5ac3d3, 0x2c6fe, 0x5b2a8d, 0x5b2af2, 0x5b2bd4),
            'daybreak1': (0x3f44f7, 0x3f452e, 0x3f460d, 0x321dd, 0x3f794d, 0x3f79b2, 0x3f7a83),
            'daybreak2': (0x57b92c, 0x57b964, 0x57ba32, 0x30722, 0x57d28d, 0x57d2f3, 0x57d3c5),
            'kyoto': (0x4ea38a, 0x4ea3b0, 0x4ea48f, 0x3f0e4, 0x4ef05d, 0x4ef0c2, 0x4ef1a4),
        }
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        directory = Path(__file__).parent / 'fixtures'

        def refer(instruction):
            operand, = [op.mem for op in instruction.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
            return instruction.address + instruction.size + operand.disp

        for game, addresses in anchors.items():
            with self.subTest(game=game):
                allocation, table_load, publication, root_load, worker_load, capture, increment = addresses
                profile = PROFILES[plan(game)['executable']]
                fixture = json.loads((directory / profile['fixture']).read_bytes())
                original = worker_original(fixture, profile)
                functions = {f['entry']: f['function'] for f in fixture['fixtures']}
                self.assertTrue(all(f['walk']['complete_static_walk'] for f in functions.values()))
                instructions = {}
                for body in functions.values():
                    for row in body['instructions']:
                        at = int(row['rva'], 16)
                        instructions[at] = next(cs.disasm(bytes.fromhex(row['code_hex']), at))
                self.assertEqual(instructions[allocation].op_str, 'ecx, 0x150')
                table = instructions[table_load]
                self.assertEqual(refer(table), profile['table'])
                self.assertEqual(instructions[table_load + table.size].op_str, 'qword ptr [rbx], rax')
                self.assertEqual(refer(instructions[publication]), profile['root'])
                self.assertTrue(instructions[publication].op_str.endswith(', rbx'))
                entry_read = instructions[root_load]
                self.assertEqual(refer(entry_read), profile['root'])
                self.assertTrue(entry_read.op_str.startswith('rcx, '))
                call = instructions[root_load + entry_read.size]
                self.assertEqual(call.mnemonic, 'call')
                initializer = functions[call.operands[0].imm]
                self.assertLess(int(initializer['walk']['function_rva'], 16), worker_load)
                self.assertLess(increment, int(initializer['walk']['end_rva'], 16))
                self.assertEqual(refer(instructions[worker_load]), profile['worker'])
                self.assertTrue(instructions[capture].op_str.endswith(', r12'))
                self.assertEqual((instructions[increment].mnemonic, instructions[increment].op_str),
                                 ('inc', 'qword ptr [rbp + 0x18]'))
                operations = [(i.mnemonic, i.op_str) for i in cs.disasm(original, profile['worker'])]
                for expected in (('mov', 'rbx, rcx'), ('cmp', 'byte ptr [rbx + 8], 0'),
                                 ('inc', 'qword ptr [rbx + 0x48]'), ('dec', 'qword ptr [rbx + 0x60]'),
                                 ('lock and', 'dword ptr [rbx + 0x90], eax')):
                    self.assertIn(expected, operations)

    @private_evidence
    def test_horizon_original_manager_constructor_and_consumers_pin_the_scalar_layout(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        directory = Path(__file__).parent / 'fixtures'
        frozen = json.loads((directory / 'horizon_job_manager_scalar_originals.json').read_bytes())
        prior = json.loads((directory / 'engine_global_jobs_horizon.json').read_bytes())
        profile = PROFILES['kai.exe']
        self.assertEqual(worker_original(frozen, profile), worker_original(prior, profile))
        c = Cs(CS_ARCH_X86, CS_MODE_64)
        c.detail = True
        init, = frozen['leaf_sequences']
        self.assertEqual([a['rva'] for a in init['anchors']], ['0x62f39c'])
        self.assertEqual(init['entry'], 0x6798b0)
        init_ops = {i.address: i for i in c.disasm(bytes.fromhex(init['code_hex']), init['entry'])}
        table = init_ops[0x6798b4]
        self.assertEqual(table.address + table.size + table.operands[1].mem.disp, profile['table'])
        widths = {i.operands[0].mem.disp: i.operands[0].size for i in init_ops.values()
                  if i.address < 0x679977 and i.mnemonic == 'mov' and i.operands[0].type == X86_OP_MEM and
                  c.reg_name(i.operands[0].mem.base) == 'rcx'}
        self.assertEqual([widths[n] for n in (0, 8, 0x18, 0x48, 0x60, profile['worker_mask'])], [8, 1, 8, 8, 8, 4])
        self.assertEqual((init_ops[0x679977].mnemonic, init_ops[0x679977].op_str), ('add', 'rcx, 0x128'))

        bodies = {f['entry']: f['function'] for f in frozen['fixtures']}
        for entry, at, mnemonic, operands in (
            (0x62efe0, 0x62f386, 'mov', 'ecx, 0x190'),
            (0x67a850, 0x67a86f, 'cmp', 'byte ptr [rbx + 8], 0'),
            (0x67a120, 0x67a151, 'cmp', 'qword ptr [rcx + 0x18], rdi'),
            (0x67a850, 0x67aa36, 'inc', 'qword ptr [rbx + 0x48]'),
            (0x67a850, 0x67aaab, 'dec', 'qword ptr [rbx + 0x60]'),
            (0x67a850, 0x67ab87, 'lock and', 'dword ptr [rbx + 0xd0], eax'),
        ):
            row = next(r for r in bodies[entry]['instructions'] if int(r['rva'], 16) == at)
            i = next(c.disasm(bytes.fromhex(row['code_hex']), at))
            self.assertEqual((i.mnemonic, i.op_str), (mnemonic, operands))
        row = next(r for r in bodies[0x62efe0]['instructions'] if r['rva'] == '0x62f3a6')
        store = next(c.disasm(bytes.fromhex(row['code_hex']), 0x62f3a6))
        destination = store.operands[0].mem
        self.assertEqual(destination.base, X86_REG_RIP)
        self.assertEqual(store.address + store.size + destination.disp, profile['root'])
        self.assertEqual(profile['image_size'], 0xe71000)

    @private_evidence
    def test_diagnostic_rejects_unknown_or_stale_identity_and_worker_evidence(self):
        profile = PROFILES['ysx_pn.exe']
        identity = dict(path='ysx_pn.exe',sha256=profile['sha256'],pid=10,
                        creation_filetime=42,image_base=0x140000000)
        self.assertEqual(select_profile(identity),profile)
        for change in [dict(path='kai.exe'),dict(sha256='0'*64),dict(pid=True),
                       dict(creation_filetime=0),dict(image_base=None)]:
            with self.assertRaises(ValueError):
                select_profile(identity | change)
        fixture = json.loads((Path(__file__).parent/'fixtures'/profile['fixture']).read_text())
        self.assertTrue(worker_original(fixture,profile))
        with self.assertRaises(ValueError):
            worker_original(fixture | dict(executable_sha256='0'*64),profile)
        fn = next(r['function'] for r in fixture['fixtures'] if r['entry']==profile['worker'])
        shortened = bytes.fromhex(fn['code_hex'])[:-1]
        fn['code_hex'] = shortened.hex()
        fn['walk']['end_rva'] = hex(profile['worker'] + len(shortened))
        fn['walk']['body_sha256'] = hashlib.sha256(shortened).hexdigest()
        with self.assertRaises(ValueError):
            worker_original(fixture, profile)
        fixture = json.loads((Path(__file__).parent/'fixtures'/profile['fixture']).read_text())
        fn = next(r['function'] for r in fixture['fixtures'] if r['entry']==profile['worker'])
        fn['code_hex'] = '90'+fn['code_hex'][2:]
        with self.assertRaises(ValueError):
            worker_original(fixture,profile)

    def test_non_atomic_scalar_sample_refuses_replacement_and_never_follows_jobs(self):
        import struct
        profile = PROFILES['ysx_pn.exe']; base = 0x140000000; manager = 0x12340000
        raw = bytearray(profile['extent'])
        struct.pack_into('<Q',raw,0,base+profile['table'])
        struct.pack_into('<Q',raw,0x18,3)
        struct.pack_into('<Q',raw,0x60,2)
        struct.pack_into('<I',raw,0x90,5)
        reads = []
        def read(at,size):
            reads.append((at,size))
            if at==base+profile['root']:
                return struct.pack('<Q',manager)
            if at==manager:
                return bytes(raw[:size])
            self.fail('diagnostic followed an unapproved pointer')
        result = sample_manager(read,base,profile)
        self.assertEqual(result['raw_members']['pending_group_count_60'],2)
        self.assertTrue(result['non_atomic'])
        for key in ['lifetime_verified','same_address_reuse_excluded','phase_synchronization_verified','runtime_profile_accepted']:
            self.assertFalse(result[key])
        self.assertEqual(reads,[(base+profile['root'],8),(manager,0x150),
                                (base+profile['root'],8),(manager,8)])
        count = 0
        def replaced(at,size):
            nonlocal count
            if at==base+profile['root']:
                count += 1
                return struct.pack('<Q',manager if count==1 else manager+0x1000)
            return bytes(raw[:size])
        with self.assertRaisesRegex(ValueError,'changed'):
            sample_manager(replaced,base,profile)
        for pointer in [0,0xffffffffffffffff]:
            with self.assertRaises(ValueError):
                sample_manager(lambda at,size:struct.pack('<Q',pointer),base,profile)
        struct.pack_into('<Q',raw,0,base+profile['table']+8)
        with self.assertRaisesRegex(ValueError,'table/extent'):
            sample_manager(read,base,profile)


class FrozenEvidenceTests(unittest.TestCase):
    def test_leaf_freezing_accepts_immediate_register_addition_and_preserves_other_refusals(self):
        from freeze_engine_evidence import decode_leaf_sequence
        from trace_engine_ownership import leaf_sites

        code = bytes.fromhex('4883c120c3')
        image, functions = self.leaf_fixture(code)
        fixture, = freeze_leaf_sequences(image, [(0x100, len(image))], [(0x100, 0x106)], functions, [(0x100, 0x200)])
        self.assertEqual(fixture['instructions'], decode_leaf_sequence(code, 0x200))
        with self.assertRaisesRegex(ValueError, 'unsupported instruction state'):
            leaf_sites(fixture)
        for raw in ('4883c408c3', '48830104c3', '4801d1c3'):
            with self.subTest(code=raw), self.assertRaisesRegex(ValueError, 'unsupported control/data instruction'):
                decode_leaf_sequence(bytes.fromhex(raw), 0x200)

    def leaf_fixture(self, code=bytes.fromhex('488d4170c3')):
        import struct
        image=bytearray(0x500);image[0x100:0x106]=b'\xe8'+struct.pack('<i',0x200-0x105)+b'\xc3'
        image[0x200:0x200+len(code)]=code
        struct.pack_into('<Q',image,0x50,0x140000200)
        class Family:
            def contiguous(self,at):return 0x100,0x106
        functions=freeze_functions(bytes(image),[(0x100,len(image))],Family(),[0x100])
        return bytes(image),functions

    def test_anchored_leaf_call_and_preferred_va_word_preserve_originals(self):
        image,functions=self.leaf_fixture();before=bytes(image)
        rows=freeze_leaf_sequences(image,[(0x100,len(image))],[(0x100,0x106)],functions,
            [(0x100,0x200)],[(0x50,0x200)],preferred_base=0x140000000)
        self.assertEqual(image,before);self.assertEqual(len(rows),1)
        row=rows[0];self.assertEqual((row['entry'],row['end_rva'],row['code_hex']),(0x200,0x205,'488d4170c3'))
        self.assertEqual([a['kind'] for a in row['anchors']],['direct-call','pointer-word'])
        self.assertEqual(row['anchors'][1]['code_hex'],image[0x50:0x58].hex())
        self.assertEqual([i['size'] for i in row['instructions']],[4,1])
        self.assertFalse(row['receiver_verified']);self.assertFalse(row['runtime_profile_accepted'])

    def test_leaf_anchors_bounds_registered_code_and_control_flow_refuse(self):
        image,functions=self.leaf_fixture()
        for calls,words,registered,sections in [
            ([(0x101,0x200)],[],[],[(0x100,len(image))]),
            ([(0x100,0x201)],[],[],[(0x100,len(image))]),
            ([],[(0x58,0x200)],[],[(0x100,len(image))]),
            ([],[(len(image)-7,0x200)],[],[(0x100,len(image))]),
            ([(0x100,0x200)]*2,[],[],[(0x100,len(image))]),
            ([(0x100,0x200)],[],[(0x204,0x205)],[(0x100,len(image))]),
            ([(0x100,0x200)],[],[],[(0x100,0x204)]),
        ]:
            with self.assertRaises(ValueError):
                freeze_leaf_sequences(image,sections,registered,functions,calls,words,preferred_base=0x140000000)
        for code in ['eb00c3','7400c3','e800000000c3','ffe0','cc','0f0b','0f05','c20000',
                     '4889c4c3','90'*64+'c3','b8'+'00'*3]:
            data,functions=self.leaf_fixture(bytes.fromhex(code))
            with self.subTest(code=code),self.assertRaises(ValueError):
                freeze_leaf_sequences(data,[(0x100,len(data))],[(0x100,0x106)],functions,[(0x100,0x200)])

    def test_leaf_store_initializer_and_missing_complete_anchor_refuse(self):
        image,functions=self.leaf_fixture(bytes.fromhex('c7010000803f33c048894108c3'))
        row=freeze_leaf_sequences(image,[(0x100,len(image))],[(0x100,0x106)],functions,[(0x100,0x200)])[0]
        self.assertEqual(len(row['instructions']),4)
        functions[0]['function']['walk']['complete_static_walk']=False
        with self.assertRaises(ValueError):
            freeze_leaf_sequences(image,[(0x100,len(image))],[],functions,[(0x100,0x200)])

    def test_forwarding_tail_thunk_preserves_exact_bytes_and_refuses_other_control_flow(self):
        # Exact PN callback thunk: load the item index, adjust closure receiver,
        # then jump into its complete registered implementation.
        code = bytes.fromhex('458b004883c108e9d4baffff')
        image = bytearray(0x76be8c)
        image[0x76be80:0x76be8c] = code
        row = freeze_tail_thunks(bytes(image), [(0x767960, len(image))], [0x76be80])[0]
        self.assertEqual(row['tail_target_rva'], 0x767960)
        self.assertEqual(row['code_hex'], code.hex())
        self.assertEqual([r['size'] for r in row['instructions']], [3,4,5])
        self.assertFalse(row['receiver_verified'])
        self.assertFalse(row['runtime_profile_accepted'])
        for bad in ('c3', 'ffe0', '7400e900000000', 'e800000000e900000000',
                    'cc', 'ebfe', 'e9ffffff7f', '0f05e900000000', '90'*32):
            data = bytes(0x100) + bytes.fromhex(bad) + bytes(64)
            with self.assertRaises(ValueError, msg=bad):
                freeze_tail_thunks(data, [(0x100,len(data))], [0x100])
        with self.assertRaises(ValueError):
            freeze_tail_thunks(bytes(image), [(0x767960,len(image))], [0x76be80]*2)
        with self.assertRaises(ValueError):
            freeze_tail_thunks(bytes(image), [(0x767960,0x76be85)], [0x76be80])

    @private_evidence
    def test_complete_original_roundtrip_and_primary_entry_refusal(self):
        fixture = json.loads((Path(__file__).parent/'fixtures/engine_scheduler_originals.json').read_text())
        fn = next(row['function'] for row in fixture['fixtures'] if row['entry'] == 0x229db0)
        a, b = 0x229db0, int(fn['walk']['end_rva'], 16)
        image = bytearray(b)
        image[a:b] = bytes.fromhex(fn['code_hex'])
        class Family:
            def contiguous(self, at):
                return a, b
        result = freeze_functions(bytes(image), [(a, b)], Family(), [a])
        self.assertEqual(result[0]['function']['code_hex'], fn['code_hex'])
        self.assertEqual(result[0]['function']['walk']['body_sha256'], fn['walk']['body_sha256'])
        self.assertFalse(result[0]['function']['runtime_profile_accepted'])
        with self.assertRaises(ValueError):
            freeze_functions(bytes(image), [(a, b)], Family(), [a+1])
        with self.assertRaises(ValueError):
            freeze_functions(bytes(image), [(a, b)], Family(), [a, a])

    def test_overlapping_decode_and_wrong_file_pin_refused(self):
        # Entry jumps inside the MOV of a linear decode. It must not become an
        # independently corroborated original family even if the branch decodes.
        image = bytes(0x100)+bytes.fromhex('eb01b89090c3c3')
        class Family:
            def contiguous(self, at):
                return 0x100, len(image)
        with self.assertRaises(ValueError):
            freeze_functions(image, [(0x100, len(image))], Family(), [0x100])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'not-game.exe'
            path.write_bytes(b'changed executable')
            with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                freeze_pe(path, '0'*64, [0x100])
            with self.assertRaisesRegex(ValueError, 'invalid PE'):
                freeze_pe(path, hashlib.sha256(path.read_bytes()).hexdigest(), [0x100])


if __name__ == '__main__':
    unittest.main()
