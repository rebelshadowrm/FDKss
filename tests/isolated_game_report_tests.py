"""Assemble and audit synthetic separate-desktop receipts without launching a game."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, call, patch

from game_process_resources_tests import timing_capture
from renderer_present_tests import PresentMemory, sample
import game_process_resources as resources
from audio_session_observation import COUNTERS as AUDIO_COUNTERS, FORMAT as AUDIO_FORMAT, LIMITS as AUDIO_LIMITS
from audio_session_observation import PROBE as AUDIO_PROBE, SCOPE as AUDIO_SCOPE
from isolated_actor_methods import METHODS, SCALARS
from game_test_saves import SaveIsolation
from isolated_core_lifecycle import (TitleRunner, audit_actor_query_readiness, audit_field_actor_queries, copied_save_evidence,
                                     plan as plan_core, prepare_field_actor_query, title_advanced)
import isolated_copy_search
from isolated_copy_search import ACTOR_CLASS, MOD, PROBE_CODE, RESOURCE_SCOPE as NATIVE_SCOPE, stage_inputs
from isolated_game_report import matrix, report, verify_sky1_title, verify_success
from run_isolated_game_test import CLOCK_RECHECK_LIMITS, FORMAT, PRESENT_LIMITS, RESOURCE_MS, plan, sample_display, stop_owned_game
from run_sky2_integration import digest, tree_digest
from run_game_tests import Runner as CoreRunner, select_profile


def write(path, value):
    path.write_text(json.dumps(value), encoding='utf8')
    return digest(path)


def fixture(folder):
    cfg = plan('sky2', 'minimized')
    savename = 'save170/savedata'
    save = folder/'fixture/savedata'/savename
    save.parent.mkdir(parents=True)
    save.write_bytes(b'generated save fixture')
    original = {'setting.json': 'c'*64, 'savedata/save000/savedata': 'a'*64}
    (folder/'storage').mkdir()
    write(folder/'storage/save-isolation.json', dict(state='complete', original_inventory=original))
    copied = {savename: digest(save)}
    position = [1., 2., 3.]
    contract = dict(format='fdkss.known-field', version=1, game='sky2', build_sha256=cfg['executable_sha256'],
                    save_file=savename, save_sha256=copied[savename], map_id='mp2000',
                    fixture_tree_sha256=tree_digest(copied), position=position, empty_battle=True)
    usage = timing_capture('sky2')[0]
    shift = (RESOURCE_MS-1000) * 1_000_000
    usage['limits'] = resources.limits(RESOURCE_MS)
    for bracket in (usage['game_timing']['after_wait'], usage['samples'][1]):
        for key in ('began_ns', 'ended_ns'):
            bracket[key] += shift
    identity = usage['identity_before']
    usage['summary'] = resources.summarize(usage['samples'], usage['limits'], identity['creation_filetime'])
    counters = sample(PresentMemory('sky2'), range(7))
    counters.update(identity_before=identity, identity_after=identity, limits=PRESENT_LIMITS)
    for index, row in enumerate(counters['samples']):
        row.update(began_ns=index*150_000_000, ended_ns=index*150_000_000)
    hashes = {
        'field-contract': write(folder/'field-contract.json', contract),
        'present': write(folder/'present.json', counters),
        'resources': write(folder/'resources.json', usage),
    }
    window = dict(hwnd=456, tid=123, visible=True, minimized=True, window_class=cfg['window_class'])
    field = dict(map_id='mp2000', position=position, player_address='0x10000', scene_address='0x20000',
                 battle_count=0, atomic=False)
    desktop = 'FDKss-'+'a'*32
    mode = dict(width=2560, height=1440, bits=32, flags=0, frequency=144)
    foreground = [dict(began_ns=ms*1_000_000, ended_ns=ms*1_000_000+100, desktop='Default',
                       hwnd=123, pid=100, owned_window=window if ms>=200 else None)
                  for ms in range(50, 1501, 50)]
    cleanup = dict(remaining_target_pids=[], monitor_joined=True, data_sha256_after=tree_digest(original),
                   settings_sha256_after=original['setting.json'], display_after=mode,
                   storage=dict(originals_restored=True, activated=True), exit_ns=1_515_000_000,
                   process=dict(method='wm-close', exit_code=0, active_processes=0, error=None))
    return dict(format=FORMAT, version=1, status='passed', game='sky2', window_state='minimized',
                artifacts=hashes, identity=identity, owned={key: identity[key] for key in ('pid','creation_filetime')},
                launch_ns=100_000_000, observed_ns=[200_000_000, 1_400_000_000], desktop=desktop, monitor_errors=[],
                window=window, window_after=window, foreground=foreground, field_before=field, field_after=field,
                display_before=mode, data_sha256_before=tree_digest(original), settings_sha256_before=original['setting.json'],
                cleanup=cleanup, started_utc='2026-11-21T00:00:00+00:00', completed_utc='2026-11-21T00:00:02+00:00')


def add_native_fixture(folder, parent):
    native = folder/'native'
    stage = native/'stage'
    script = stage/'Mods'/MOD/'Scripts/main.lua'
    script.parent.mkdir(parents=True)
    script.write_text(PROBE_CODE, encoding='utf8')
    binaries = {'fdkss.dll': b'synthetic dll', 'fdkss_inject.exe': b'synthetic injector'}
    for name, content in binaries.items():
        (stage/name).write_bytes(content)
    dll_hash = digest(stage/'fdkss.dll')
    owner = parent['owned']
    restored = dict(owner, verified=True, slots=1, complete_bodies=1, input_imports=1)
    originals = write(native/'originals.json', dict(owner, slots=[{}], bodies=[{}], imports=[{}]))
    write(native/'originals.json.verified.json', restored)
    memory = dict(class_name=ACTOR_CLASS, map_id='mp2000', name_hex='6368617261',
                  matches=dict(count=2, truncated=False, exact_name_matches=2))
    packet = dict(format='fdkss.isolated-copy-search', version=1, scope=NATIVE_SCOPE, status='passed', game='sky2',
                  identity=parent['identity'], stage=dll_hash, injector=digest(stage/'fdkss_inject.exe'),
                  stage_module=dict(name='fdkss.dll', path=r'E:\Stage\fdkss.dll', disk_sha256=dll_hash),
                  probe_sha256=digest(script), originals_sha256=originals, restoration=restored,
                  memory_before=memory, memory_after=memory, api=['2','2','false','4'], updates=[1, 3])
    parent['artifacts']['native-copy-search'] = write(native/'lua-copy.json', packet)
    parent['native_stage_sha256'] = dll_hash
    parent['native_ns'] = [1_410_000_000, 1_740_000_000]
    for ms in range(1550, 1801, 50):
        parent['foreground'].append(dict(parent['foreground'][-1], began_ns=ms*1_000_000, ended_ns=ms*1_000_000+100))
    parent['cleanup']['exit_ns'] = 1_815_000_000
    return packet


class IsolatedGameReportTests(unittest.TestCase):
    def test_sky1_title_receipt_requires_advancing_frames_and_exact_owner(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            cfg = plan('sky1', 'unminimized')
            profile = select_profile('sky1', 'core-lifecycle')
            window = dict(hwnd=456, tid=123, visible=True, minimized=False, window_class=cfg['window_class'])
            owned = dict(pid=100, creation_filetime=42)
            start, end = 100_000_000, 400_000_000
            value = dict(format=FORMAT, version=3, game='sky1', window_state='unminimized',
                         sky1_title=True, read_only_station=True, launch_arguments=[], window=window, owned=owned,
                         launch_ns=1, observed_ns=[start, end], display_timeline={}, display_before={},
                         cleanup={'exit_ns': end + 1}, artifacts={'field-contract': 'a'*64})
            snapshot = dict(record_index=0, state_id=4, requested_state_id=4, top_menu=True, atomic=False)
            samples = [dict(ns=ns, window=window, snapshot=dict(snapshot, frame_count=frames))
                       for ns, frames in zip((start, 250_000_000, end), (3, 12, 21))]
            packet = dict(identity=dict(owned, sha256=profile['sha256']), samples=samples)
            title_path = folder/'sky1-title-state.json'
            value['artifacts']['sky1-title-state'] = write(title_path, packet)
            with (patch('isolated_game_report.read_verified_field_contract'),
                  patch('isolated_game_report.foreground_evidence'),
                  patch('isolated_game_report.check_display_timeline')):
                self.assertEqual(verify_sky1_title(value, folder, cfg, profile)['sky1_title']['frame_count'], 21)
                samples[-1]['snapshot']['frame_count'] = 12
                value['artifacts']['sky1-title-state'] = write(title_path, packet)
                with self.assertRaisesRegex(ValueError, 'did not advance'):
                    verify_sky1_title(value, folder, cfg, profile)
                samples[-1]['snapshot']['frame_count'] = 21
                packet['identity']['creation_filetime'] = 43
                value['artifacts']['sky1-title-state'] = write(title_path, packet)
                with self.assertRaisesRegex(ValueError, 'another process'):
                    verify_sky1_title(value, folder, cfg, profile)

    def test_native_probe_preserves_guard_failure_before_attach(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            stage = tuple(folder / name for name in ('candidate.dll', 'injector.exe', 'probe.lua'))
            for path in (*stage, folder / 'originals.json'):
                path.write_bytes(b'fixture')
            guard = Mock(side_effect=[None, RuntimeError('Owned audio probe timed out')])
            with (patch.object(isolated_copy_search, 'prepare_native_stage', return_value=stage),
                  patch.object(isolated_copy_search, 'command') as command,
                  patch.object(isolated_copy_search, 'candidate_module') as module):
                with self.assertRaisesRegex(RuntimeError, '^Owned audio probe timed out$'):
                    isolated_copy_search.probe(Mock(pid=7), {'id': 'sky2'}, {}, {}, folder, (), guard)
            self.assertEqual([entry.args[1] for entry in command.call_args_list], ['capture-originals'])
            module.assert_not_called()
            packet = json.loads((folder / 'lua-copy.json').read_bytes())
            self.assertEqual((packet['status'], packet['error']), ('failed', 'Owned audio probe timed out'))
            self.assertNotIn('detach_error', packet)

    def test_native_probe_checks_detach_after_an_attach_attempt_times_out(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            stage = tuple(folder / name for name in ('candidate.dll', 'injector.exe', 'probe.lua'))
            for path in (*stage, folder / 'originals.json'):
                path.write_bytes(b'fixture')
            with (patch.object(isolated_copy_search, 'prepare_native_stage', return_value=stage),
                  patch.object(isolated_copy_search, 'command',
                               side_effect=[None, TimeoutError('Attach timed out'), None]) as command,
                  patch.object(isolated_copy_search, 'candidate_module', return_value={'base': 123}) as module,
                  patch.object(isolated_copy_search.subprocess, 'run',
                               return_value=Mock(returncode=0, stdout='{"restored":true}'))):
                with self.assertRaisesRegex(TimeoutError, '^Attach timed out$'):
                    isolated_copy_search.probe(Mock(pid=7), {'id': 'sky2'}, {}, {}, folder, (), Mock())
            self.assertEqual([entry.args[1] for entry in command.call_args_list],
                             ['capture-originals', 'attach', 'detach'])
            module.assert_called_once()
            packet = json.loads((folder / 'lua-copy.json').read_bytes())
            self.assertEqual((packet['status'], packet['error']), ('failed', 'Attach timed out'))
            self.assertEqual(packet['restoration'], {'restored': True})

    def test_journal_prefix_requires_three_complete_matching_starts(self):
        from combat_observations import encode, SKY2
        from isolated_resource_startup import MODS, started_prefix
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp)/'FDKss.log'
            self.assertIsNone(started_prefix(log,SKY2))
            lines = [f'[{name}] '.encode()+encode(dict(kind='start',format=adapter,version=1,build_sha256=SKY2))
                     for name,adapter in MODS.items()]
            log.write_bytes(b''.join(lines)[:-1])
            self.assertIsNone(started_prefix(log,SKY2))
            log.write_bytes(b''.join(lines))
            self.assertIsNone(started_prefix(log,'0'*64))
            self.assertEqual(started_prefix(log,SKY2), dict(bytes=log.stat().st_size,sha256=digest(log)))
            self.assertIsNone(started_prefix(log,SKY2,require_unavailable=True))
            unavailable = b'[PlayerResourceJournal] '+encode(dict(kind='sample',sequence=1,at_unix=0,state='unavailable'))
            log.write_bytes(b''.join(lines)+unavailable[:-1])
            self.assertIsNone(started_prefix(log,SKY2,require_unavailable=True))
            log.write_bytes(b''.join(lines)+unavailable)
            self.assertEqual(started_prefix(log,SKY2,require_unavailable=True),
                             dict(bytes=log.stat().st_size,sha256=digest(log)))

    def test_sky_window_uses_measured_display_only_in_copy(self):
        from run_isolated_game_test import GRAPHICS, sky_window_settings
        old, current = r'\\.\DISPLAY1', r'\\.\DISPLAY24'
        original = dict(display_name=old, display_id=123, window_mode=2, hdr=True)
        before = deepcopy(original)
        mode = dict(bits=32, width=2560, height=1440, flags=0, frequency=144)
        primary = Mock(return_value=current)
        copied, measured = sky_window_settings('sky2', original, primary, Mock(return_value=mode))
        self.assertEqual((copied['display_name'], measured), (old, mode))
        primary.assert_not_called()
        read = Mock(side_effect=[OSError('disconnected'), mode])
        copied, measured = sky_window_settings('sky2', original, primary, read)
        self.assertEqual(read.call_args_list, [call(old), call(current)])
        self.assertEqual(copied, dict(original, **GRAPHICS, display_name=current))
        self.assertEqual((measured, original), (mode, before))
        for stored, active in ((old, old), ('invalid', current), (old, current)):
            read = Mock(side_effect=OSError('unmeasurable'))
            with self.assertRaises(OSError):
                sky_window_settings('sky2', dict(original, display_name=stored), lambda: active, read)
            self.assertEqual(read.call_count, 2 if (stored, active)==(old, current) else 1)
        read = Mock(return_value=mode)
        sky_window_settings('sky1', original, primary, read)
        read.assert_called_once_with(current)
        for invalid in ({}, {'display_name': None}, {'display_name': ''}, {'display_name': old+'\0extra'}):
            with self.assertRaisesRegex(ValueError, 'display name'):
                sky_window_settings('sky2', invalid, primary, read)
        read.assert_called_once_with(current)

    def test_malformed_sky_graphics_refused_before_isolation(self):
        from run_isolated_game_test import prepare_storage
        for game in ('sky1', 'sky2'):
            for graphics in ([], [['display_name', r'\\.\DISPLAY1']]):
                with self.subTest(game=game, graphics=graphics), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    base, source = root/'base', root/'source'
                    base.mkdir()
                    source.mkdir()
                    original = write(base/'setting.json', dict(Graphics=graphics))
                    desktop = Mock()
                    with (patch.dict(sys.modules, game_test_desktop=desktop),
                          patch('run_isolated_game_test.SaveIsolation') as isolate,
                          self.assertRaisesRegex(ValueError, 'Graphics')):
                        prepare_storage(game, base, source, root)
                    desktop.primary_display.assert_not_called()
                    desktop.display_mode.assert_not_called()
                    isolate.assert_not_called()
                    self.assertFalse((root/'fixture').exists())
                    self.assertEqual(digest(base/'setting.json'), original)

    def test_display_observer_keeps_first_detected_change(self):
        timeline=dict(device='primary',samples=[])
        mode=dict(bits=32,width=1920,height=1080,flags=0,frequency=60)
        read_primary=Mock(side_effect=['primary','primary','primary','different'])
        read_mode=Mock(return_value=mode)
        sample_display(timeline,mode,read_primary,read_mode)
        with self.assertRaisesRegex(RuntimeError,'Primary display identity'):
            sample_display(timeline,mode,read_primary,read_mode)
        self.assertEqual([row['device_after'] for row in timeline['samples']],['primary','different'])
        self.assertEqual(read_mode.call_args_list,[call('primary'),call('primary')])

    def test_version_three_requires_display_evidence_bracketing_the_owned_interval(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            value=fixture(folder)
            value.update(version=3,job_ui=dict(before=0x50,after=0x50,owned_process_member=True))
            with self.assertRaisesRegex(ValueError,'timeline does not match receipt version'):
                verify_success(value,folder)
            device='primary'
            times=(50,450,850,1250,1550)
            rows=[dict(began_ns=ms*1_000_000,ended_ns=ms*1_000_000+100,device=device,device_after=device,
                       mode=dict(value['display_before'])) for ms in times]
            value['display_timeline']=dict(device=device,samples=rows)
            self.assertEqual(verify_success(value,folder)['primary_display']['samples'],5)
            primary_mode = dict(value['display_before'],width=1920,height=1080)
            value['display_timeline'] = dict(device=device,mode_before=primary_mode,
                                             samples=[dict(row,mode=primary_mode) for row in rows])
            self.assertEqual(verify_success(value,folder)['primary_display']['mode'],primary_mode)
            value['display_timeline'] = dict(device=device,samples=rows)
            for change,reason in ((rows[1:],'cover the owned interval'),(rows[:-1],'cover the owned interval'),
                                  (rows[:2]+rows[3:],'cover the owned interval'),
                                  (rows[:2]+[dict(rows[2],device_after='changed')]+rows[3:],'identity or configured mode'),
                                  (rows[:2]+[dict(rows[2],mode=dict(rows[2]['mode'],width=1280))]+rows[3:],'identity or configured mode')):
                value['display_timeline']['samples']=change
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError,reason):
                    verify_success(value,folder)

    def test_attributed_gpu_counter_cases_distinguish_advance_idle_and_unavailable(self):
        from game_gpu_engine import FORMAT as GPU_FORMAT, report as gpu_report, selected_rows

        first='luid_0x00000000_0x000000ab_phys_0_eng_0_engtype_3d'
        other='luid_0x00000000_0x000000ab_phys_0_eng_1_engtype_high priority compute'
        self.assertEqual(selected_rows([(f'pid_10_{first}',0,11),(f'pid_100_{first}',0,300),
                                       (f'pid_10_{other}',0xc0000bc6,400)],10),{first:11,other:None})
        with self.assertRaisesRegex(ValueError,'Repeated'):
            selected_rows([(f'pid_10_{first}',0,3),(f'pid_10_{first}',1,4)],10)

        def packet(values):
            identity=dict(pid=10,creation_filetime=11)
            return identity,dict(format=GPU_FORMAT,version=1,identity_before=identity,identity_after=identity,
                                 samples=[dict(began_ns=500_000_000+i*200_000_000,
                                              ended_ns=500_000_005+i*200_000_000,provider_stamp=2000+i,engines=engines)
                                          for i,engines in enumerate(values)])

        identity,value=packet([{first:n,other:None} for n in (0,3,4,4,8)])
        self.assertEqual(gpu_report(value,identity),dict(status='advancing',covered_engine_pairs=4,compared_engines=1,
                                                        advancing_engines=[first],largest_raw_delta=8))
        for values,expected in (([{first:10}]*5,'idle'),([{}, {first:3}, {other:1}, {first:3}, {}],'unavailable')):
            identity,value=packet(values)
            self.assertEqual(gpu_report(value,identity)['status'],expected)
        identity,value=packet([{first:n} for n in (0,3,2,5,6)])
        with self.assertRaisesRegex(ValueError,'counter reset'):
            gpu_report(value,identity)
        value['identity_after']=dict(identity,creation_filetime=12)
        with self.assertRaisesRegex(ValueError,'identity differs'):
            gpu_report(value,identity)

    def test_window_enumeration_failure_still_stops_the_owned_job(self):
        job = Mock()
        job.poll.return_value = None
        job.windows.side_effect = OSError('Desktop enumeration failed')
        job.stop.return_value = dict(method='job-termination', active_processes=0)
        cleanup = {}
        stop_owned_game(job, 'FDKAppClass', cleanup)
        job.stop.assert_called_once_with(None)
        self.assertEqual(cleanup['process'], job.stop.return_value)
        self.assertIn('Desktop enumeration failed', cleanup['close_discovery_error'])
        self.assertGreater(cleanup['exit_ns'], 0)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows job handles')
    def test_job_closes_before_waiting_and_releases_its_process_handle_on_timeout(self):
        import game_test_desktop as desktop

        for status in (0, 258):
            with self.subTest(status=status):
                job = desktop.DesktopJob.__new__(desktop.DesktopJob)
                job.job = 10
                job.process = 20
                job.desktop = 30
                win = Mock()
                win.WaitForSingleObject.return_value = status
                win.CloseDesktop.return_value = True
                with patch.object(desktop, '_winapi', win), patch.object(desktop, 'close_desktop', win.CloseDesktop):
                    if status:
                        with self.assertRaisesRegex(TimeoutError, 'Owned process did not exit'):
                            job.__exit__()
                    else:
                        job.__exit__()
                self.assertEqual(win.mock_calls, [call.CloseHandle(10), call.WaitForSingleObject(20, 3000),
                                                  call.CloseHandle(20), call.CloseDesktop(30)])

    def test_replays_linked_source_without_live_access(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            write(folder/'result.json', fixture(folder))
            outcome = report(folder/'result.json')
            self.assertEqual(outcome['status'], 'passed')
            self.assertEqual(outcome['present_advance'], 6)
            self.assertTrue(outcome['clock_cursor_changed'])

    def test_new_receipt_requires_both_job_policy_reads_and_owned_membership(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = fixture(folder)
            self.assertNotIn('job_ui',verify_success(receipt,folder))
            receipt['version'] = 2
            with self.assertRaisesRegex(ValueError,'job UI evidence'):
                verify_success(receipt,folder)
            flags = dict(before=0x50,after=0x50,owned_process_member=True)
            receipt['job_ui'] = flags
            self.assertEqual(verify_success(receipt,folder)['job_ui'],flags)
            for key,replacement in [('before',0x10),('after',0x40),('after',80.0),('owned_process_member',1)]:
                receipt['job_ui'] = dict(flags,**{key:replacement})
                with self.subTest(key=key,replacement=replacement), self.assertRaisesRegex(ValueError,'limit or membership'):
                    verify_success(receipt,folder)
            receipt['job_ui'] = flags
            receipt['read_only_station'] = True
            with self.assertRaisesRegex(ValueError,'station evidence'):
                verify_success(receipt,folder)
            access = dict(granted_access=0x203,child_handle_verified=True,desktop_name_only=True)
            receipt['station'] = access
            self.assertEqual(verify_success(receipt,folder)['station'],access)
            for key,replacement in [('granted_access',0x213),('child_handle_verified',False),('desktop_name_only',1)]:
                receipt['station'] = dict(access,**{key:replacement})
                with self.subTest(key=key,replacement=replacement), self.assertRaisesRegex(ValueError,'handle evidence'):
                    verify_success(receipt,folder)

    def test_rejects_foreground_window_identity_and_cleanup_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            original = fixture(folder)
            for label, mutate in (
                ('foreground PID', lambda row: row['foreground'][5].update(pid=row['owned']['pid'])),
                ('input desktop', lambda row: row['foreground'][5].update(desktop=row['desktop'].lower())),
                ('window', lambda row: row['foreground'][5].update(owned_window=dict(row['window'], minimized=False))),
                ('monitor gap', lambda row: row['foreground'].__delitem__(slice(4, 11))),
                ('owned pid', lambda row: row['owned'].update(pid=87)),
                ('saves', lambda row: row['cleanup'].update(data_sha256_after='a'*64)),
                ('forced close', lambda row: row['cleanup']['process'].update(method='job-termination')),
                ('window discovery', lambda row: row['cleanup'].update(close_discovery_error='failed')),
                ('field', lambda row: row['field_after'].update(battle_count=False)),
            ):
                with self.subTest(label=label):
                    altered = deepcopy(original)
                    mutate(altered)
                    with self.assertRaises(ValueError):
                        verify_success(altered, folder)

    def test_rejects_changed_artifact_and_flat_counter_even_with_updated_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            original = fixture(folder)
            child = folder/'present.json'
            counters = json.loads(child.read_bytes())
            for row in counters['samples']:
                row['present_le_hex'] = '00000000'
            sha = write(child, counters)
            with self.assertRaisesRegex(ValueError, 'Linked observation hash'):
                verify_success(original, folder)
            original['artifacts']['present'] = sha
            with self.assertRaisesRegex(ValueError, 'No verified CPU-side Present progress'):
                verify_success(original, folder)
            original['clock_only'] = True
            with self.assertRaisesRegex(ValueError, 'clock-only selection'):
                verify_success(original, folder)
            original.update(version=2,job_ui=dict(before=0x50,after=0x50,owned_process_member=True))
            observation = verify_success(original,folder)
            self.assertTrue(observation['clock_only'])
            self.assertEqual(observation['present_advance'],0)
            path = folder/'result.json'
            write(path,original)
            self.assertTrue(report(path)['clock_only'])
            games = {entry['game']:entry for entry in matrix([path])['games']}
            self.assertTrue(games['sky2']['windows']['minimized']['accepted'][0]['clock_only'])
            counters['samples'].pop()
            original['artifacts']['present'] = write(child,counters)
            with self.assertRaises(ValueError):
                verify_success(original,folder)

    def test_recheck_distinguishes_endpoint_aliasing_from_a_flat_ring(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            original = fixture(folder)
            path = folder/'resources.json'
            usage = json.loads(path.read_bytes())
            before = usage['game_timing']['before_wait']['values']
            after = usage['game_timing']['after_wait']
            after['values'] = before
            original['artifacts']['resources'] = write(path, usage)
            with self.assertRaisesRegex(ValueError, 'No verified game clock progress'):
                verify_success(original, folder)
            clock_only = dict(original,clock_only=True,version=2,
                              job_ui=dict(before=0x50,after=0x50,owned_process_member=True))
            with self.assertRaisesRegex(ValueError, 'No verified game clock progress'):
                verify_success(clock_only,folder)

            limits = CLOCK_RECHECK_LIMITS
            rows = [dict(began_ns=index*25_000_000, ended_ns=index*25_000_000, values=before.copy())
                    for index in range(limits['sample_count'])]
            rows[3]['values'].update(history_next=3, history_count=3)
            packet = dict(limits=limits, samples=rows, identity_after=original['identity'])
            retry = folder/'clock-recheck.json'
            original['artifacts']['clock-recheck'] = write(retry, packet)
            self.assertTrue(verify_success(original, folder)['clock_recheck_used'])
            rows[3]['values'] = before
            original['artifacts']['clock-recheck'] = write(retry, packet)
            with self.assertRaisesRegex(ValueError, 'No verified game clock progress'):
                verify_success(original, folder)

    def test_untested_game_and_failed_trial_never_pass(self):
        with self.assertRaisesRegex(ValueError, 'No protected'):
            plan('kyoto', 'minimized')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'result.json'
            write(path, dict(format=FORMAT, version=1, status='failed', error={'type': 'InterruptedError'}))
            audited = report(path)
            self.assertEqual(audited['status'], 'failed')
            self.assertEqual(audited['cleanup_verification']['process'], dict(status='not_started'))
            self.assertEqual(audited['cleanup_verification']['storage']['status'], 'unverified')

    def test_failed_trial_audits_process_and_original_storage_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            baseline = fixture(folder)
            baseline.update(status='failed',error=dict(type='AuditError',message='Display observation failed'))
            baseline['cleanup'].update(error='Display query failed',monitor_joined=False,close_discovery_error='window gone')
            baseline['cleanup']['process'].update(method='job-termination',exit_code=1,error='WM_CLOSE failed')
            path = folder/'result.json'

            def audit(value):
                write(path,value)
                audited = report(path)
                self.assertEqual((audited['status'],audited['error'],audited['cleanup']),
                                 ('failed',value['error'],value['cleanup']))
                return audited['cleanup_verification']

            checks = audit(baseline)
            self.assertEqual(checks['process'],dict(status='verified',method='job-termination',exit_code=1,
                                                   pinned_identity_checked=True,**baseline['owned']))
            self.assertEqual(checks['storage'],dict(status='verified',saves_activated=True))
            for label, mutate, process_status, storage_status in (
                ('changed identity', lambda v: v['owned'].update(creation_filetime=90), 'unverified','verified'),
                ('exit order', lambda v: v['cleanup'].update(exit_ns=v['launch_ns']), 'unverified','verified'),
                ('active job', lambda v: v['cleanup']['process'].update(active_processes=1), 'unverified','verified'),
                ('remaining process', lambda v: v['cleanup'].update(remaining_target_pids=[80]), 'unverified','unverified'),
                ('settings differ', lambda v: v['cleanup'].update(settings_sha256_after='b'*64), 'verified','unverified'),
                ('restore absent', lambda v: v['cleanup'].pop('storage'), 'verified','unverified'),
                ('launch interrupted', lambda v: v.pop('owned'), 'unverified','verified'),
            ):
                with self.subTest(label=label):
                    changed = deepcopy(baseline)
                    mutate(changed)
                    checks = audit(changed)
                    self.assertEqual((checks['process']['status'],checks['storage']['status']),
                                     (process_status,storage_status))
            early = deepcopy(baseline)
            early.pop('identity')
            self.assertFalse(audit(early)['process']['pinned_identity_checked'])

            journal = folder/'storage/save-isolation.json'
            contents = json.loads(journal.read_bytes())
            contents['state'] = 'original-restored'
            write(journal,contents)
            checks = audit(baseline)
            self.assertEqual(checks['process']['status'],'verified')
            self.assertEqual(checks['storage']['status'],'unverified')

    def test_failed_paired_trial_checks_both_original_journals_even_before_activation(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            game_data = {'save1/savedata':'a'*64}
            from isolated_yaml_preferences import SETTINGS
            prefs = {SETTINGS:'b'*64}
            after = tree_digest(game_data)
            prefs_after = tree_digest(prefs)
            cleanup = dict(process=None,remaining_target_pids=[],data_sha256_after=after,
                           settings_sha256_after=prefs[SETTINGS],preferences_sha256_after=prefs_after,
                           storage=dict(originals_restored=True,activated=True),
                           preferences=dict(originals_restored=True,activated=False))
            value = dict(format=FORMAT,version=3,status='failed',game='daybreak2',window_state='unminimized',
                         data_sha256_before=after,settings_sha256_before=prefs[SETTINGS],
                         preferences_sha256_before=prefs_after,cleanup=cleanup)
            (folder/'storage').mkdir()
            (folder/'preferences-storage').mkdir()
            write(folder/'storage/save-isolation.json',dict(state='complete',original_inventory=game_data))
            pref_path = folder/'preferences-storage/save-isolation.json'
            write(pref_path,dict(state='complete',original_inventory=prefs))
            path = folder/'result.json'
            write(path,value)
            checks = report(path)['cleanup_verification']
            self.assertEqual(checks['process']['status'],'not_started')
            self.assertEqual(checks['storage'],dict(status='verified',saves_activated=True,preferences_activated=False))
            write(pref_path,dict(state='complete',original_inventory={SETTINGS:'c'*64}))
            self.assertEqual(report(path)['cleanup_verification']['storage']['status'],'unverified')

    def test_eight_game_matrix_keeps_launch_profiles_and_saved_evidence_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            passed = folder/'result.json'
            failed = folder/'refused.json'
            write(passed, fixture(folder))
            write(failed, dict(format=FORMAT, version=1, status='failed', game='sky1', window_state='minimized'))
            by_game = {row['game']: row for row in matrix([passed, failed])['games']}
            self.assertEqual(len(by_game), 8)
            self.assertTrue(all(row['offline_present_plan'] for row in by_game.values()))
            self.assertTrue(by_game['sky1']['separate_desktop_launch_profile'])
            self.assertEqual(len(by_game['sky1']['windows']['minimized']['failed']), 1)
            self.assertEqual(by_game['sky1']['windows']['minimized']['accepted'], [])
            self.assertEqual(len(by_game['sky2']['windows']['minimized']['accepted']), 1)
            self.assertTrue(by_game['ysxpn']['separate_desktop_launch_profile'])
            self.assertTrue(by_game['ysx']['separate_desktop_launch_profile'])
            self.assertEqual(by_game['ysx']['windows']['unminimized']['accepted'],[])
            self.assertEqual(by_game['ysxpn']['windows']['minimized']['accepted'],[])
            self.assertEqual(plan('ysxpn',None)['window_state'],'unminimized')
            self.assertEqual(plan('sky2',None)['window_state'],'minimized')
            self.assertTrue(by_game['daybreak2']['separate_desktop_launch_profile'])
            self.assertEqual(by_game['daybreak2']['windows']['unminimized']['accepted'],[])
            self.assertEqual(plan('daybreak2',None)['window_class'],'Kuro2')
            self.assertEqual(plan('daybreak2',None)['window_state'],'unminimized')
            self.assertTrue(by_game['horizon']['separate_desktop_launch_profile'])
            self.assertEqual(by_game['horizon']['windows']['unminimized']['accepted'],[])
            self.assertEqual(plan('horizon',None)['window_class'],'Kai')
            self.assertTrue(plan('horizon',None)['external_only'])
            self.assertTrue(by_game['daybreak1']['separate_desktop_launch_profile'])
            self.assertEqual(by_game['daybreak1']['windows']['unminimized']['accepted'],[])
            self.assertEqual(plan('daybreak1',None)['window_class'],'Kuro')
            self.assertTrue(plan('daybreak1',None)['allow_missing_preferences'])
            self.assertFalse(by_game['kyoto']['separate_desktop_launch_profile'])
            self.assertIn('copied-save navigation', by_game['kyoto']['next_dependency'])
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                matrix([passed, passed])

    def test_nordics_contract_and_bracketing_scene_require_exact_fixture_and_state(self):
        from application_state import ObservationTransition
        from isolated_scene_field import capture_from, read_contract, validate_copy
        from run_isolated_game_test import field_matches

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            fixture = folder/'fixture'
            slot = fixture/'save000'
            slot.mkdir(parents=True)
            for name in ('detail.json','icon0.png','user.dat'):
                (slot/name).write_bytes(name.encode('ascii'))
            hashes = {f'save000/{name}':digest(slot/name) for name in ('detail.json','icon0.png','user.dat')}
            profile = select_profile('ysxpn','core-lifecycle')
            path = folder/'contract.json'
            value = dict(format='fdkss.nordics-known-field',version=1,game='ysxpn',build_sha256=profile['sha256'],save_slot='save000',
                         scene_path='scene/mp_s0001.json',state_id=4,fixture_tree_sha256=tree_digest(hashes))
            write(path,value)
            self.assertEqual(read_contract(path,profile,fixture),value)
            scene = dict(kind='path',value=value['scene_path'],atomic=False)
            state = dict(snapshot=dict(state_id=4))
            with patch('isolated_scene_field.current_scene.capture_from',return_value=scene), \
                 patch('isolated_scene_field.application_state.capture_from',return_value=state):
                copy = capture_from(object(),profile)
            validate_copy(copy,profile)
            self.assertTrue(field_matches(copy,value))
            self.assertFalse(field_matches(dict(copy,state_id=5),value))
            with patch('isolated_scene_field.current_scene.capture_from',side_effect=[scene,None]), \
                 patch('isolated_scene_field.application_state.capture_from',return_value=state), self.assertRaises(ObservationTransition):
                capture_from(object(),profile)
            (slot/'user.dat').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'digest differ'):
                read_contract(path,profile,fixture)

    def test_daybreak2_known_field_uses_stored_name_and_paired_system_save(self):
        from isolated_scene_field import capture_from, read_contract, validate_copy
        from run_isolated_game_test import field_matches
        from run_sky2_integration import inventory

        profile = select_profile('daybreak2','core-lifecycle')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root/'fixture'
            for slot in ('save000','sdmem000'):
                folder = fixture/slot
                folder.mkdir(parents=True)
                for name in ('detail.json','icon0.png','user.dat'):
                    (folder/name).write_bytes(name.encode('ascii'))
            path = root/'contract.json'
            value = dict(format='fdkss.daybreak2-known-field',version=1,game='daybreak2',build_sha256=profile['sha256'],
                         save_slot='save000',scene_name='c0000',state_id=4,fixture_tree_sha256=tree_digest(inventory(fixture)))
            write(path,value)
            self.assertEqual(read_contract(path,profile,fixture),value)
            scene = dict(kind='name',value='c0000',atomic=False)
            state = dict(snapshot=dict(state_id=4))
            with patch('isolated_scene_field.current_scene.capture_from',return_value=scene), \
                 patch('isolated_scene_field.application_state.capture_from',return_value=state):
                copy = capture_from(object(),profile)
            validate_copy(copy,profile)
            self.assertTrue(field_matches(copy,value))
            self.assertFalse(field_matches(dict(copy,scene_name='e2001'),value))
            with self.assertRaises(ValueError):
                validate_copy(dict(copy,state_id=6),profile)
            (fixture/'sdmem000'/'user.dat').unlink()
            path.unlink()
            write(path,dict(value,fixture_tree_sha256=tree_digest(inventory(fixture))))
            with self.assertRaisesRegex(ValueError,'fixture files or digest differ'):
                read_contract(path,profile,fixture)

    def test_scene_history_requires_observed_field_and_consistent_latest(self):
        from isolated_scene_history import check_observation,decode
        from live_actor_query_report import AuditError

        expected = 'scene/mp_s0001.json'
        contract = dict(game='ysx',scene_path=expected)
        native = dict(path=expected,atomic=False)
        response = ('false\tfalse\t2\t1\tscene/intro.json\tfalse\t2\t'+expected+
                    '\ttrue\t2\t'+expected+'\ttrue')
        observation = dict(before=native,after=native,history=decode(response))
        self.assertEqual(check_observation(observation,contract)['completions'],2)
        for changed in (
            response.replace('2\t1\t','2\t3\t',1),
            response.replace(expected,'scene/wrong.json'),
            response.replace('true','false'),
        ):
            with self.assertRaises(AuditError):
                check_observation(dict(observation,history=decode(changed)),contract)
        with self.assertRaises(AuditError):
            decode(response+'\t')

    def test_named_scene_history_rejects_receipts_without_callback_evidence(self):
        from isolated_scene_history import FORMAT, audit
        from live_actor_query_report import AuditError

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for game in ('daybreak1','daybreak2','horizon'):
                with self.subTest(game=game):
                    row = dict(format=FORMAT,version=1,status='passed',game=game,identity={})
                    sha = write(folder/'scene-history.json',row)
                    with self.assertRaisesRegex(AuditError,'callback evidence'):
                        audit(folder,sha,dict(id=game),{},'a'*64,dict(game=game),(1,2),(3,4))

    def test_early_field_visibility_waits_for_the_expected_successful_load(self):
        from isolated_scene_history import wait_for_completion

        path = 'scene/c0000.json'
        query = Mock(side_effect=['false','scene/title.json','false',path])
        guard = Mock()
        with patch('isolated_scene_history.time.sleep') as sleep:
            wait_for_completion(path,query,guard)
        self.assertEqual((guard.call_count,query.call_count,sleep.call_count),(4,4,3))
        with (patch('isolated_scene_history.time.monotonic',side_effect=[0,1,11]),
              self.assertRaisesRegex(TimeoutError,'did not complete')):
            wait_for_completion(path,lambda _:path,guard)
        query.reset_mock()
        with self.assertRaisesRegex(RuntimeError,'stopped'):
            wait_for_completion(path,query,Mock(side_effect=RuntimeError('stopped')))
        query.assert_not_called()

    def test_startup_readiness_retries_only_transient_read_timeouts_within_budget(self):
        from isolated_scene_history import wait_for_completion

        path = 'scene/c0000.json'
        busy = OSError('busy')
        busy.winerror = 231
        query = Mock(side_effect=[TimeoutError('read timed out'),busy,path])
        guard = Mock()
        with (patch('isolated_scene_history.time.sleep'),
              patch('isolated_scene_history.time.monotonic',side_effect=[0,0,1,2,9,9.75,9.8])):
            wait_for_completion(path,query,guard)
        self.assertEqual(query.call_args_list,[call(1000),call(1000),call(250)])
        self.assertEqual(guard.call_count,3)
        for error in (RuntimeError('invalid sample'),OSError('lost connection')):
            query = Mock(side_effect=error)
            with self.assertRaisesRegex(type(error),str(error)):
                wait_for_completion(path,query,guard)
            query.assert_called_once()
        query = Mock()
        with self.assertRaisesRegex(TimeoutError,'trial expired'):
            wait_for_completion(path,query,Mock(side_effect=TimeoutError('trial expired')))
        query.assert_not_called()

    def test_named_scene_history_requires_both_exact_loader_path_and_independent_name(self):
        from isolated_scene_history import check_observation,decode
        from live_actor_query_report import AuditError

        for game,name in (('daybreak1','c0000'),('daybreak2','c0000'),('horizon','d6010')):
            contract = dict(game=game,scene_name=name)
            field = dict(native_name=name,atomic=False)
            if game=='horizon':
                field['name_policy']='horizon'
            path = 'scene/'+name+'.json'
            def observation(path):
                entry = '1\t'+path+'\ttrue'
                history = decode('false\tfalse\t1\t'+entry+'\t'+entry)
                return dict(before=field,after=field,history=history)
            good = observation(path)
            with self.subTest(game=game):
                self.assertEqual(check_observation(good,contract)['scene_path'],path)
                for bad in (observation('other/'+name+'.json'),observation('scene/'+name+'.bak'),
                            dict(good,before=dict(field,native_name='other')),
                            dict(good,after=dict(field,native_name='other'))):
                    with self.assertRaises(AuditError):
                        check_observation(bad,contract)
                for wrong in (dict(contract,scene_name='other'),dict(contract,game='sky1')):
                    with self.assertRaises(AuditError):
                        check_observation(good,wrong)

    def test_nordics_native_details_compare_exact_class_amid_other_movement(self):
        from application_state import ObservationTransition
        from export_scene_actor_details import FORMAT, SCOPE, wire_bytes
        from isolated_actor_details import TERRAIN_CLASS, compare_copies

        profile = select_profile('ysxpn','core-lifecycle')
        stable = dict(class_name=TERRAIN_CLASS,update_flags=48,strings=[dict(hex='6162',hash=7)],
                      translation=[-0.,1.,2.],rotation_xyzw=[1.,0.,0.,0.])
        animated = dict(stable,class_name='.?AVBasicActor@fdk@@',translation=[1.,1.,2.])
        base = dict(actor_count=2,scene_count=1,string_hashes=[True],actors=[stable,animated],atomic=False)
        after = deepcopy(base)
        after['actors'][1]['translation'][0] = 2.
        exported = dict(format=FORMAT,version=1,game='ysxpn',build_sha256=profile['sha256'],scope=SCOPE,
                        snapshot=deepcopy(base),transfer=dict(key='__fdkss_owned_'+'1'*32,bytes=wire_bytes(base),
                        pages=1,cleanup_confirmed=True,cleanup_state='deleted'))
        matched,total = compare_copies(base,exported,after,profile)
        self.assertEqual((matched['actor_count'],total),(1,2))
        exported['snapshot']['actors'][0]['translation'][0] = 0.
        with self.assertRaisesRegex(ValueError,'differs from the independent copy'):
            compare_copies(base,exported,after,profile)
        after['actors'][0]['translation'][0] = 0.
        with self.assertRaises(ObservationTransition):
            compare_copies(base,exported,after,profile)

    def test_native_copy_search_audit_requires_linked_candidate_comparison_and_originals(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = fixture(folder)
            native = add_native_fixture(folder, receipt)
            self.assertEqual(verify_success(receipt, folder)['native_copy_search']['matched_records'], 2)
            with self.assertRaisesRegex(ValueError, 'hash differs'):
                stage_inputs(folder/'native/stage', '0'*64)
            mismatched = deepcopy(native)
            mismatched['api'][1] = '3'
            result = folder/'native/lua-copy.json'
            receipt['artifacts']['native-copy-search'] = write(result, mismatched)
            with self.assertRaisesRegex(ValueError, 'Independent stored Actor matches differ'):
                verify_success(receipt, folder)
            receipt['artifacts']['native-copy-search'] = write(result, native)
            write(folder/'native/originals.json.verified.json', dict(native['restoration'], verified=False))
            with self.assertRaisesRegex(ValueError, 'restoration evidence differs'):
                verify_success(receipt, folder)

    def test_time_scale_requires_the_requested_edit_and_same_restored_receiver(self):
        from isolated_time_scale import CHANGED, FRAMEWORK, ORIGINAL

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = fixture(folder)
            native = add_native_fixture(folder, receipt)
            receipt['native_time_scale'] = True
            with self.assertRaisesRegex(ValueError, 'does not match the request'):
                verify_success(receipt, folder)
            point = dict(root=0x20000, table=receipt['identity']['image_base']+FRAMEWORK['sky2'][1],
                         owner=42, scale_hex=ORIGINAL)
            native['time_scale'] = dict(before=point, mismatch=['false','1.0','1.0','false'],
                                        unchanged=dict(point), applied=['true','1.0','0.75','false'],
                                        changed=dict(point,scale_hex=CHANGED), restored=dict(point))
            link = folder/'native/lua-copy.json'
            receipt['artifacts']['native-copy-search'] = write(link,native)
            self.assertEqual(verify_success(receipt,folder)['native_copy_search']['time_scale'],
                             dict(mismatch_left_original=True,original=1.,applied=.75,restored=1.))
            for key, change, error in (('restored',dict(point,owner=43),'receiver changed'),
                                       ('restored',dict(point,scale_hex=CHANGED),'read differs'),
                                       ('mismatch',['true','1.0','1.0','false'],'results differ')):
                with self.subTest(key=key,change=change):
                    changed = deepcopy(native)
                    changed['time_scale'][key] = change
                    receipt['artifacts']['native-copy-search'] = write(link,changed)
                    with self.assertRaisesRegex(ValueError,error):
                        verify_success(receipt,folder)

    def test_placement_original_unwind_runs_cover_the_complete_pinned_body(self):
        import hashlib
        import re
        from isolated_actor_placement import RANGES, RVA, original_bytes

        profile = (Path(__file__).parents[1]/'src/windows/placement_profiles.h').read_text(encoding='utf8')
        body = bytes.fromhex(re.search(r'Profile sky2\{[^"]+"([0-9a-f]+)"',profile)[1])
        rows = []
        for rva,size in RANGES:
            part = body[rva-RVA:rva-RVA+size]
            sha = hashlib.sha256(part).hexdigest()
            rows.append(dict(rva=rva,size=size,hex=part.hex(),expected_sha256=sha,observed_before_sha256=sha))
        self.assertEqual(original_bytes(dict(bodies=list(reversed(rows)))),body)
        with self.assertRaisesRegex(ValueError,'unwind ranges'):
            original_bytes(dict(bodies=rows[:-1]))
        rows[1]['hex'] = '00'*rows[1]['size']
        with self.assertRaisesRegex(ValueError,'range fingerprint'):
            original_bytes(dict(bodies=rows))

    def test_placement_audit_checks_owner_progress_raw_transform_and_preserved_axes(self):
        import struct
        from isolated_actor_placement import BODY_SHA, TAIL_SHA, check, float32

        player = '0x20000'
        contract = dict(map_id='mp2000',position=[1.,2.,3.])
        baseline = dict(map_id='mp2000',position=[1.,2.,3.],player_address=player,
                        scene_address='0x30000',battle_count=0,atomic=False)

        def point(x, height=2., translation=None):
            position = [x,height,3.]
            matrix = (1.,0.,0.,0.,0.,1.,0.,0.,0.,0.,1.,0.,x if translation is None else translation,height,3.,1.)
            words = [struct.pack('<3f',*position).hex(),struct.pack('<4f',0.,0.,0.,1.).hex(),struct.pack('<16f',*matrix).hex()]
            return dict(field=dict(baseline,position=position),words=words,entry='e901020304',tail_sha256=TAIL_SHA)

        x = float32(1.01)
        height = float32(2.005)
        record = dict(before=point(1.),owner=9,original_sha256=BODY_SHA,target_x=x,
                      moved_reply=['10',str(x),'2.0','3.0','2.0','3.0'],moved=[dict(updates=11,pose=point(x,height))],
                      restored_reply=['11','1.0',str(height),'3.0',str(height),'3.0'],restored=[dict(updates=12,pose=point(1.,height))])
        self.assertEqual(check(record,contract,player)['restored_x'],1.)
        for phase, change, reason in (
            ('moved',[dict(updates=10,pose=point(x,height))],'owner progress'),
            ('restored',[dict(updates=12,pose=point(1.,height,translation=x))],'transform'),
            ('moved_reply',['10',str(x),'2.1','3.0','2.0','3.0'],'preserved axes'),
            ('restored',[dict(updates=12,pose=dict(point(1.,height),entry='e910203040'))],'hook identity'),
        ):
            with self.subTest(phase=phase,reason=reason):
                with self.assertRaisesRegex(ValueError,reason):
                    check(dict(record,**{phase:change}),contract,player)
        conditional = dict(record, version=2, unchanged_reply=['8','false','1.0','1.0','false','1.0','2.0','3.0','2.0','3.0'],
                           unchanged=[dict(updates=9,pose=point(1.))])
        conditional['moved_reply'] = ['10','true','1.0',str(x),'false',str(x),'2.0','3.0','2.0','3.0']
        conditional['restored_reply'] = ['11','true',str(x),'1.0','false','1.0',str(height),'3.0',str(height),'3.0']
        self.assertTrue(check(conditional,contract,player)['mismatch_left_original'])
        conditional['unchanged_reply'][1] = 'true'
        with self.assertRaisesRegex(ValueError,'Conditional placement reply'):
            check(conditional,contract,player)

    def test_cp_edit_audit_requires_same_status_chain_unchanged_fields_and_owner_progress(self):
        import struct
        from isolated_player_resource import ACTOR_TABLE, GETTER_SHA, SETTER_SHA, check

        player='0x20000'
        contract=dict(map_id='mp2000',position=[1.,2.,3.])
        identity=dict(image_base=0x140000000)
        field=dict(map_id='mp2000',position=[1.,2.,3.],player_address=player,scene_address='0x30000',
                   battle_count=0,atomic=False)
        def sample(cp):
            return dict(field=field,table=identity['image_base']+ACTOR_TABLE,link=0x50000,status=0x60000,
                        framework=0x70000,owner=9,raw=struct.pack('<9I',0,99,10,10,10,1,5,cp,200).hex(),entry='e901020304')

        steps=[]
        for i,(name,applied,old,new) in enumerate((('mismatch','false',200,200),('edit','true',200,199),('restore','true',199,200))):
            tick=2*i+1
            steps.append(dict(name=name,reply=[str(tick),applied,str(old),str(new),'200','false',str(new)],
                              samples=[dict(updates=tick+1,memory=sample(new))]))
        record=dict(before=sample(200),setter_sha256=SETTER_SHA,getter_sha256=GETTER_SHA,target=199,steps=steps)
        self.assertEqual(check(record,identity,contract,player),
                         dict(original=200,temporary=199,restored=200,maximum=200,mismatch_left_original=True))
        for field_name,value,reason in (('status',0x80000,'changed between samples'),('owner',10,'changed between samples'),
                                       ('raw',struct.pack('<9I',0,99,10,9,10,1,5,199,200).hex(),'surrounding status')):
            changed=deepcopy(record)
            changed['steps'][1]['samples'][0]['memory'][field_name]=value
            with self.subTest(field_name=field_name), self.assertRaisesRegex(ValueError,reason):
                check(changed,identity,contract,player)
        steps[2]['samples'][0]['updates']=int(steps[2]['reply'][0])
        with self.assertRaisesRegex(ValueError,'advancing owner update'):
            check(record,identity,contract,player)

    def test_name_observer_audit_checks_the_empty_stored_name_on_the_second_slot(self):
        from isolated_actor_details import ED9_TERRAIN, check_name_counts

        contract = dict(scene_name='c0000')
        original = dict(scene_count=1,actors=[
            dict(class_name=ED9_TERRAIN, strings=[dict(hex=b'FieldTerrain'.hex()),dict(hex='')]),
            dict(class_name='other', strings=[dict(hex=b'fieldTerrain'.hex()),dict(hex='')]),
        ])
        match = 'FieldTerrain|1|1|name|c0000|false|true|true'
        absent = 'fieldTerrain|0|1|name|c0000|false|true|true'
        receipt = dict(direct=['1','0','1','1','false','false','1','1','false'], observation=dict(
            started=0,before_cancel=[[8,1,1,match,absent]],cancelled=['true','true','false',9],
            after_cancel=[[15,1,1,match,absent]]))
        self.assertEqual(check_name_counts(receipt,'daybreak2',original,original,contract,'scene_name')['second_slot_empty_name_count'],1)
        changed = deepcopy(original)
        changed['actors'][0]['strings'][1]['hex'] = b'Replacement'.hex()
        with self.assertRaisesRegex(ValueError,'Independent Actor stored names differ'):
            check_name_counts(receipt,'daybreak2',original,changed,contract,'scene_name')
        receipt['direct'][6] = '0'
        with self.assertRaisesRegex(ValueError,'Lua Actor name counts differ'):
            check_name_counts(receipt,'daybreak2',original,original,contract,'scene_name')

    def test_actor_method_check_requires_requested_linked_and_matching_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = fixture(folder)
            packet = add_native_fixture(folder, receipt)
            self.assertNotIn('actor_methods', verify_success(receipt, folder)['native_copy_search'])
            receipt['native_actor_methods'] = True
            with self.assertRaisesRegex(ValueError, 'does not match the request'):
                verify_success(receipt, folder)

            actor = '0x10000'
            packet['memory_before']['address'] = packet['memory_after']['address'] = actor
            point = dict(map_id='mp2000', player_address=actor, scalars=list(SCALARS), transform_hex='00'*64)
            packet['actor_methods'] = dict(before=point, after=deepcopy(point), methods=list(METHODS),
                                           scalars=list(SCALARS), transform_hex=point['transform_hex'],
                                           refusals=['false','false'], attempts=1)
            link = folder/'native/lua-copy.json'
            receipt['artifacts']['native-copy-search'] = write(link,packet)
            self.assertEqual(verify_success(receipt, folder)['native_copy_search']['actor_methods'],
                             dict(declarations=6, matched_getters=4, transform_bytes=64))

            del receipt['native_actor_methods']
            with self.assertRaisesRegex(ValueError, 'does not match the request'):
                verify_success(receipt, folder)
            receipt['native_actor_methods'] = True
            for key, replacement, reason in (
                ('transform_hex', 'aa'*64, 'transform differs'),
                ('methods', list(reversed(METHODS)), 'declarations'),
                ('attempts', True, 'attempt limit'),
                ('after', dict(point, player_address='0x20000'), 'changed around'),
            ):
                with self.subTest(key=key):
                    changed = deepcopy(packet)
                    changed['actor_methods'][key] = replacement
                    receipt['artifacts']['native-copy-search'] = write(link,changed)
                    with self.assertRaisesRegex(ValueError, reason):
                        verify_success(receipt, folder)

    def test_authored_script_replay_checks_selected_program_bytes_and_result(self):
        from isolated_script_authoring import (FUNCTION, INPUT, JOB_RELOAD, OUTPUT, PREVIEW_EXPECTED, PREVIEW_OUTPUT,
                                              QUANTUM, prepare, preview_vectors)

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = fixture(folder)
            packet = add_native_fixture(folder, receipt)
            native = folder/'native'
            source, source_sha, compiled = prepare()
            (native/INPUT).write_bytes(source.read_bytes())
            (native/OUTPUT).write_bytes(compiled)
            packet['authored_script'] = dict(source_sha256=source_sha, compiled_sha256=digest(native/OUTPUT),
                                             function=FUNCTION, quantum=QUANTUM, queued=['queued','0','true'],
                                             completed=['complete','47','integer','7','','1','0','1','0'], updates=[3,8])
            link = native/'lua-copy.json'
            receipt['artifacts']['native-copy-search'] = write(link,packet)
            with self.assertRaisesRegex(ValueError,'does not match the request'):
                verify_success(receipt,folder)
            receipt['native_authored_script'] = True
            expected = dict(function=FUNCTION,result=47,slices=7,compiled_bytes=len(compiled),callbacks=1)
            self.assertEqual(verify_success(receipt,folder)['native_copy_search']['authored_script'],expected)
            (native/OUTPUT).write_bytes(bytes([compiled[0]^1])+compiled[1:])
            with self.assertRaisesRegex(ValueError,'Archived authored program differs'):
                verify_success(receipt,folder)
            (native/OUTPUT).write_bytes(compiled)
            (native/PREVIEW_OUTPUT).write_bytes(preview_vectors())
            packet['authored_script']['preview'] = dict(values=PREVIEW_EXPECTED.copy(),vectors_sha256=digest(native/PREVIEW_OUTPUT))
            receipt['artifacts']['native-copy-search'] = write(link,packet)
            expected['preview'] = dict(modes=['private-wait','pure','private-timer-read'],refusals=3,queued_jobs=0)
            self.assertEqual(verify_success(receipt,folder)['native_copy_search']['authored_script'],expected)
            packet['authored_script']['preview']['values'][9] = '1'
            receipt['artifacts']['native-copy-search'] = write(link,packet)
            with self.assertRaisesRegex(ValueError,'Archived preview vectors or results differ'):
                verify_success(receipt,folder)
            packet['authored_script']['preview']['values'][9] = '0'
            packet['authored_script']['completed'][1] = '48'
            receipt['artifacts']['native-copy-search'] = write(link,packet)
            with self.assertRaisesRegex(ValueError,'Authored job result'):
                verify_success(receipt,folder)
            packet['authored_script']['completed'][1] = '47'
            job_reload = dict(version=1,status='passed',before=['1','1','complete'],queued=['2','1,2','queued','0','1','1','256'],
                              running=[['running','1','1,2']],request='queued',
                              after=[['true','0','true','true','0','0','0','2']])
            packet['authored_script']['job_reload_sha256'] = write(native/JOB_RELOAD,job_reload)
            receipt['artifacts']['native-copy-search'] = write(link,packet)
            expected['job_reload'] = dict(ids=[1,2],queued_and_retained=2,old_ids_unavailable=True,active_bytes_after_reload=0)
            self.assertEqual(verify_success(receipt,folder)['native_copy_search']['authored_script'],expected)
            job_reload['after'][0][6] = '64'
            write(native/JOB_RELOAD,job_reload)
            with self.assertRaisesRegex(ValueError,'receipt digest differs'):
                verify_success(receipt,folder)
            packet['authored_script']['job_reload_sha256'] = digest(native/JOB_RELOAD)
            receipt['artifacts']['native-copy-search'] = write(link,packet)
            with self.assertRaisesRegex(ValueError,'storage or state survived'):
                verify_success(receipt,folder)
            job_reload['queued'][:2] = ['3','1,3']
            job_reload['running'][0][2] = '1,3'
            job_reload['after'][0][6] = '0'
            packet['authored_script']['job_reload_sha256'] = write(native/JOB_RELOAD,job_reload)
            discard = dict(queued=['1','2','queued','0','false'],
                           before=['complete','47','7','1,2','0','2','0'],
                           after=['true','false','true','47','1','0','1','0','complete'])
            packet['authored_script']['job_discard'] = discard
            receipt['artifacts']['native-copy-search'] = write(link,packet)
            accepted = verify_success(receipt,folder)['native_copy_search']['authored_script']
            self.assertEqual(accepted['job_discard'],dict(discarded_id=2,retained_before=2,retained_after=1,held_result=47))
            discard['after'][6] = '2'
            receipt['artifacts']['native-copy-search'] = write(link,packet)
            with self.assertRaisesRegex(ValueError,'Authored result discard'):
                verify_success(receipt,folder)

    def test_failed_field_audio_preserves_partial_samples_and_reports_the_deadline(self):
        from run_isolated_game_test import record_field_audio

        packet = dict(status='failed',samples=[{}]*4,
                      error=dict(type='TimeoutError',message='owned audio series exceeded its deadline'))
        save = Mock()
        with self.assertRaisesRegex(RuntimeError,'owned audio series exceeded its deadline'):
            record_field_audio(save,packet)
        save.assert_called_once_with('audio',packet)
        self.assertEqual(len(packet['samples']),4)
        complete = dict(status='recorded',samples=[{}]*5)
        record_field_audio(save,complete)
        save.assert_called_with('audio',complete)

    def test_audio_replay_requires_created_identity_bounds_and_tool_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            receipt=fixture(folder)
            self.assertNotIn('audio_sessions',verify_success(receipt,folder))
            probe=folder/AUDIO_PROBE
            probe.write_bytes(b'synthetic audio executable')
            receipt['audio_probe_sha256']=digest(probe)
            first=receipt['observed_ns'][0]
            reading=dict.fromkeys(AUDIO_COUNTERS,0) | receipt['owned']
            reading.update(status='recorded',endpoint_count=1,matched_sessions=1,active_sessions=1,known_states=1,
                           volume_states=1,muted_sessions=1,active_volume_states=1,muted_active_sessions=1,
                           peak_meters=1,maximum_peak=.125)
            rows=[]
            for index in range(AUDIO_LIMITS['sample_count']):
                tick=first+index*AUDIO_LIMITS['interval_ms']*1_000_000
                rows.append(dict(began_ns=tick,ended_ns=tick,reading=reading.copy()))
            packet=dict(format=AUDIO_FORMAT,version=1,status='recorded',scope=AUDIO_SCOPE,
                        probe_sha256=receipt['audio_probe_sha256'],identity=receipt['identity'],
                        identity_after=receipt['identity'],limits=AUDIO_LIMITS,origin_ns=first,samples=rows)
            path=folder/'audio.json'
            receipt['artifacts']['audio']=write(path,packet)
            audited=verify_success(receipt,folder)['audio_sessions']
            self.assertEqual(audited['all_attributed_active_muted_samples'],5)
            self.assertEqual(audited['maximum_reported_peak'],.125)
            for field, replacement, problem in (
                ('creation_filetime',1,'exact owned process'),
                ('muted_active_sessions',2,'contradict attribution'),
                ('maximum_peak',2,'normalized audio peak'),
                ('peak_meters',0,'without a meter'),
            ):
                with self.subTest(field=field):
                    changed=deepcopy(packet)
                    changed['samples'][2]['reading'][field]=replacement
                    receipt['artifacts']['audio']=write(path,changed)
                    with self.assertRaisesRegex(ValueError,problem):
                        verify_success(receipt,folder)
            changed=deepcopy(packet)
            changed['samples'][2]['ended_ns']=receipt['observed_ns'][1]+1
            receipt['artifacts']['audio']=write(path,changed)
            with self.assertRaisesRegex(ValueError,'outside the observation interval'):
                verify_success(receipt,folder)
            receipt['artifacts']['audio']=write(path,packet)
            probe.write_bytes(b'different tool')
            with self.assertRaisesRegex(ValueError,'Linked audio observation differs'):
                verify_success(receipt,folder)

    def test_startup_audio_replay_brackets_all_owned_phases_and_refuses_unmuted_peak(self):
        from audio_session_observation import STARTUP_FORMAT,STARTUP_SCOPE,audit_startup

        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            probe=folder/AUDIO_PROBE
            probe.write_bytes(b'synthetic startup audio sampler')
            owned=dict(pid=72,creation_filetime=12345)
            launch,observed,work_end,exit_ns=10**9,[2*10**9,3*10**9],3_600_000_000,3_800_000_000
            active=dict.fromkeys(AUDIO_COUNTERS,0) | owned | dict(status='recorded',endpoint_count=1,
                matched_sessions=1,active_sessions=1,known_states=1,volume_states=1,muted_sessions=1,
                active_volume_states=1,muted_active_sessions=1,peak_meters=1,maximum_peak=.125)
            rows=[]
            for tick in range(1_100_000_000,3_600_000_000,200_000_000):
                rows.append(dict(began_ns=tick,ended_ns=tick,reading=active.copy()))
            packet=dict(format=STARTUP_FORMAT,version=1,scope=STARTUP_SCOPE,probe_sha256=digest(probe),identity=owned,
                        origin_ns=launch,stopped_ns=work_end,samples=rows,status='recorded')
            path=folder/'startup-audio.json'
            def check():
                return audit_startup(folder,write(path,packet),owned,digest(probe),launch,observed,work_end,exit_ns)
            self.assertEqual(check()['startup_samples'],5)
            self.assertEqual(check()['field_samples'],5)
            self.assertEqual(check()['post_field_samples'],3)
            rows[3]['reading'].update(muted_sessions=0,muted_active_sessions=0,maximum_peak=0)
            self.assertEqual(check()['active_samples'],13)
            rows[3]['reading']['maximum_peak']=.00001
            with self.assertRaisesRegex(ValueError,'nonzero peak'):
                check()
            rows[3]['reading']=active.copy()
            rows[3]['reading']['unavailable_attributions']=1
            with self.assertRaisesRegex(ValueError,'incomplete'):
                check()
            rows[3]['reading']=active.copy()
            del rows[:4]
            with self.assertRaisesRegex(ValueError,'gap or spacing'):
                check()
            packet.update(status='failed',error=dict(type='TimeoutExpired',message='Audio probe timed out'))
            with self.assertRaisesRegex(ValueError,'Startup audio observer failed with TimeoutExpired'):
                check()
            with self.assertRaisesRegex(ValueError,'Linked startup audio observation differs'):
                audit_startup(folder,'0'*64,owned,digest(probe),launch,observed,work_end,exit_ns)

    def test_startup_audio_rechecks_monotonic_deadline_after_early_wait(self):
        from threading import Event

        from audio_session_observation import STARTUP_INTERVAL_NS, StartupObservation

        now = 10**9
        samples, waits = [], []
        observer = StartupObservation.__new__(StartupObservation)
        observer.probe = Path('synthetic-probe')
        observer.stop_event = Event()
        observer.packet = dict(identity={},origin_ns=now,samples=samples)

        def capture(_probe,_identity):
            if samples:
                observer.stop_event.set()
            return dict(began_ns=now,ended_ns=now,reading=dict.fromkeys(AUDIO_COUNTERS,0))

        def wait(seconds):
            nonlocal now
            waits.append(seconds)
            now += round(seconds*1e9) - (1_000_000 if len(waits)==1 else 0)
            return False

        with (patch('audio_session_observation.sample',side_effect=capture),
              patch('audio_session_observation.time.monotonic_ns',side_effect=lambda: now),
              patch.object(observer.stop_event,'wait',side_effect=wait)):
            observer.record()
        self.assertEqual([row['began_ns'] for row in samples], [10**9,10**9+STARTUP_INTERVAL_NS])
        self.assertEqual(waits,[.2,.001])
        self.assertNotIn('error',observer.packet)

    def test_startup_audio_failure_retains_sample_and_notifies_owned_guard(self):
        from audio_session_observation import StartupObservation

        owned=dict(pid=72,creation_filetime=12345)
        active=dict.fromkeys(AUDIO_COUNTERS,0) | owned | dict(status='recorded',endpoint_count=1,
            matched_sessions=1,active_sessions=1,known_states=1,volume_states=1,active_volume_states=1,
            peak_meters=1,maximum_peak=.125)
        def capture(_probe,_identity):
            tick=time.monotonic_ns()
            return dict(began_ns=tick,ended_ns=tick,reading=active)
        with patch('audio_session_observation.sample',side_effect=capture):
            observer=StartupObservation(Path('synthetic-probe'),'f'*64,owned)
            observer.thread.join(1)
            self.assertFalse(observer.thread.is_alive())
            with self.assertRaisesRegex(RuntimeError,'nonzero peak'):
                observer.guard()
            receipt=observer.finish()
        self.assertEqual(receipt['status'],'failed')
        self.assertEqual(receipt['samples'][0]['reading']['maximum_peak'],.125)

    def test_known_field_audio_uses_five_bounded_samples_from_the_owned_startup_stream(self):
        from threading import Event

        from audio_session_observation import SHARED_LIMITS, StartupObservation, audit, capture

        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            probe=folder/AUDIO_PROBE
            probe.write_bytes(b'synthetic startup audio sampler')
            probe_sha=digest(probe)
            owner=dict(pid=72,creation_filetime=12345)
            identity=dict(owner,path='test.exe',modules=[])
            origin=2_000_000_000
            reading=dict.fromkeys(AUDIO_COUNTERS,0) | owner | dict(status='recorded',maximum_peak=None)
            samples=[dict(began_ns=t,ended_ns=t,reading=reading.copy())
                     for t in range(origin-100_000_000,origin+1_201_000_000,200_000_000)]
            observer=StartupObservation.__new__(StartupObservation)
            observer.probe=probe
            observer.stop_event=Event()
            observer.packet=dict(status='recorded',identity=owner,probe_sha256=probe_sha,samples=samples)
            with (patch('audio_session_observation.time.monotonic_ns',return_value=origin),
                  patch('audio_session_observation.sample',side_effect=AssertionError('second probe launched')),
                  patch('runtime_status.process_identity',return_value=identity)):
                packet=capture(probe,{},identity,probe_sha,lambda: None,startup=observer)
            self.assertEqual(packet['status'],'recorded')
            self.assertEqual(packet['source'],'startup')
            self.assertEqual(packet['limits'],SHARED_LIMITS)
            self.assertEqual(packet['samples'],samples[1:6])
            self.assertEqual(packet['identity_after'],identity)
            startup_hash=write(folder/'startup-audio.json',observer.packet)
            packet_hash=write(folder/'audio.json',packet)
            observed=[origin-100,origin+1_000_000_000]
            self.assertEqual(audit(folder,packet_hash,identity,probe_sha,observed,startup_hash=startup_hash)['samples'],5)
            legacy_hash=write(folder/'audio.json',dict(packet,limits=AUDIO_LIMITS))
            self.assertEqual(audit(folder,legacy_hash,identity,probe_sha,observed,startup_hash=startup_hash)['samples'],5)
            packet_hash=write(folder/'audio.json',packet)
            with self.assertRaisesRegex(ValueError,'Missing linked startup'):
                audit(folder,packet_hash,identity,probe_sha,observed)
            packet['samples']=samples[1:5]+[dict(samples[5],ended_ns=samples[5]['ended_ns']+1)]
            modified=write(folder/'audio.json',packet)
            with self.assertRaisesRegex(ValueError,'differ from the linked startup stream'):
                audit(folder,modified,identity,probe_sha,observed,startup_hash=startup_hash)
            observer.stop_event.set()
            with self.assertRaisesRegex(TimeoutError,'bounded field audio samples'):
                observer.field_samples(origin+700_000_000,lambda: None)

            overdue=[dict(began_ns=origin+120_000_000+i*330_000_000,
                          ended_ns=origin+250_000_000+i*330_000_000,reading=reading.copy())
                     for i in range(5)]
            observer.stop_event.clear()
            observer.packet['samples']=overdue
            with (patch('audio_session_observation.time.monotonic_ns',return_value=origin),
                  patch('audio_session_observation.sample',side_effect=AssertionError('second probe launched')),
                  patch('runtime_status.process_identity',return_value=identity)):
                delayed=capture(probe,{},identity,probe_sha,lambda: None,startup=observer)
            self.assertEqual(delayed['status'],'recorded')
            self.assertEqual(delayed['samples'],overdue)
            self.assertGreater(overdue[-1]['ended_ns']-origin,AUDIO_LIMITS['maximum_elapsed_ms']*1_000_000)
            observed=[origin-100,origin+2_000_000_000]
            startup_hash=write(folder/'startup-audio.json',observer.packet)
            packet_hash=write(folder/'audio.json',delayed)
            self.assertEqual(audit(folder,packet_hash,identity,probe_sha,observed,startup_hash=startup_hash)['samples'],5)


class IsolatedFieldActorQueryTests(unittest.TestCase):
    def test_preflight_freezes_exact_query_bytes_and_refuses_unsupported_projections(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'query.json'
            spec = dict(format='fdkss.actor-export-query', version=1, where={}, expect_count={'min': 1})
            sha = write(path, spec)
            data, evidence = prepare_field_actor_query(select_profile('horizon', 'core-lifecycle'), 'spatial', path)
            self.assertEqual(data, path.read_bytes())
            self.assertEqual(evidence, dict(kind='spatial', sha256=sha))
            for kind in ('spatial', 'metadata'):
                _, kyoto = prepare_field_actor_query(select_profile('kyoto', 'core-lifecycle'), kind, path)
                self.assertEqual(kyoto, dict(kind=kind, sha256=sha))
            _, with_count = prepare_field_actor_query(select_profile('daybreak1', 'core-lifecycle'), 'metadata', path,
                                                       ready_actor_count=1970)
            self.assertEqual(with_count['ready_actor_count'], 1970)
            with self.assertRaisesRegex(ValueError, 'supported inventory size'):
                prepare_field_actor_query(select_profile('daybreak1', 'core-lifecycle'), 'metadata', path,
                                          ready_actor_count=-1)
            for game, kind in (('sky2', 'spatial'), ('horizon', 'records'), ('kyoto', 'records')):
                with self.subTest(game=game, kind=kind), self.assertRaises(ValueError):
                    prepare_field_actor_query(select_profile(game, 'core-lifecycle'), kind, path)

    def test_query_receipts_must_match_both_generations_and_their_phase(self):
        def stamp(second):
            return f'2026-12-08T12:00:{second:02}+00:00'

        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            declaration = dict(kind='spatial', sha256=write(folder/'actor-query-input.json', {}))
            field = dict(scene_name='d6010', state_id=4, atomic=False)
            core = dict(native_clock_samples=[dict(generation=11), dict(generation=12)],
                        field_context=[dict(field=field)] * 4, phases=[], live_actor_query_trials=[])
            for index, (label, phase) in enumerate((('before-reload', 'capture-originals-and-attach'),
                                                       ('after-reload', 'execute-scenario-and-assert'))):
                start = index * 5
                artifact = f'actor-query-{label}.json'
                value = dict(query_sha256=declaration['sha256'], max_records=2, status='condition-met',
                             started_utc=stamp(start + 1), completed_utc=stamp(start + 2))
                sha = write(folder/artifact, value)
                core['phases'].append(dict(name=phase, started_utc=stamp(start), completed_utc=stamp(start + 4),
                                           status='passed'))
                core['live_actor_query_trials'].append(dict(label=label, kind='spatial', artifact=artifact,
                                                           sha256=sha, generation=11 + index, field_after=field))

            def checked(path, **kwargs):
                self.assertTrue(kwargs['require_clean_parent'])
                self.assertEqual(kwargs['parent_path'], folder/'result.json')
                return dict(status='passed', sha256=digest(path))

            with patch('live_actor_query_report.audit', side_effect=checked) as audit:
                self.assertEqual(len(audit_field_actor_queries(folder, core, declaration)), 2)
                self.assertEqual(audit.call_count, 2)
                second = core['live_actor_query_trials'][1]
                second['generation'] = 11
                with self.assertRaisesRegex(ValueError, 'generation differs'):
                    audit_field_actor_queries(folder, core, declaration)
                second['generation'] = 12
                second['field_after'] = dict(field, state_id=3)
                with self.assertRaisesRegex(ValueError, 'query field changed'):
                    audit_field_actor_queries(folder, core, declaration)
                second['field_after'] = field
                second['sha256'] = write(folder/second['artifact'], dict(value, started_utc=stamp(1)))
                with self.assertRaisesRegex(ValueError, 'timing or receipt differs'):
                    audit_field_actor_queries(folder, core, declaration)

    def test_readiness_requires_the_expected_inventory_and_advancing_owner_samples(self):
        label, generation, owner = 'before-reload', 'first', 32
        inventory = dict(actor_count=0, scene_count=1, classes=[], atomic=False)
        samples = [dict(ns=1 + i * 200_000_000, owner=owner, update=i + 1, inventory=inventory) for i in range(3)]
        core = dict(game='daybreak1', actor_query_readiness={label: dict(expected=0, generation=generation,
                                                                        accepted=samples)})
        self.assertEqual(audit_actor_query_readiness(core, label, generation, 0, owner), 0)
        with self.assertRaisesRegex(ValueError, 'inventory or owner'):
            audit_actor_query_readiness(core, label, generation, 0, owner + 1)
        samples[-1]['ns'] -= 1
        with self.assertRaisesRegex(ValueError, 'required interval'):
            audit_actor_query_readiness(core, label, generation, 0, owner)


class IsolatedTitleCoreTests(unittest.TestCase):
    def test_field_cleanup_allows_copied_progress_and_requires_unchanged_originals(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, storage, fixture = (base/name for name in ('original', 'storage', 'fixture'))
            for path in (root, storage, fixture):
                path.mkdir()
            (root/'profile.dat').write_bytes(b'original')
            (fixture/'profile.dat').write_bytes(b'copied')
            isolation = SaveIsolation(root, storage, fixture)
            isolation.activate()

            (root/'profile.dat').write_bytes(b'updated copy')
            evidence = copied_save_evidence(isolation, root, isolation.fixture_before)
            self.assertEqual(evidence['copied_save_changes'], ['profile.dat'])
            self.assertEqual(evidence['protected_profile_sha256'], tree_digest(isolation.before))

            (isolation.original/'profile.dat').write_bytes(b'unexpected change')
            with self.assertRaisesRegex(ValueError, 'Protected original profile bytes changed'):
                copied_save_evidence(isolation, root, isolation.fixture_before)
            (isolation.original/'profile.dat').write_bytes(b'original')
            self.assertTrue(isolation.restore()['originals_restored'])
            self.assertEqual((root/'profile.dat').read_bytes(), b'original')

    def test_title_progress_requires_same_title_scene_and_advancing_phase(self):
        config = plan_core('kyoto')
        self.assertEqual(config['launch_arguments'], [])
        first = dict(scene=dict(kind='path', value='scene/e9999.json', atomic=False),
                     title=dict(stack_position=0, state_id=3, requested_state_id=3, frame_count=80))
        last = deepcopy(first)
        last['title']['frame_count'] += 1
        self.assertTrue(title_advanced(first, last, config))
        self.assertFalse(title_advanced(first, first, config))
        last['title']['requested_state_id'] = 4
        self.assertFalse(title_advanced(first, last, config))
        last['title']['requested_state_id'] = 3
        last['scene']['value'] = 'scene/d0052.json'
        self.assertFalse(title_advanced(first, last, config))
        with self.assertRaisesRegex(ValueError, 'No protected title-only'):
            plan_core('horizon')

    def test_uncertain_reload_prevents_next_mutation(self):
        runner = TitleRunner.__new__(TitleRunner)
        runner.injector = Path('fdkss_inject.exe')
        runner.backend = Mock()
        runner.pending = None
        with patch.object(CoreRunner, 'run_command', side_effect=TimeoutError('reload timed out')) as send:
            with self.assertRaises(TimeoutError):
                runner.run_command([runner.injector, 10, 'fdkss.dll', '--reload'])
            with self.assertRaisesRegex(RuntimeError, 'Previous --reload request is unresolved'):
                runner.run_command([runner.injector, 10, 'fdkss.dll', '--detach'])
        self.assertEqual(send.call_count, 1)
        self.assertTrue(runner.backend.needs_restoration)


if __name__ == '__main__':
    unittest.main()
