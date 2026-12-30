"""Mod-authored status and settings for the Windows inspector."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import re
import secrets
import threading
import tkinter as tk
from tkinter import ttk

from console import execute
from run_game_tests import select_profile
from runtime_status import process_identity


@dataclass(frozen=True)
class Toggle:
    id: str
    label: str
    value: bool


@dataclass(frozen=True)
class View:
    instance: int
    revision: int
    ticket: str
    title: str
    status: str
    available: bool
    controls: tuple[Toggle, ...]


@dataclass(frozen=True)
class PendingChange:
    instance: int
    revision: int
    setting: str
    desired: bool

    def resolved_by(self, view):
        # _view retires the ticket before copying the current setting. A
        # replacement owner or a disabled control cannot attest to its value.
        return (view.instance == self.instance and view.available and any(
            item.id == self.setting and (view.revision > self.revision or
                                         view.revision == self.revision and item.value != self.desired)
            for item in view.controls))


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate panel field')
    return result


def _fields(value, *expected):
    if type(value) is not dict or set(value) != set(expected):
        raise ValueError('Unexpected panel fields')


def _text(value, limit):
    if (type(value) is not str or not 1 <= len(value.encode('utf-8')) <= limit
            or '\ufffd' in value or re.search(r'[\x00-\x1f\x7f]', value)):
        raise ValueError('Invalid panel text')
    return value


def parse_view(raw, mod, ticket):
    if not isinstance(raw, str) or len(raw.encode('utf-8')) > 16383:
        raise ValueError('Invalid panel response')
    data = json.loads(raw, object_pairs_hook=_object)
    _fields(data, 'schema', 'mod', 'instance', 'revision', 'ticket', 'panel')
    if (type(data['schema']) is not int or data['schema'] != 1 or data['mod'] != mod
            or data['ticket'] != ticket or not re.fullmatch('[0-9a-f]{32}', ticket)):
        raise ValueError('Panel protocol or provider mismatch')
    for name in ('instance', 'revision'):
        if type(data[name]) is not int or not 1 <= data[name] < 2**63:
            raise ValueError('Invalid panel identity')
    spec = data['panel']
    _fields(spec, 'title', 'status', 'available', 'controls')
    items = spec['controls']
    if type(spec['available']) is not bool or type(items) is not list or not 1 <= len(items) <= 6:
        raise ValueError('Invalid panel controls')
    toggles = []
    for item in items:
        _fields(item, 'id', 'label', 'value')
        name = _text(item['id'], 32)
        if (not re.fullmatch('[a-zA-Z][a-zA-Z0-9_-]*', name) or type(item['value']) is not bool
                or any(t.id == name for t in toggles)):
            raise ValueError('Invalid or duplicate panel setting')
        toggles.append(Toggle(name, _text(item['label'], 96), item['value']))
    return View(data['instance'], data['revision'], ticket, _text(spec['title'], 96),
                _text(spec['status'], 512), spec['available'], tuple(toggles))


def installed_runtime():
    return hashlib.sha256((Path(__file__).resolve().parents[1] / 'bin/fdkss.dll').read_bytes()).hexdigest()


class PanelClient:
    """Serialize the console, including the check and retirement of the last ticket."""

    def __init__(self, pid, game, mod):
        if (type(pid) is not int or not 0 < pid <= 0xffffffff or not isinstance(mod, str)
                or not re.fullmatch('[a-zA-Z0-9_-]{1,255}', mod)):
            raise ValueError('Use a positive PID and the exact mod folder name')
        self.game, self.pid, self.mod = game, pid, mod
        self.profile = select_profile(game, 'core-lifecycle')
        if not re.fullmatch('[0-9a-f]{64}', self.profile['sha256']) or self.profile['id'] != game:
            raise ValueError('Invalid game profile')
        self.identity = process_identity(pid, self.profile)
        modules = self.identity['modules']
        if (self.identity['sha256'] != self.profile['sha256'] or len(modules) != 1
                or modules[0]['disk_sha256'] != installed_runtime()):
            raise ValueError('Load the FDKss DLL from this package on the selected build')
        self._lock = threading.Lock()
        self._current = None
        self._previous = None
        self.pending = None

    @property
    def unconfirmed(self):
        return self.pending is not None

    def _check(self):
        if process_identity(self.pid, self.profile) != self.identity:
            raise RuntimeError('Game or module changed. Reopen the inspector.')

    def _exchange(self, call):
        # Only validated ASCII identifiers, digests, tickets, integers and
        # booleans enter Lua. A mod's title and status are display data.
        source = (
            f"assert(fdk.mod_name=='{self.mod}' and fdk.call('game.build_sha256')=='{self.profile['sha256']}',"
            "'Panel target changed') "
            "local p=package.loaded.inspector_panel "
            "if type(p)~='table' then return 'absent' end "
            f"return p.{call}"
        )
        self._check()
        try:
            return execute(self.pid, self.mod, source, timeout=3000)
        finally:
            self._check()

    def read(self):
        with self._lock:
            self._current = None
            ticket = secrets.token_hex(16)
            previous = f"'{self._previous}'" if self._previous else 'nil'
            response = self._exchange(f"_view('{ticket}',{previous})")
            if response == 'absent':
                return None
            view = parse_view(response, self.mod, ticket)
            self._previous = ticket
            self._current = view
            if self.pending and self.pending.resolved_by(view):
                self.pending = None
            return view

    def change(self, view, setting, desired):
        with self._lock:
            if (self.unconfirmed or view is None or self._current is not view or not view.available
                    or type(desired) is not bool or type(setting) is not str or not any(
                        t.id == setting and t.value != desired for t in view.controls)):
                raise ValueError('Settings changed or unavailable. Refresh the panel.')
            self._current = None
            self.pending = PendingChange(view.instance, view.revision, setting, desired)
            result = self._exchange(
                f"_apply('{view.ticket}',{view.instance},{view.revision},'{setting}',{str(desired).lower()})")
            if result not in ('applied', 'stale', 'declined'):
                raise RuntimeError('Provider did not confirm the change')
            self.pending = None
            return result


class PanelInspector:
    """Run one exchange at a time. Only the Tk thread touches the window."""

    def __init__(self, root, client, *, smoke=False):
        self.root, self.client, self.smoke = root, client, smoke
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = self.timer = self.view = None
        self._notice = ''
        self._pressed = None
        self.closing = self.closed = self.passed = False
        self.buttons = {}
        self.follow = tk.BooleanVar(root, value=not smoke)
        self.title = tk.StringVar(root, value='Reading panel…')
        self.detail = tk.StringVar(root)
        self.status = tk.StringVar(root)
        self.source = tk.StringVar(root)
        root.title(f'FDKss Inspector — {client.game} — PID {client.pid}')
        root.protocol('WM_DELETE_WINDOW', self.close)
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill='both', expand=True)
        # A horizontal crop would disable every setting in the right column.
        frame.bind('<Configure>', lambda event: root.minsize(frame.winfo_reqwidth(), root.minsize()[1]))
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        ttk.Label(frame, text=client.mod, wraplength=410).grid(row=0, column=0, sticky='w')
        self.reload = ttk.Button(frame, text='Refresh', command=self.refresh)
        self.reload.grid(row=0, column=1, sticky='e')

        # Keep warnings and Refresh outside the mod-supplied content.
        viewport = ttk.Frame(frame)
        viewport.grid(row=1, column=0, columnspan=2, sticky='nsew')
        self.canvas = tk.Canvas(viewport, width=510, height=100, borderwidth=0,
                                highlightthickness=0, takefocus=False, yscrollincrement=1,
                                background=ttk.Style(root).lookup('TFrame', 'background') or root['background'])
        bar = ttk.Scrollbar(viewport, orient='vertical', command=self._scroll, takefocus=False)
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        self.canvas.pack(side='left', fill='both', expand=True)
        body = ttk.Frame(self.canvas)
        self.canvas.create_window(0, 0, window=body, anchor='nw')
        body.columnconfigure(0, minsize=510)
        body.bind('<Configure>', self._fit)
        root.bind('<MouseWheel>', self._wheel, add='+')
        ttk.Label(body, textvariable=self.title, font='TkHeadingFont', wraplength=510).grid(
            row=0, column=0, sticky='w', pady=(14, 4))
        ttk.Label(body, textvariable=self.detail, wraplength=510).grid(row=1, column=0, sticky='w')
        self.options = ttk.Frame(body)
        self.options.grid(row=2, column=0, sticky='ew', pady=12)
        self.options.columnconfigure(0, weight=1)
        ttk.Separator(frame).grid(row=4, column=0, columnspan=2, sticky='ew')
        ttk.Label(frame, textvariable=self.status, wraplength=510, width=64).grid(
            row=5, column=0, columnspan=2, sticky='ew', pady=(10, 6))
        ttk.Label(frame, textvariable=self.source).grid(row=6, column=0, sticky='w')
        ttk.Checkbutton(frame, text='Auto-refresh', variable=self.follow, command=self.schedule).grid(
            row=6, column=1, sticky='e')
        self.refresh()

    def _fit(self, event):
        height = min(event.height, 360, self.root.winfo_screenheight() // 2)
        # Refresh can widen a wrapped label without resizing the outer frame.
        extra = event.width - self.canvas.winfo_reqwidth()
        if extra > 0:
            self.root.minsize(self.root.winfo_reqwidth() + extra, self.root.minsize()[1])
        self.canvas.configure(scrollregion=(0, 0, event.width, event.height), width=event.width, height=height)

    def _scroll(self, *args):
        if self._pressed:
            self._pressed.state(['!pressed'])
            self._pressed = None
        self.canvas.yview(*args)

    def _wheel(self, event):
        focus = self.root.focus_displayof()
        if focus and focus.winfo_toplevel() is self.root:
            self._scroll('scroll', -int(event.delta / 3), 'units')

    def _reveal(self, event):
        button = event.widget
        row = int(button.grid_info()['row'])
        _, y, _, row_height = self.options.grid_bbox(0, row, 2, row)
        top = self.options.winfo_y() + y
        bottom = top + row_height
        start = self.canvas.canvasy(0)
        height = self.canvas.winfo_height()
        if top < start or bottom > start + height:
            offset = top if top < start else bottom - height
            self._scroll('moveto', offset / self.options.master.winfo_height())

    def _visible(self, button):
        # A child clipped by the canvas can still be mapped and hold focus.
        x = self.options.winfo_x() + button.winfo_x()
        y = self.options.winfo_y() + button.winfo_y() - self.canvas.canvasy(0)
        return (button.winfo_viewable() and 0 <= x and x + button.winfo_width() <= self.canvas.winfo_width()
                and 0 <= y and y + button.winfo_height() <= self.canvas.winfo_height())

    def schedule(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if not self.closing and not self.future and self.follow.get():
            self.timer = self.root.after(2500, self.refresh)

    def refresh(self):
        if not self.future and not self.closing:
            self._start('Checking current status…', self.client.read)

    def _press(self, event):
        if not self.future and not self.closing and event.widget.instate(['!disabled']):
            self._pressed = event.widget

    def _release(self, event):
        # Tk can set 'pressed' again on a drag back into a refreshed button.
        # Only a press that began on this view may trigger the class binding.
        button, self._pressed = self._pressed, None
        if event.widget is not button:
            event.widget.state(['!pressed'])
            return 'break'

    def _cancel_press(self, event):
        if event.widget is self._pressed:
            self._pressed = None
            event.widget.state(['!pressed'])

    def _toggle(self, item):
        button = self.buttons.get(item.id)
        if (self.closing or self.future or self.smoke or not button or not self.view
                or self.client.unconfirmed or not self.view.available or not self._visible(button)
                or self.root.focus_displayof() is not button):
            return
        self._start('Waiting for the mod…', self.client.change, self.view, item.id, not item.value)

    def _start(self, message, function, *args):
        self._pressed = None
        self.reload.state(['disabled'])
        for button in self.buttons.values():
            button.state(['disabled', '!pressed'])
        self.status.set(message)
        self.future = self.pool.submit(function, *args)
        self.schedule()
        self.root.after(25, self._finish)

    def _finish(self):
        if not self.future.done():
            self.root.after(25, self._finish)
            return
        job, self.future = self.future, None
        try:
            result = job.result()
            if isinstance(result, str):
                feedback = {'applied': 'Setting applied.', 'declined': 'Mod declined the change.',
                            'stale': 'View expired. No change applied.'}
                self._notice = feedback[result]
                self._start(self._notice + ' Reading current status…', self.client.read)
                return
            self._render(result)
            self.passed = result is not None
            summary = ('Panel not published.' if result is None else
                       'Current settings.' if result.available else 'Context unavailable. Changes disabled.')
        except Exception as error:
            self.follow.set(False)
            self._render(None)
            summary = f'Cannot read current settings. {str(error)[:280]}'
        if self.client.unconfirmed:
            self.follow.set(False)
            pending = self.client.pending
            summary = (f'Change unconfirmed. Refresh to check {pending.setting} on instance {pending.instance}. '
                       'Verify any saved preference before changing it again. ' + summary)
        self.status.set((self._notice + ' ' + summary).strip())
        self._notice = ''
        self.reload.state(['!disabled'])
        if self.smoke or self.closing:
            self.close()
        else:
            self.schedule()

    def _render(self, view):
        # Keep keyboard focus for identical controls. Never rebind a button
        # that was pressed for a previous owner or a different setting.
        same = (view and self.view and view.instance == self.view.instance
                and view.controls == self.view.controls)
        self.view = view
        if not same:
            for widget in self.options.winfo_children():
                widget.destroy()
            self.buttons.clear()
        self.title.set(view.title if view else 'No current panel')
        self.detail.set(view.status if view else '')
        self.source.set(f'Instance {view.instance}  ·  Revision {view.revision}' if view else '')
        if not view:
            return
        for i, item in enumerate(view.controls):
            if not same:
                ttk.Label(self.options, text=item.label, wraplength=320).grid(row=i, column=0, sticky='w')
                ttk.Label(self.options, text='On' if item.value else 'Off').grid(row=i, column=1, padx=12)
                button = ttk.Button(self.options, text='Turn off' if item.value else 'Turn on',
                                    command=lambda choice=item: self._toggle(choice))
                button.bind('<ButtonPress-1>', self._press)
                button.bind('<ButtonRelease-1>', self._release)
                button.bind('<FocusOut>', self._cancel_press)
                button.bind('<FocusIn>', self._reveal)
                button.grid(row=i, column=2, sticky='e', pady=3)
                self.buttons[item.id] = button
            enabled = view.available and not self.smoke and not self.client.unconfirmed
            self.buttons[item.id].state(['!disabled' if enabled else 'disabled'])

    def close(self):
        if self.closed:
            return
        self.closing = True
        self.schedule()
        if self.future:
            self.status.set('Waiting for the current request before closing…')
            return
        self.pool.shutdown(wait=True)
        self.closed = True
        self.root.destroy()


def open_panel(pid, game, mod, smoke):
    client = PanelClient(pid, game, mod)
    root = tk.Tk()
    if smoke:
        root.withdraw()
    app = PanelInspector(root, client, smoke=smoke)
    root.mainloop()
    if smoke and app.passed:
        snapshot = asdict(app.view)
        del snapshot['ticket']
        print(json.dumps(dict(format='fdkss.inspector-panel', game=game, mod=mod, snapshot=snapshot)))
    if (smoke and not app.passed) or client.unconfirmed:
        print(app.status.get())
        return 1
    return 0
