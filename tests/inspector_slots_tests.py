"""Saved-slot selection and the Windows Tk inspector, using synthetic exports and a fake console."""
from contextlib import redirect_stdout, redirect_stderr, nullcontext
import copy
import gc
import io
import json
import math
from pathlib import Path
import sys
import tempfile
from threading import Event
import time
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import inspector
import inspect_exported_actor_slot as cli
from export_scene_actor_slots import FORMAT, PROFILES, SCENE_KINDS, SKY_PROFILES, page_count
from inspector_slots import PAGE, SavedSlots, SlotInspector


def example(game='ysx', count=102):
    profile = PROFILES[game]
    root = [dict(class_name='Root', ordinal=1)]
    child = root + [dict(class_name='Other', ordinal=1)]
    scenes = [dict(path=root, parent_index=None, slot_count=3, skipped_slots=2),
              dict(path=child, parent_index=1, slot_count=count - 1, skipped_slots=0)]
    actors = [dict(scene_index=1, direct_slot=3, class_name='Actor', name_hex='4181ff')]
    actors.extend(dict(scene_index=2, direct_slot=i, class_name='Actor', name_hex='4181ff')
                  for i in range(1, count))
    actors[-1]['name_hex'] = b'$x [test]\n"\\'.hex()
    snapshot = dict(actor_count=count, scene_count=2, actors=actors, scenes=scenes, atomic=False)
    identity = dict(pid=7, creation_filetime=11, image_base=40, path='C:/Games/' + profile['executable'],
                    executable_sha256=profile['sha256'], module=dict(name='fdkss.dll', path='C:/Stage/fdkss.dll',
                                                                   base=50, size=60, disk_sha256='a' * 64))
    artifact = dict(format=FORMAT, version=2, game=game, build_sha256=profile['sha256'], snapshot=snapshot,
                    mod='Synthetic', identity=identity, scope='Synthetic direct slots',
                    scene_identity=dict(kind=SCENE_KINDS[game], value='field', atomic=False),
                    transfer=dict(mode='direct-slot-pages', page_size=64, sweeps=2, pages=2 * page_count(snapshot)))
    if game not in SKY_PROFILES:
        artifact.update(version=3, scene_load_sequence=7)
    return artifact


def response(scene='Other'):
    return '["unique",{"class_name":"Actor","scene_class":"' + scene + '","position":[-0,1.5,-7]}]'


class SavedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'slots.json'
        self.save(example())
        self.commands = []
        self.reply = response()
        live = patch.object(cli, 'live', side_effect=self.live)
        self.calls = live.start()
        self.addCleanup(live.stop)

    def save(self, data):
        self.path.write_text(json.dumps(data), encoding='utf8')

    def live(self, pid, mod, profile, *, operation, require_module, expected_identity):
        self.assertTrue(require_module)
        self.assertEqual((pid, mod, expected_identity), (7, 'Synthetic', example(profile['id'])['identity']))

        def query(source):
            self.commands.append(source)
            return self.reply

        return dict(operation(query, profile, timeout=5), identity=expected_identity, game=profile['id'], mod=mod)

    def test_equals_checked_cli_on_each_profile_even_when_source_is_replaced(self):
        self.assertEqual(len(PROFILES), 8)
        for game in PROFILES:
            with self.subTest(game=game):
                self.save(example(game))
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.main([str(self.path), '--record', '4', '--check-slot-count']), 0)
                source = SavedSlots(7, self.path, 4)
                self.path.write_text('{}')
                result = source.read(4)
                self.assertEqual(result, json.loads(output.getvalue()))
                self.assertEqual(self.commands[-2], self.commands[-1])
                self.assertEqual(math.copysign(1, result['values']['position'][0]), -1)
                self.assertIn('local slot=3;', self.commands[-1])
                self.assertIn('local expected_slots=101;', self.commands[-1])
                self.assertIn('local expected_sequence=' + ('nil' if game in SKY_PROFILES else '7') + ';',
                              self.commands[-1])
                self.assertIn('class_name="Other"', self.commands[-1])

    def test_rejects_damaged_guards_and_wrong_records_before_connecting(self):
        for pid, number in [(8, 1), (7, 0), (7, True), (7, 103)]:
            with self.assertRaises(ValueError):
                SavedSlots(pid, self.path, number)
        for edit in (lambda a: a.update(scene_identity=None), lambda a: a.pop('scene_load_sequence'),
                     lambda a: a['identity']['module'].update(size=0), lambda a: a.update(build_sha256='0' * 64),
                     lambda a: a['snapshot']['actors'][-1].update(direct_slot=1),
                     lambda a: a['snapshot']['actors'][-1].update(name_hex='xx'),
                     lambda a: a.update(mod='mod\nother'), lambda a: a.update(scene_load_sequence=True)):
            data = example()
            edit(data)
            self.save(data)
            with self.assertRaises(ValueError):
                SavedSlots(7, self.path, 1)
        data = example()
        data['version'] = 2
        del data['scene_load_sequence']
        self.save(data)
        with self.assertRaisesRegex(ValueError, 'observed Scene load'):
            SavedSlots(7, self.path)
        self.calls.assert_not_called()

    def test_process_and_module_checks_bracket_transfer(self):
        from export_scene_actors import live
        source = SavedSlots(7, self.path)
        identity = source.artifact['identity']
        process = SimpleNamespace(handle=10, base=identity['image_base'], path=identity['path'])
        for change, when in [('creation', 1), ('module', 1), ('module', 2), ('module', 3), ('creation', 3),
                             ('none', 0)]:
            with self.subTest(change=change, when=when):
                count = 0

                def creation(handle, created, *_):
                    nonlocal count
                    count += 1
                    created._obj.value = identity['creation_filetime'] + int(change == 'creation' and count == when)
                    return True

                def attached(*_):
                    module = copy.copy(identity['module'])
                    if count == when and change == 'module':
                        module['disk_sha256'] = 'b' * 64
                    return dict(modules=[module])

                kernel = SimpleNamespace(GetProcessTimes=Mock(side_effect=creation))
                with patch.object(cli, 'live', live), patch('game_live_backend.kernel', kernel), \
                        patch('game_live_backend.ProfileProcess', return_value=nullcontext(process)), \
                        patch('runtime_status.opened_process_identity', side_effect=attached), \
                        patch('console.execute', return_value=response()) as execute:
                    if when:
                        with self.assertRaisesRegex(ValueError, 'process or module'):
                            source.read(4)
                    else:
                        self.assertEqual(source.read(4)['status'], 'unique')
                        self.assertEqual(count, 3)
                    self.assertEqual(execute.call_count, int(when in (0, 3)))

    def test_hash_name_is_searchable(self):
        data = example()
        data['snapshot']['actors'][1]['name_hex'] = b'#Tag'.hex()
        self.save(data)
        source = SavedSlots(7, self.path)
        self.assertEqual(source.matches('#tag'), [2])
        self.assertEqual(source.matches('#'), [2])
        self.assertEqual(source.matches('#1'), [1])

    def test_no_ambiguous_json_or_mixed_reply(self):
        source = SavedSlots(7, self.path)
        for self.reply in (response().replace('"position":', '"position":[1,2,3],"position":'),
                           response('Root'), response().replace('1.5', 'Infinity'),
                           '["missing",{}]', '["absent",{}]', '["unique",null]'):
            with self.assertRaises(ValueError):
                source.read(4)

    def test_conflicting_modes_never_start_a_client(self):
        slots = ['--slots', str(self.path)]
        for flags in (['--record', '2'], slots + ['--mod', 'x'], slots + ['--panel', 'ysx'],
                      slots + ['--record', '1', '--record', '2'], slots + slots, slots + ['--smoke-test'],
                      slots + ['--record', '1', '--smoke-test', '--battle-smoke-test']):
            with patch.object(sys, 'argv', ['inspector.py', '7', *flags]), patch.object(inspector, 'Client') as client, \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stopped:
                inspector.main()
            self.assertEqual(stopped.exception.code, 2)
            client.assert_not_called()
        self.calls.assert_not_called()


class WindowTests(unittest.TestCase):
    setUp = SavedTests.setUp
    live = SavedTests.live
    save = SavedTests.save

    def window(self, number=4):
        root = tk.Tk()
        root.withdraw()
        app = SlotInspector(root, SavedSlots(7, self.path, number))
        root.update()
        self.addCleanup(self.cleanup_window, app)
        return app

    def cleanup_window(self, app):
        if not app.closed:
            app.close()
            self.wait(app)
        gc.collect()

    def wait(self, app):
        deadline = time.monotonic() + 5
        while app.pending is not None or (app.closing and not app.closed):
            self.assertLess(time.monotonic(), deadline)
            app.root.update()
            time.sleep(0.005)

    def blank(self, app):
        self.assertTrue(all(value.get() == '' for value in app.fields.values()))

    def test_paging_filter_by_ordinal_and_selection(self):
        app = self.window(PAGE + 2)
        self.assertEqual(app.selected(), 102)
        self.assertEqual(app.rows.item('102', 'values')[3], repr(b'$x [test]\n"\\'))
        app.previous.invoke()
        self.assertIsNone(app.selected())
        self.assertEqual(len(app.rows.get_children()), PAGE)
        app.search.set('#4')
        self.assertEqual(app.rows.get_children(), ('4',))
        app.select(4)
        app.root.update()
        app.inspect.invoke()
        self.wait(app)
        self.assertEqual(app.fields['Position'].get(), 'X = -0.0    Y = 1.5    Z = -7')
        self.assertEqual(app.fields['Scene class'].get(), 'Other')
        app.search.set('a\\x81')
        self.blank(app)
        self.assertEqual(len(app.matches), 101)
        self.assertEqual(app.rows.item('1', 'values')[1:3], ('1', '3'))
        self.assertEqual(app.rows.item('4', 'values')[1:3], ('2', '3'))
        app.select(1)
        app.root.update()
        self.reply = response('Root')
        app.read()
        self.wait(app)
        self.assertEqual(app.fields['Scene class'].get(), 'Root')
        self.assertEqual(app.result['source_ordinal'], 1)
        app.search.set('no results')
        self.blank(app)
        self.assertTrue(app.inspect.instate(['disabled']))

    def test_keyboard_start_same_row_and_delayed_display(self):
        from datetime import datetime
        app = self.window(None)
        for key, ordinal in [('Down', 1), ('Up', PAGE), ('Return', 1)]:
            app.page(0)
            app._navigate(SimpleNamespace(keysym=key))
            app.root.update()
            self.assertEqual(app.selected(), ordinal)
            self.calls.assert_not_called()
        app.search.set('#4')
        app._navigate(SimpleNamespace(keysym='Down'))
        app.root.update()
        self.assertEqual(app.selected(), 4)
        with patch('inspector_slots.datetime') as clock:
            clock.now.return_value = datetime(2000, 1, 1, 10, 15, 0)
            app._navigate(SimpleNamespace(keysym='Return'))
            app.pending[-1].result(timeout=3)
            clock.now.return_value = datetime(2000, 1, 1, 10, 17, 0)
            app.select(4)
            self.wait(app)
            self.assertIn('10:15:00', app.status.get())
            app.select(4)
            app.root.update()
            self.assertEqual(app.fields['Actor class'].get(), 'Actor')
            self.calls.assert_called_once()
        app.page(0)
        self.blank(app)

    def test_missing_absent_and_departures(self):
        for state in ('missing', 'absent', 'scene-unavailable', 'scene-changed', 'slot-count-changed', 'bad reply'):
            with self.subTest(state=state):
                app = self.window()
                self.reply = response()
                app.read()
                self.wait(app)
                self.assertTrue(app.fields['Actor class'].get())
                self.reply = json.dumps([state, None])
                app.read()
                self.blank(app)
                self.wait(app)
                self.blank(app)
                if state in ('missing', 'absent'):
                    self.assertEqual(app.result['status'], state)
                    self.assertFalse(app.retired)
                else:
                    self.assertTrue(app.retired)
                    before = len(self.commands)
                    app.select(2)
                    app.root.update()
                    app.read()
                    self.assertEqual(len(self.commands), before)
                app.close()

    def test_mouse_selection_before_queued_notifications(self):
        app = self.window()
        # A withdrawn tree has no cell geometry. Give its class binding a deterministic
        # row hit while retaining Tk's real event queue, selection and binding order.
        rows = app.rows
        clicks = tk.Frame(app.root)
        clicks.bind('<Button-1>', lambda e: rows.selection_set(str(e.y // 20)))
        tags = list(rows.bindtags())
        tags[tags.index('Treeview')] = str(clicks)
        rows.bindtags(tags)

        def click(number, when):
            rows.event_generate('<ButtonPress-1>', x=12, y=20 * number, time=when)
            rows.event_generate('<ButtonRelease-1>', x=12, y=20 * number, time=when + 10)

        app.read()
        click(5, 1000)
        click(4, 2000)
        self.wait(app)
        self.assertIsNone(app.result)
        self.blank(app)
        with patch.object(rows, 'identify_row', return_value='5'):
            click(5, 3000)
            click(5, 3050)
        self.wait(app)
        self.assertEqual(self.calls.call_count, 2)
        self.assertEqual(app.result['source_ordinal'], 5)

    def test_in_flight_selection_change_and_close(self):
        for case in ('same ordinal again', 'error', 'departure', 'close'):
            with self.subTest(case=case):
                app = self.window()
                started, finish = Event(), Event()
                current = app.source.read

                def slow(number):
                    started.set()
                    if not finish.wait(3):
                        raise RuntimeError('test worker stalled')
                    if case == 'error':
                        raise TimeoutError('no reply')
                    return current(number)

                self.reply = '["scene-changed",null]' if case == 'departure' else response()
                with patch.object(app.source, 'read', side_effect=slow) as requested:
                    try:
                        app.read()
                        self.assertTrue(started.wait(2))
                        for number in (2, 4):
                            app.select(number)
                            app.root.update()
                            app.read()
                        if case == 'close':
                            app.close()
                            self.assertFalse(app.closed)
                    finally:
                        finish.set()
                    self.wait(app)
                    requested.assert_called_once_with(4)
                self.assertIsNone(app.result)
                if case == 'close':
                    self.assertTrue(app.closed)
                else:
                    self.blank(app)
                    self.assertEqual(bool(app.retired), case in ('error', 'departure'))
                    app.close()

    def test_smoke_is_a_single_real_ui_read_and_returns_the_guarded_schema(self):
        for reply, code in [(response(), 0), ('["absent",null]', 1), ('malformed', 1)]:
            self.reply = reply
            self.calls.reset_mock()
            flags = ['inspector.py', '7', '--slots', str(self.path), '--record', '101', '--smoke-test']
            with patch.object(sys, 'argv', flags), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(inspector.main(), code)
            self.calls.assert_called_once()
            if reply != 'malformed':
                actual = json.loads(out.getvalue())
                self.assertEqual(actual['source_ordinal'], 101)
                self.assertTrue(actual['slot_count_guard'])
            else:
                self.assertIn('fresh export', out.getvalue())
            gc.collect()


if __name__ == '__main__':
    unittest.main()
