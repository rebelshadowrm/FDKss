"""Check bounded Sky 1 title diagnostics with synthetic mapped values."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import sky1_title_state as title


class Process:
    base = 0x140000000
    manager, controller, menu = 0x201000, 0x301000, 0x401000

    def __init__(self):
        self.memory = {}
        self.classes = {self.manager: title.MANAGER[1], self.menu: title.TOP_MENU[1]}
        self.store(self.base + title.ROOT, '<Q', self.manager)
        self.store(self.manager, '<Q', self.base + title.MANAGER[0])
        self.store(self.manager + title.CONTROLLER_SLOT, '<Q', self.controller)
        self.store(self.controller, '<Q', self.controller)
        self.store(self.controller + 0x20, '<3Q', *(self.base + rva for rva in title.CALLBACKS))
        self.store(self.controller + title.ACTIVE, '<i', 3)
        self.store(self.controller + title.RECORDS + 3 * title.RECORD_SIZE, '<3i', 8, 9, 12)
        self.store(self.controller + title.MENU_SLOT, '<Q', self.menu)
        self.store(self.menu, '<Q', self.base + title.TOP_MENU[0])

    def store(self, address, fmt, *values):
        self.memory[address] = struct.pack(fmt, *values)

    def read(self, address, size):
        data = self.memory.get(address)
        if data is None or len(data) != size:
            raise OSError('unreadable synthetic memory')
        return data

    def pointer(self, address):
        return struct.unpack('<Q', self.read(address, 8))[0]

    def class_name(self, address):
        return self.classes.get(address)


class TitleObservationTests(unittest.TestCase):
    def test_bracketed_record_copy_at_highest_index(self):
        process = Process()
        self.assertEqual(title.capture_pair(process), {
            'state': 'observed',
            'snapshot': {'record_index': 3, 'state_id': 8, 'requested_state_id': 9, 'frame_count': 12,
                         'top_menu': True, 'atomic': False},
        })
        process.store(process.controller + title.MENU_SLOT, '<Q', 0)
        self.assertIs(title.capture_pair(process)['snapshot']['top_menu'], False)

    def test_absent_manager_and_controller(self):
        process = Process()
        process.store(process.manager + title.CONTROLLER_SLOT, '<Q', 0)
        self.assertEqual(title.capture_pair(process), dict(state='controller-absent', snapshot=None))
        process.store(process.base + title.ROOT, '<Q', 0)
        self.assertEqual(title.capture_pair(process), dict(state='manager-absent', snapshot=None))

    def test_type_callback_and_index_refusals(self):
        process = Process()
        process.classes[process.menu] = '.?AVUnknown@@'
        self.assertEqual(title.capture_pair(process), dict(state='menu-type-unavailable', snapshot=None))
        for index in (-1, 4):
            process.store(process.controller + title.ACTIVE, '<i', index)
            self.assertEqual(title.capture_pair(process), dict(state='record-index-out-of-range', snapshot=None))
        process.store(process.controller + 0x20, '<3Q', 1, 2, 3)
        self.assertEqual(title.capture_pair(process), dict(state='controller-contract-unavailable', snapshot=None))
        process.classes[process.manager] = '.?AVUnknown@@'
        self.assertEqual(title.capture_pair(process), dict(state='manager-type-unavailable', snapshot=None))

    def test_changes_and_read_failures_have_no_snapshot(self):
        class ChangingProcess(Process):
            def read(self, address, size):
                data = super().read(address, size)
                if address == self.controller + title.RECORDS + 3 * title.RECORD_SIZE:
                    self.memory[address] = struct.pack('<3i', 8, 9, 13)
                return data

        self.assertEqual(title.capture_pair(ChangingProcess()), dict(state='transition', snapshot=None))
        process = Process()
        del process.memory[process.controller + title.MENU_SLOT]
        self.assertEqual(title.capture_pair(process), dict(state='unreadable', snapshot=None))

    def test_sentinel_and_numeric_bounds(self):
        process = Process()
        active = process.controller + title.RECORDS + 3 * title.RECORD_SIZE
        process.store(active, '<3i', -1, -1, title.MAX_FRAME)
        snapshot = title.capture_pair(process)['snapshot']
        self.assertEqual((snapshot['state_id'], snapshot['requested_state_id'], snapshot['frame_count']),
                         (-1, -1, title.MAX_FRAME))
        for fields in ((28, -1, 0), (-2, 0, 0), (0, 28, 0), (0, -1, -1), (0, 0, title.MAX_FRAME + 1)):
            process.store(active, '<3i', *fields)
            self.assertEqual(title.capture_pair(process), dict(state='record-values-out-of-range', snapshot=None))


if __name__ == '__main__':
    unittest.main()
