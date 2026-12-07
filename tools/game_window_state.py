"""Observed asynchronous OS show requests for a shared Runner's owned window.

No engine calls or forced activation messages. Queued requests remain pending
until observed complete; a caller cannot replay or invert an unresolved request.
"""
import copy
import math
import time


class PendingWindowRequest(RuntimeError):
    pass


class BackgroundPhaseError(RuntimeError):
    def __init__(self, receipt):
        super().__init__('Background observation failed; inspect its window/restore receipt')
        self.receipt = copy.deepcopy(receipt)


def timeout_check(timeout):
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not .1 <= timeout <= 5:
        raise ValueError('Window observation timeout must be .1..5 seconds')


class WindowsAPI:
    def __init__(self, pid):
        import ctypes as C
        from ctypes import wintypes as W
        from sky2_live_backend import USER
        self.user = USER
        self.pid = pid
        USER.GetWindowThreadProcessId.restype = W.DWORD
        USER.ShowWindowAsync.argtypes = [W.HWND, C.c_int]
        USER.ShowWindowAsync.restype = W.BOOL
        USER.IsIconic.argtypes = [W.HWND]

    def _owner(self, hwnd):
        import ctypes as C
        from ctypes import wintypes as W
        owner = W.DWORD()
        thread = self.user.GetWindowThreadProcessId(hwnd, C.byref(owner))
        if not thread or owner.value != self.pid:raise ValueError('OS window no longer belongs to the owned game')
        return thread

    def _state(self, hwnd):
        return dict(minimized=bool(self.user.IsIconic(hwnd)), visible=bool(self.user.IsWindowVisible(hwnd)),
                    foreground=int(self.user.GetForegroundWindow() or 0))

    def read(self, hwnd):
        self._owner(hwnd)
        return self._state(hwnd)

    def read_owned(self, hwnd):
        thread = self._owner(hwnd)
        state = self._state(hwnd)
        if self._owner(hwnd) != thread:
            raise ValueError('OS window thread changed during observation')
        return dict(pid=self.pid, thread_id=thread, **state)

    def request(self, hwnd, minimized):
        self._owner(hwnd)
        return bool(self.user.ShowWindowAsync(hwnd, 6 if minimized else 9))


class Controller:
    def __init__(self, backend, *, api=None, clock=time.monotonic, sleep=time.sleep):
        if backend.child is None or not backend.original:
            raise ValueError('Fresh shared Runner owned-process identity required')
        if (type(backend.child.pid) is not int or not 0<backend.child.pid<=0xffffffff or
                type(backend.original.get('creation_filetime')) is not int or not 0<backend.original['creation_filetime']<=0xffffffffffffffff):
            raise ValueError('Bounded owned PID/creation identity required')
        self.backend = backend; self.api = WindowsAPI(backend.child.pid) if api is None else api
        self.clock = clock; self.sleep = sleep; self.pending = None; self.sequence = 0
        self.identity = copy.deepcopy(backend.original)
        self.hwnd = backend.window()
        if type(self.hwnd) is not int or not 0<self.hwnd<=0xffffffffffffffff or self.identity['pid'] != backend.child.pid:
            raise ValueError('Invalid owned window/process identity')
        self.initial = self.observe()

    def observe(self):
        self.backend.guard()
        if self.backend.original != self.identity or self.backend.window() != self.hwnd:
            raise ValueError('Owned process/window identity changed during OS preparation')
        state = self.api.read(self.hwnd)
        if (not isinstance(state, dict) or set(state) != {'minimized','visible','foreground'} or
                any(type(state[k]) is not bool for k in ('minimized','visible')) or
                type(state['foreground']) is not int or not 0 <= state['foreground'] <= 0xffffffffffffffff):
            raise ValueError('Malformed observed OS window state')
        self.backend.guard()
        return dict(hwnd=int(self.hwnd), **state)

    def _wait(self, timeout):
        timeout_check(timeout)
        receipt = self.pending; started = self.clock()
        for _ in range(64):
            state = self.observe()
            observed = dict(elapsed_seconds=round(self.clock()-self._pending_started,4), **state)
            receipt['last'] = observed
            if len(receipt['observations']) < 128:receipt['observations'].append(observed)
            else:receipt['omitted_observations'] += 1
            if state['minimized'] is receipt['minimized']:
                receipt.update(status='completed', request_completed=True)
                self.pending = None
                return copy.deepcopy(receipt)
            remaining = timeout-(self.clock()-started)
            if remaining <= 0:break
            self.sleep(min(.1, remaining))
        receipt.update(status='pending', request_completed=False)
        return copy.deepcopy(receipt)

    def change(self, minimized, *, timeout=3):
        timeout_check(timeout)
        if type(minimized) is not bool:raise ValueError('Window target must be boolean')
        if self.pending is not None:
            raise PendingWindowRequest('Observe the queued window request with settle before any new request')
        before = self.observe(); self.sequence += 1
        receipt = dict(version=1, request_id=self.sequence, pid=self.backend.child.pid,
            creation_filetime=self.identity['creation_filetime'], hwnd=int(self.hwnd), minimized=minimized,
            before=before, observations=[], omitted_observations=0, last=before,
            request_started=False, request_completed=False, status='not-started')
        if before['minimized'] is minimized:
            receipt.update(status='completed', request_completed=True)
            return receipt
        # Set pending before invoking the OS so an unexpected transport exception
        # cannot authorize a duplicate request. A false API return means not queued.
        self.pending = receipt; self._pending_started = self.clock(); receipt['request_started'] = None; receipt['status'] = 'issuing'
        started = self.api.request(self.hwnd, minimized)
        if type(started) is not bool:raise ValueError('Invalid asynchronous show acknowledgment')
        receipt['request_started'] = started
        if not started:
            receipt['status'] = 'not-started'; self.pending = None
            return copy.deepcopy(receipt)
        receipt['status'] = 'queued'
        return self._wait(timeout)

    def settle(self, *, timeout=3):
        timeout_check(timeout)
        if self.pending is None:raise ValueError('No queued window request to observe')
        return self._wait(timeout)

    def background_ready(self, *, timeout=3):
        timeout_check(timeout)
        if self.pending is not None:raise PendingWindowRequest('Minimize completion must be resolved before background readiness')
        started = self.clock(); rows = []
        for _ in range(64):
            state = self.observe(); rows.append(state)
            if state['minimized'] and state['foreground'] not in (0, state['hwnd']):
                return dict(ready=True, observations=rows)
            remaining = timeout-(self.clock()-started)
            if remaining <= 0:break
            self.sleep(min(.1, remaining))
        return dict(ready=False, observations=rows)


class Monitor:
    """Read-only sampled OS state, not an atomic or continuous desktop history."""
    def __init__(self, controller):
        import threading
        self.controller = controller; self.stop_event = threading.Event()
        self.result = dict(interval_seconds=.05, samples=0, game_foreground_samples=0,
                           non_minimized_samples=0, no_foreground_samples=0, error=False)
        self.thread = threading.Thread(target=self._watch, daemon=False)

    def _watch(self):
        while not self.stop_event.is_set():
            try:
                state = self.controller.api.read(self.controller.hwnd)
                self.result['samples'] += 1
                self.result['game_foreground_samples'] += state['foreground'] == self.controller.hwnd
                self.result['non_minimized_samples'] += state['minimized'] is not True
                self.result['no_foreground_samples'] += state['foreground'] == 0
            except Exception:
                self.result['error'] = True; return
            self.stop_event.wait(.05)

    def start(self):self.thread.start()

    def stop(self):
        self.stop_event.set(); self.thread.join(1)
        if self.thread.is_alive():raise RuntimeError('Background OS monitor did not join')
        self.result['joined'] = True
        return copy.deepcopy(self.result)


def run_background(controller, operation, *, monitor_factory=Monitor):
    """A separate owned-window preparation; the sampler itself makes no UI calls."""
    receipt = dict(version=1, status='running', initial=copy.deepcopy(controller.initial))
    monitor = None; error = None
    try:
        receipt['minimize'] = controller.change(True)
        if receipt['minimize']['status'] != 'completed':raise PendingWindowRequest('Minimize has not completed')
        receipt['readiness'] = controller.background_ready()
        if receipt['readiness']['ready'] is not True:raise RuntimeError('Non-game foreground was not observed')
        monitor = monitor_factory(controller); monitor.start()
        operation()
        receipt['after_operation'] = controller.observe()
        if not receipt['after_operation']['minimized'] or receipt['after_operation']['foreground'] == controller.hwnd:
            raise RuntimeError('Owned game left the observed background state')
    except (Exception, KeyboardInterrupt) as failure:
        error = failure
    finally:
        if monitor is not None:
            try:
                receipt['monitor'] = monitor.stop()
                sample = receipt['monitor']
                if sample['joined'] is not True or sample['error'] or sample['samples'] < 2 or sample['game_foreground_samples'] or sample['non_minimized_samples']:
                    raise RuntimeError('Sampled background window condition failed')
            except Exception as failure:
                receipt['monitor_error'] = type(failure).__name__; error = error or failure
        try:
            if controller.pending is not None:
                receipt['settle'] = controller.settle()
                if receipt['settle']['status'] != 'completed':raise PendingWindowRequest('Queued OS request remains unresolved; no inverse issued')
            receipt['restore'] = controller.change(controller.initial['minimized'])
            if receipt['restore']['status'] != 'completed':raise PendingWindowRequest('Restore request remains unresolved')
        except Exception as failure:
            receipt['restore_error'] = type(failure).__name__; error = error or failure
    if error is not None:
        receipt.update(status='failed', error_type=type(error).__name__)
        raise BackgroundPhaseError(receipt) from error
    receipt['status'] = 'passed'
    return receipt
