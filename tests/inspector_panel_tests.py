"""Windows panel client, Tk and generated console commands. No game required."""
import copy
import gc
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import inspector_panel as panel
from inspector_panel_host_tests import fixture

HOST = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 and sys.argv[1].endswith('.exe') else None
GAMES = ('sky1', 'sky2', 'ysx', 'ysxpn', 'daybreak1', 'daybreak2', 'kyoto', 'horizon')
TICKET = 'a' * 32


def response(ticket=TICKET, *, available=True, compact=False):
    control = dict(id='compact', label='Compact', value=compact)
    spec = dict(title='Party', status='Short' if compact else 'Full', available=available, controls=[control])
    return dict(schema=1, mod='Display', instance=1, revision=2 if compact else 1, ticket=ticket, panel=spec)


def identity(game='sky1'):
    return dict(pid=7, creation_filetime=11, image_base=55, path='game.exe',
                sha256=panel.select_profile(game, 'core-lifecycle')['sha256'],
                modules=[dict(path='fdkss.dll', base=99, disk_sha256='b' * 64)])


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        # Finalize Tk cycles on the creating thread, after all executors stop.
        cls.root.destroy()
        del cls.root
        gc.collect()

    def setUp(self):
        self.process = self.enterContext(patch.object(panel, 'process_identity', return_value=identity()))
        self.enterContext(patch.object(panel, 'installed_runtime', return_value='b' * 64))
        self.pipe = self.enterContext(patch.object(panel, 'execute'))
        self.pipe.side_effect = [json.dumps(response()), 'applied']
        self.enterContext(patch.object(panel.secrets, 'token_hex', side_effect=[c * 32 for c in 'abcdef']))
        self.client = panel.PanelClient(7, 'sky1', 'Display')

    def test_shape_and_limits(self):
        data = response()
        rows = data['panel']['controls']
        rows.extend(dict(rows[0], id='item' + str(i)) for i in range(5))
        data['panel']['status'] = '星' * 170
        self.assertEqual(len(panel.parse_view(json.dumps(data), 'Display', TICKET).controls), 6)
        for path, bad in [
            ('schema', True), ('instance', 0), ('revision', 2**63), ('ticket', 'a'), ('mod', 'display'),
            ('instance', 1.0), ('extra', 5), ('panel.status', 'x' * 513), ('panel.status', '星' * 171),
            ('panel.status', 'line\nbreak'), ('panel.title', ''), ('panel.available', 1),
            ('panel.title', '\ufffd'),
            ('panel.controls', []), ('panel.controls', rows + [rows[0]]), ('panel.controls', rows[:1] * 2),
            ('panel.controls', [dict(rows[0], id="x'); error(1)")]),
            ('panel.controls', [dict(rows[0], value=1)]), ('panel.controls', [dict(rows[0], other=True)]),
        ]:
            with self.subTest(field=path), self.assertRaises(ValueError):
                changed = copy.deepcopy(data)
                target = changed['panel'] if '.' in path else changed
                target[path.split('.')[-1]] = bad
                panel.parse_view(json.dumps(changed), 'Display', TICKET)
        for wire in ('[]', '{', '{"schema":1,' + json.dumps(data)[1:], ' ' * 16384 + json.dumps(data)):
            with self.assertRaises(ValueError):
                panel.parse_view(wire, 'Display', TICKET)

    def test_all_profiles_require_pinned_identity(self):
        for game in GAMES:
            self.process.return_value = identity(game)
            self.assertEqual(panel.PanelClient(7, game, 'Peer').identity, identity(game))
        for bad in (dict(modules=[]), dict(modules=identity()['modules'] * 2),
                    dict(modules=[dict(disk_sha256='x')]), dict(sha256='unknown')):
            self.process.return_value = dict(identity(), **bad)
            with self.assertRaises(ValueError):
                panel.PanelClient(7, 'sky1', 'Display')
        for args in ((True, 'sky1', 'Display'), (0, 'sky1', 'Peer'), (7, 'unknown', 'Peer'),
                     (7, 'sky1', 'Peer\nreturn 4'), (7, 'sky1', "a'b")):
            with self.assertRaises(ValueError):
                panel.PanelClient(*args)
        self.pipe.assert_not_called()

    def test_client_separates_settings_and_consumes_each_view_once(self):
        view = self.client.read()
        for bad in ((None, 'compact', True), (copy.copy(view), 'compact', True),
                    (view, 'other', True), (view, 'compact', 1), (view, 'compact', False)):
            with self.assertRaises(ValueError):
                self.client.change(*bad)
        self.assertEqual(self.client.change(view, 'compact', True), 'applied')
        with self.assertRaises(ValueError):
            self.client.change(view, 'compact', True)
        self.assertEqual(self.pipe.call_count, 2)
        self.assertEqual(self.process.call_count, 5)

    def test_pre_and_post_checks_cover_reads_and_writes(self):
        self.process.return_value = dict(identity(), creation_filetime=12)
        with self.assertRaises(RuntimeError):
            self.client.read()
        self.pipe.assert_not_called()
        self.process.side_effect = [identity(), identity(), identity(), dict(identity(), image_base=56)]
        self.pipe.side_effect = [json.dumps(response('b' * 32)), 'applied']
        view = self.client.read()
        with self.assertRaises(RuntimeError):
            self.client.change(view, 'compact', True)
        self.assertTrue(self.client.unconfirmed)
        self.assertEqual(self.pipe.call_count, 2)

    def test_unconfirmed_never_replays_or_unlocks_on_absence(self):
        self.pipe.side_effect = [json.dumps(response()), TimeoutError('reply lost'), 'absent', '{',
                                 json.dumps(response('d' * 32, compact=True))]
        view = self.client.read()
        with self.assertRaises(TimeoutError):
            self.client.change(view, 'compact', True)
        self.assertIsNone(self.client.read())
        with self.assertRaises(ValueError):
            self.client.read()
        self.assertTrue(self.client.unconfirmed)
        with self.assertRaises(ValueError):
            self.client.change(view, 'compact', True)
        observed = self.client.read()
        self.assertFalse(self.client.unconfirmed)
        self.assertTrue(observed.controls[0].value)
        commands = [args[2] for args, _ in self.pipe.call_args_list]
        self.assertEqual(sum('_apply(' in x for x in commands), 1)
        for cmd in commands[2:]:
            self.assertIn(f",'{TICKET}')", cmd)

    def test_unavailable_and_malformed_outcome(self):
        self.pipe.side_effect = [json.dumps(response(available=False)), json.dumps(response('b' * 32)), 'maybe']
        view = self.client.read()
        with self.assertRaises(ValueError):
            self.client.change(view, 'compact', True)
        with self.assertRaises(RuntimeError):
            self.client.change(self.client.read(), 'compact', True)
        self.assertTrue(self.client.unconfirmed)

    @unittest.skipIf(HOST is None, 'supply the built host to check generated requests')
    def test_generated_requests_and_rejected_replacement(self):
        self.pipe.side_effect = [json.dumps(response()), 'applied', json.dumps(response('b' * 32, compact=True))]
        self.client.change(self.client.read(), 'compact', True)
        self.client.read()
        first, change, last = [args[2] for args, _ in self.pipe.call_args_list]
        with tempfile.TemporaryDirectory() as folder:
            mods = Path(folder) / 'Mods'
            fixture(mods, 'Display', ROOT / 'include/fdkss/inspector_panel.lua')
            script = mods / 'Display/Scripts/main.lua'
            script.write_text("if fdk.read_data('fail') then error('rejected replacement') end\n"
                              f"fdk.call=function(n) assert(n=='game.build_sha256'); return '{identity()['sha256']}' end\n"
                              + script.read_text(encoding='utf-8'), encoding='utf-8')
            commands = [f'exec Display {first}', "exec Display assert(fdk.save_new_data('fail','yes'))", 'reload Display',
                        f'exec Display {change}', f'exec Display {change}', f'exec Display {last}',
                        "exec Display assert(changes==1); fdk.call=function() return 'wrong' end",
                        f'exec Display {last}', 'quit']
            run = subprocess.run([str(HOST), str(mods)], input='\n'.join(commands) + '\n', cwd=folder,
                                 capture_output=True, encoding='utf-8', timeout=15)
        self.assertEqual(run.returncode, 0)
        self.assertIn('rejected replacement', run.stdout)
        self.assertIn('reload failed; previous mod retained', run.stderr)
        self.assertIn('Panel target changed', run.stderr)
        lines = run.stdout.splitlines()
        self.assertEqual([v for v in lines if v in ('applied', 'stale')], ['applied', 'stale'])
        self.assertEqual([json.loads(v) for v in lines if v.startswith('{')],
                         [response(), response('b' * 32, compact=True)])

    def window(self, **args):
        root = tk.Toplevel(self.root)
        root.withdraw()
        app = panel.PanelInspector(root, self.client, **args)
        self.addCleanup(app.close)
        self.settle(app)
        return app

    def settle(self, app):
        deadline = time.monotonic() + 4
        while app.future and time.monotonic() < deadline:
            app.root.update()
            time.sleep(0.005)
        self.assertIsNone(app.future)

    def test_hidden_smoke_is_read_only(self):
        app = self.window(smoke=True)
        self.assertTrue(app.closed and app.passed)
        self.assertEqual(app.view.title, 'Party')
        self.assertEqual(self.pipe.call_count, 1)

    def test_controls_focus_and_peer_loss(self):
        self.pipe.side_effect = [json.dumps(response()), 'applied', json.dumps(response('b' * 32, compact=True)),
                                 json.dumps(response('c' * 32, available=False)), 'absent']
        app = self.window()
        button = app.buttons['compact']
        button.invoke()  # hidden
        with patch.object(app, '_visible', return_value=True):
            with patch.object(app.root, 'focus_displayof', return_value=app.reload):
                button.invoke()
            self.assertEqual(self.pipe.call_count, 1)
            with patch.object(app.root, 'focus_displayof', return_value=button):
                button.invoke()
                button.invoke()
        self.settle(app)
        self.assertEqual(self.pipe.call_count, 3)
        self.assertEqual(app.detail.get(), 'Short')
        self.assertEqual(app.buttons['compact']['text'], 'Turn off')
        app.refresh()
        self.settle(app)
        self.assertTrue(app.buttons['compact'].instate(['disabled']))
        app.refresh()
        self.settle(app)
        self.assertFalse(app.buttons)
        self.assertIsNone(app.view)

    def test_clipped_button_cannot_submit_with_keyboard_focus(self):
        app = self.window()
        button = app.buttons['compact']
        app._fit(SimpleNamespace(width=510, height=900))
        self.assertLessEqual(int(app.canvas['height']), 360)
        # A changed status can grow the body while a manually sized frame stays fixed.
        width = app.root.winfo_reqwidth()
        app._fit(SimpleNamespace(width=app.canvas.winfo_reqwidth() + 4, height=900))
        self.assertGreaterEqual(app.root.minsize()[0], width + 4)
        app._press(SimpleNamespace(widget=button))
        app._scroll('moveto', 1)
        self.assertIsNone(app._pressed)
        with patch.object(button, 'winfo_viewable', return_value=True), patch.object(
                app.root, 'focus_displayof', return_value=button), patch.object(
                app.canvas, 'canvasy', return_value=800):
            self.assertFalse(app._visible(button))
            button.invoke()
        self.settle(app)
        self.assertEqual(self.pipe.call_count, 1)

    def test_held_mouse_cannot_adopt_a_fresh_ticket(self):
        updated = response('b' * 32)
        updated['revision'] = 2
        updated['panel']['status'] = 'Another location'
        self.pipe.side_effect = [json.dumps(response()), json.dumps(updated)]
        app = self.window()
        old = app.buttons['compact']
        with patch.object(old, 'winfo_viewable', return_value=True):
            old.event_generate('<ButtonPress-1>')
            self.assertTrue(old.instate(['pressed']))
        app.refresh()
        self.settle(app)
        self.assertEqual(app.view.revision, 2)
        button = app.buttons['compact']
        with patch.object(app, '_visible', return_value=True), patch.object(
                app.root, 'focus_displayof', return_value=button):
            button.event_generate('<Leave>', state=0x100)
            button.event_generate('<Enter>')
            button.event_generate('<Enter>', state=0x100)
            button.event_generate('<ButtonRelease-1>')
        self.settle(app)
        self.assertEqual(self.pipe.call_count, 2)
        self.assertEqual(app.detail.get(), 'Another location')

    def test_lost_reply_pauses_refresh_and_clears_controls(self):
        missing = response('b' * 32, compact=True)
        missing['panel']['controls'][0].update(id='night', label='Night')
        unavailable = response('c' * 32, compact=True, available=False)
        replacement = dict(response('d' * 32, compact=True), instance=2)
        self.pipe.side_effect = [json.dumps(response()), TimeoutError('lost'), json.dumps(missing),
                                 json.dumps(unavailable), json.dumps(replacement),
                                 json.dumps(response('e' * 32, compact=True))]
        app = self.window()
        button = app.buttons['compact']
        with patch.object(app, '_visible', return_value=True), patch.object(
                app.root, 'focus_displayof', return_value=button):
            button.invoke()
        self.settle(app)
        self.assertIsNone(app.timer)
        self.assertFalse(app.buttons)
        self.assertIn('unconfirmed', app.status.get())
        for reason, name in [('missing', 'night'), ('unavailable', 'compact'), ('replacement', 'compact')]:
            with self.subTest(reason=reason):
                app.refresh()
                self.settle(app)
                self.assertTrue(app.client.unconfirmed)
                self.assertIn('unconfirmed', app.status.get())
                self.assertIn('compact', app.status.get())
                self.assertIsNone(app.timer)
                self.assertTrue(app.buttons[name].instate(['disabled']))
                with self.assertRaises(ValueError):
                    app.client.change(app.view, name, False)
        app.refresh()
        self.settle(app)
        self.assertFalse(app.client.unconfirmed)
        self.assertTrue(app.buttons['compact'].instate(['!disabled']))
        self.assertEqual(app.detail.get(), 'Short')
        self.assertEqual(self.pipe.call_count, 6)
        self.assertEqual(sum('_apply(' in args[2] for args, _ in self.pipe.call_args_list), 1)


if __name__ == '__main__':
    unittest.main()
