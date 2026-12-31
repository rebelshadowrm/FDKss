"""Browse one saved direct-slot export. Live reads use the same guards as the slot CLI."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import tkinter as tk
from tkinter import ttk

from export_scene_actor_slots import SKY_PROFILES, integer, require
from inspect_exported_actor_slot import inspect_records, load_slots

PAGE = 100
DEPARTURES = {
    'scene-changed': 'Scene or observed load changed.',
    'scene-unavailable': 'Scene unavailable.',
    'slot-count-changed': 'Scene slot count changed.',
}


class SavedSlots:
    """The selected row always addresses the same validated bytes, even if the file is replaced."""

    def __init__(self, pid, path, record=None):
        self.artifact, self.digest = load_slots(path)
        self.game = self.artifact['game']
        require(pid == self.artifact['identity']['pid'], 'Use the PID recorded in the export')
        require(self.game in SKY_PROFILES or self.artifact['version'] == 3,
                'This build needs a fresh export with an observed Scene load sequence')
        self.actors = self.artifact['snapshot']['actors']
        require(self.actors, 'The export has no saved Actor records')
        if record is not None:
            require(integer(record, 1, len(self.actors)), 'Record ordinal is outside this export')
        self.initial = record
        # Show the actual stored bytes. Never guess a game encoding or discard an empty name.
        self.names = [repr(bytes.fromhex(row['name_hex'])) for row in self.actors]

    def matches(self, term):
        term = term.strip().casefold()
        if term.startswith('#') and term[1:].isascii() and term[1:].isdigit():
            return [i for i in range(1, len(self.actors) + 1) if term == f'#{i}']
        return [i for i, row in enumerate(self.actors, 1)
                if term in self.names[i - 1].casefold() or term in row['class_name'].casefold()]

    def read(self, ordinal):
        result = inspect_records(self.artifact, (ordinal,), check_slot_count=True)
        require(result['source_ordinal'] == ordinal and result['identity'] == self.artifact['identity']
                and result['game'] == self.game and result['mod'] == self.artifact['mod'],
                'The reply belongs to a different selection')
        return dict(result, artifact_sha256=self.digest, format='fdkss.actor-slot-inspection', version=1)


def _sample(source, number):
    result = source.read(number)
    return result, datetime.now()


class SlotInspector:
    """One outstanding operation at most. Only the Tk thread owns selection and presentation."""

    def __init__(self, root, source, *, smoke=False):
        self.root, self.source, self.smoke = root, source, smoke
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.pending = None
        self.generation = 0
        self.selection = None
        self.result = None
        self.retired = ''
        self.closing = False
        self.closed = False
        root.title('FDKss  |  Saved Actor slots')
        root.minsize(720, 520)
        root.protocol('WM_DELETE_WINDOW', self.close)
        frame = ttk.Frame(root, padding=14)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)
        data = source.artifact
        label = (f"{source.game}    PID {data['identity']['pid']}    {ascii(data['mod'])}    "
                 f"Scene {data['scene_identity']['value']}    Export SHA-256 {source.digest[:16]}...")
        ttk.Label(frame, text=label, font='TkHeadingFont', wraplength=680).grid(sticky='w')
        bar = ttk.Frame(frame)
        bar.grid(sticky='ew', pady=9)
        bar.columnconfigure(1, weight=1)
        ttk.Label(bar, text='Name, class or #record').grid(row=0, column=0)
        self.search = tk.StringVar(root)
        self.filter = ttk.Entry(bar, textvariable=self.search)
        self.filter.grid(row=0, column=1, sticky='ew', padx=8)
        self.count = tk.StringVar(root)
        ttk.Label(bar, textvariable=self.count).grid(row=0, column=2, padx=6)
        self.previous = ttk.Button(bar, text='Previous', command=lambda: self.page(self.offset - PAGE))
        self.previous.grid(row=0, column=3, padx=4)
        self.next = ttk.Button(bar, text='Next', command=lambda: self.page(self.offset + PAGE))
        self.next.grid(row=0, column=4)

        table = ttk.Frame(frame)
        table.grid(sticky='nsew')
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        columns = ('Record', 'Scene', 'Slot', 'Saved name bytes', 'Saved Actor class')
        self.rows = ttk.Treeview(table, columns=columns, show='headings', selectmode='browse', height=11)
        for i, (name, width) in enumerate(zip(columns, (76, 68, 64, 240, 324))):
            self.rows.heading(name, text=name, anchor='w')
            self.rows.column(name, width=width, stretch=i >= 3, minwidth=width if i < 3 else 180)
        self.rows.grid(row=0, column=0, sticky='nsew')
        vertical = ttk.Scrollbar(table, orient='vertical', command=self.rows.yview)
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal = ttk.Scrollbar(table, orient='horizontal', command=self.rows.xview)
        horizontal.grid(row=1, column=0, sticky='ew')
        self.rows.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)

        actions = ttk.Frame(frame)
        actions.grid(sticky='ew', pady=9)
        self.inspect = ttk.Button(actions, text='Read current slot', command=self.read)
        self.inspect.pack(side='left')
        self.status = tk.StringVar(root)
        ttk.Label(actions, textvariable=self.status, wraplength=510).pack(side='left', padx=10)
        box = ttk.LabelFrame(frame, text='Last checked copy', padding=8)
        box.grid(sticky='ew')
        box.columnconfigure(1, weight=1)
        self.fields = {}
        for i, key in enumerate(('Actor class', 'Scene class', 'Position')):
            self.fields[key] = tk.StringVar(root)
            ttk.Label(box, text=key).grid(row=i, column=0, padx=(0, 12), sticky='w')
            ttk.Entry(box, state='readonly', textvariable=self.fields[key]).grid(row=i, column=1, sticky='ew')
        warning = ('A match can be a replacement. Reads are separate snapshots. '
                   'After leaving the Scene, close this window and make a new export.')
        if source.game in SKY_PROFILES:
            warning += ' A return to the same map can go undetected.'
        ttk.Label(frame, text=warning, wraplength=670).grid(sticky='w', pady=(8, 0))

        self.rows.bind('<<TreeviewSelect>>', self._changed)
        # Tk can queue multiple selection notifications before delivering any.
        # Observe each input immediately after the Treeview class updates the row.
        widget, controls, *rest = self.rows.bindtags()
        self.rows.bindtags((widget, controls, str(table), *rest))
        for event in ('<Button-1>', '<KeyPress>', '<<ToggleSelection>>'):
            table.bind(event, self._changed)
        for key in ('<Down>', '<Up>', '<Return>'):
            self.rows.bind(key, self._navigate)
        self.rows.bind('<Double-1>', self._activate)
        self.search.trace_add('write', self._filter)
        self.matches = source.matches('')
        self.page(((source.initial or 1) - 1) // PAGE * PAGE)
        if source.initial:
            self.select(source.initial)
        if smoke:
            root.after_idle(self.read)

    def select(self, ordinal):
        item = str(ordinal)
        self.rows.selection_set(item)
        self.rows.focus(item)
        self.rows.see(item)
        self._changed()

    def _navigate(self, event):
        if not self.selected():
            children = self.rows.get_children()
            if children:
                self.select(int(children[-1 if event.keysym == 'Up' else 0]))
            return 'break'
        if event.keysym == 'Return':
            self.read()
            return 'break'

    def selected(self):
        items = self.rows.selection()
        return int(items[0]) if len(items) == 1 else None

    def _filter(self, *_):
        self.matches = self.source.matches(self.search.get())
        self.page(0)

    def page(self, offset):
        self.offset = offset
        self.rows.delete(*self.rows.get_children())
        page = self.matches[offset:offset + PAGE]
        self.count.set(f'{offset + 1}-{offset + len(page)} of {len(self.matches)}' if page else 'No matches')
        self.previous.state(['!disabled' if offset else 'disabled'])
        self.next.state(['!disabled' if offset + PAGE < len(self.matches) else 'disabled'])
        for number in page:
            row = self.source.actors[number - 1]
            self.rows.insert('', 'end', iid=str(number), values=(
                number, row['scene_index'], row['direct_slot'], self.source.names[number - 1], row['class_name']))
        self._changed(reset=True)

    def _clear(self):
        self.result = None
        for field in self.fields.values():
            field.set('')

    def _changed(self, event=None, *, reset=False):
        number = self.selected()
        if not reset and number == self.selection:
            return
        self.selection = number
        self.generation += 1
        self._clear()
        self._ready()

    def _ready(self):
        number = self.selected()
        enabled = number and not (self.pending or self.retired or self.closing)
        self.inspect.state(['!disabled' if enabled else 'disabled'])
        if self.closing:
            self.status.set('Waiting for the current read before closing.')
        elif self.retired:
            self.status.set(self.retired)
        elif self.pending:
            self.status.set(f'Reading record {self.pending[0]}...')
        elif not number:
            self.status.set('Select a row or press Down in the table to begin.')
        else:
            self.status.set(f'Record {number} selected. Press Enter in the table to read.')

    def _activate(self, event):
        if self.rows.identify_row(event.y) in self.rows.selection():
            self.read()

    def read(self, event=None):
        number = self.selected()
        if self.closing or self.pending or self.retired or not number:
            return
        self._changed()
        self._clear()
        self.pending = (number, self.generation, self.pool.submit(_sample, self.source, number))
        self._ready()
        self.root.after(20, self._finish)

    def _finish(self):
        number, generation, future = self.pending
        if not future.done():
            self.root.after(20, self._finish)
            return
        self.pending = None
        if self.closing:
            self.close()
            return
        # A lost guard invalidates the entire export, even after the user selected another row.
        try:
            copy, completed = future.result()
            problem = DEPARTURES.get(copy['status'])
        except Exception:
            problem = 'Read failed. Check the process, module and mod.'
        if problem:
            self.retired = problem + ' Open a fresh export.'
        self._ready()
        if not self.retired and generation == self.generation and number == self.selected():
            self.result = copy
            if copy['status'] == 'unique':
                values = copy['values']
                self.fields['Actor class'].set(values['class_name'])
                self.fields['Scene class'].set(values['scene_class'])
                self.fields['Position'].set('    '.join(f'{axis} = {value!r}'
                                                       for axis, value in zip('XYZ', values['position'])))
                self.status.set(f'Record {number} matched at {completed:%H:%M:%S}. Read again to refresh.')
            else:
                self.status.set(f"Record {number} is {copy['status']}. No matching occupant to show.")
        if self.smoke:
            self.close()

    def close(self):
        self.closing = True
        if self.pending:
            self._ready()
            return
        if not self.closed:
            self.pool.shutdown(wait=True)
            self.closed = True
            self.root.destroy()


def open_slots(pid, path, record, smoke):
    source = SavedSlots(pid, path, record)
    root = tk.Tk()
    if smoke:
        root.withdraw()
    app = SlotInspector(root, source, smoke=smoke)
    root.mainloop()
    if smoke:
        if app.result is None:
            print(app.status.get())
            return 1
        print(json.dumps(app.result, allow_nan=False))
        return 0 if app.result['status'] == 'unique' else 1
    return 0
