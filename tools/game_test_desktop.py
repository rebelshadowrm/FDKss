"""Win32 desktop and single-process job ownership for isolated game tests."""
import _winapi
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import subprocess
import time
import uuid


USER = C.WinDLL('user32', use_last_error=True)
KERNEL = C.WinDLL('kernel32', use_last_error=True)
DWORD_PTR = C.c_size_t
CALLBACK = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
DESKTOP_READOBJECTS = 0x0001
DESKTOP_CREATEWINDOW = 0x0002
DESKTOP_WRITEOBJECTS = 0x0080
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x0008
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x0100
JOB_OBJECT_BASIC_UI_RESTRICTIONS = 4
JOB_OBJECT_UILIMIT_DISPLAYSETTINGS = 0x10
JOB_OBJECT_UILIMIT_DESKTOP = 0x40
PROTECTED_UI_LIMITS = JOB_OBJECT_UILIMIT_DISPLAYSETTINGS | JOB_OBJECT_UILIMIT_DESKTOP
READ_ONLY_STATION_ACCESS = 0x0203  # WINSTA_READSCREEN | WINSTA_READATTRIBUTES | WINSTA_ENUMDESKTOPS
PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
PROC_THREAD_ATTRIBUTE_JOB_LIST = 0x0002000d
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
CREATE_UNICODE_ENVIRONMENT = 0x00000400
CREATE_SUSPENDED = 0x00000004
DUPLICATE_SAME_ACCESS = 0x00000002
PROCESS_COMMIT_LIMIT = 8 * 1024**3


class StartupInfo(C.Structure):
    _fields_ = [('cb', W.DWORD), ('reserved', W.LPWSTR), ('desktop', W.LPWSTR), ('title', W.LPWSTR),
                ('x', W.DWORD), ('y', W.DWORD), ('x_size', W.DWORD), ('y_size', W.DWORD),
                ('x_chars', W.DWORD), ('y_chars', W.DWORD), ('fill', W.DWORD), ('flags', W.DWORD),
                ('show_window', W.WORD), ('reserved_length', W.WORD), ('reserved_data', C.c_void_p),
                ('std_in', W.HANDLE), ('std_out', W.HANDLE), ('std_err', W.HANDLE)]


class StartupInfoEx(C.Structure):
    _fields_ = [('startup', StartupInfo), ('attrs', C.c_void_p)]


class ProcessInfo(C.Structure):
    _fields_ = [('process', W.HANDLE), ('thread', W.HANDLE), ('pid', W.DWORD), ('tid', W.DWORD)]


class JobBasicLimits(C.Structure):
    _fields_ = [('process_time', C.c_int64), ('job_time', C.c_int64), ('flags', W.DWORD),
                ('min_working_set', DWORD_PTR), ('max_working_set', DWORD_PTR), ('max_processes', W.DWORD),
                ('affinity', DWORD_PTR), ('priority', W.DWORD), ('scheduling', W.DWORD)]


class JobExtendedLimits(C.Structure):
    _fields_ = [('basic', JobBasicLimits), ('io', C.c_uint64 * 6), ('process_memory', DWORD_PTR),
                ('job_memory', DWORD_PTR), ('peak_process_memory', DWORD_PTR), ('peak_job_memory', DWORD_PTR)]


class JobAccounting(C.Structure):
    _fields_ = [('times', C.c_int64 * 4), ('page_faults', W.DWORD), ('total', W.DWORD),
                ('active', W.DWORD), ('terminated', W.DWORD)]


class MonitorInfo(C.Structure):
    _fields_ = [('size', W.DWORD), ('monitor_rect', W.RECT), ('work_rect', W.RECT), ('flags', W.DWORD),
                ('device', W.WCHAR * 32)]


def api(dll, name, result, *args):
    function = getattr(dll, name)
    function.argtypes = args
    function.restype = result
    return function


create_desktop = api(USER, 'CreateDesktopW', W.HANDLE, W.LPCWSTR, W.LPCWSTR, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p)
open_input = api(USER, 'OpenInputDesktop', W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
close_desktop = api(USER, 'CloseDesktop', W.BOOL, W.HANDLE)
bind_thread = api(USER, 'SetThreadDesktop', W.BOOL, W.HANDLE)
get_window_station = api(USER, 'GetProcessWindowStation', W.HANDLE)
open_window_station = api(USER, 'OpenWindowStationW', W.HANDLE, W.LPCWSTR, W.BOOL, W.DWORD)
close_window_station = api(USER, 'CloseWindowStation', W.BOOL, W.HANDLE)
get_name = api(USER, 'GetUserObjectInformationW', W.BOOL, W.HANDLE, C.c_int, W.LPWSTR, W.DWORD, C.c_void_p)
foreground = api(USER, 'GetForegroundWindow', W.HWND)
owner = api(USER, 'GetWindowThreadProcessId', W.DWORD, W.HWND, C.POINTER(W.DWORD))
enum_windows = api(USER, 'EnumDesktopWindows', W.BOOL, W.HANDLE, CALLBACK, W.LPARAM)
visible = api(USER, 'IsWindowVisible', W.BOOL, W.HWND)
iconic = api(USER, 'IsIconic', W.BOOL, W.HWND)
class_name = api(USER, 'GetClassNameW', C.c_int, W.HWND, W.LPWSTR, C.c_int)
post = api(USER, 'PostMessageW', W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
show_async = api(USER, 'ShowWindowAsync', W.BOOL, W.HWND, C.c_int)

new_job = api(KERNEL, 'CreateJobObjectW', W.HANDLE, C.c_void_p, W.LPCWSTR)
job_set = api(KERNEL, 'SetInformationJobObject', W.BOOL, W.HANDLE, C.c_int, C.c_void_p, W.DWORD)
job_query = api(KERNEL, 'QueryInformationJobObject', W.BOOL, W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.c_void_p)
process_in_job = api(KERNEL, 'IsProcessInJob', W.BOOL, W.HANDLE, W.HANDLE, C.POINTER(W.BOOL))
job_terminate = api(KERNEL, 'TerminateJobObject', W.BOOL, W.HANDLE, W.UINT)
init_attrs = api(KERNEL, 'InitializeProcThreadAttributeList', W.BOOL, C.c_void_p, W.DWORD, W.DWORD, C.POINTER(DWORD_PTR))
update_attrs = api(KERNEL, 'UpdateProcThreadAttribute', W.BOOL, C.c_void_p, W.DWORD, DWORD_PTR,
                   C.c_void_p, DWORD_PTR, C.c_void_p, C.c_void_p)
delete_attrs = api(KERNEL, 'DeleteProcThreadAttributeList', None, C.c_void_p)
create_process = api(KERNEL, 'CreateProcessW', W.BOOL, W.LPCWSTR, W.LPWSTR, C.c_void_p, C.c_void_p,
                     W.BOOL, W.DWORD, C.c_void_p, W.LPCWSTR, C.POINTER(StartupInfo), C.POINTER(ProcessInfo))
get_times = api(KERNEL, 'GetProcessTimes', W.BOOL, W.HANDLE, *([C.POINTER(C.c_uint64)] * 4))
current_process = api(KERNEL, 'GetCurrentProcess', W.HANDLE)
duplicate_handle = api(KERNEL, 'DuplicateHandle', W.BOOL, W.HANDLE, W.HANDLE, W.HANDLE,
                       C.POINTER(W.HANDLE), W.DWORD, W.BOOL, W.DWORD)
resume_thread = api(KERNEL, 'ResumeThread', W.DWORD, W.HANDLE)
create_mutex = api(KERNEL, 'CreateMutexW', W.HANDLE, C.c_void_p, W.BOOL, W.LPCWSTR)
release_mutex = api(KERNEL, 'ReleaseMutex', W.BOOL, W.HANDLE)
set_error_mode = api(KERNEL, 'SetErrorMode', W.UINT, W.UINT)
execution_state = api(KERNEL, 'SetThreadExecutionState', W.DWORD, W.DWORD)
enum_display_settings = api(USER, 'EnumDisplaySettingsW', W.BOOL, W.LPCWSTR, W.DWORD, C.c_void_p)
monitor_from_point = api(USER, 'MonitorFromPoint', W.HANDLE, W.POINT, W.DWORD)
get_monitor_info = api(USER, 'GetMonitorInfoW', W.BOOL, W.HANDLE, C.POINTER(MonitorInfo))


def checked(result):
    if not result:
        raise C.WinError(C.get_last_error())
    return result


def object_name(handle):
    buffer = C.create_unicode_buffer(256)
    checked(get_name(handle, 2, buffer, C.sizeof(buffer), None))  # UOI_NAME
    return buffer.value


def verify_read_only_station(handle):
    query = api(C.WinDLL('ntdll'), 'NtQueryObject', C.c_long, W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.POINTER(W.DWORD))
    information = (W.DWORD * 14)()  # PUBLIC_OBJECT_BASIC_INFORMATION
    length = W.DWORD()
    status = query(handle, 0, C.byref(information), C.sizeof(information), C.byref(length))
    if status != 0 or length.value != C.sizeof(information) or information[1] != READ_ONLY_STATION_ACCESS:
        raise ValueError('Window station handle does not have the expected read-only access')
    if object_name(handle).casefold() != 'winsta0':
        raise ValueError('Inherited window station is outside WinSta0')
    return information[1]


def foreground_sample():
    start = time.monotonic_ns()
    desktop = checked(open_input(0, False, DESKTOP_READOBJECTS))
    try:
        name = object_name(desktop)
        hwnd = foreground()
        pid = W.DWORD()
        if hwnd:
            owner(hwnd, C.byref(pid))
        return dict(began_ns=start, ended_ns=time.monotonic_ns(), desktop=name,
                    hwnd=hwnd or 0, pid=pid.value)
    finally:
        checked(close_desktop(desktop))


def on_worker(function, *args):
    with ThreadPoolExecutor(max_workers=1) as worker:
        return worker.submit(function, *args).result()


def known_folder(folder_id):
    shell = C.WinDLL('shell32')
    release = api(C.WinDLL('ole32'), 'CoTaskMemFree', None, C.c_void_p)
    find_folder = api(shell, 'SHGetKnownFolderPath', C.c_long, C.c_void_p, W.DWORD,
                      W.HANDLE, C.POINTER(C.c_void_p))
    folder = (C.c_ubyte * 16).from_buffer_copy(uuid.UUID(folder_id).bytes_le)
    path = C.c_void_p()
    status = find_folder(folder, 0, None, C.byref(path))
    try:
        if status != 0 or not path:
            raise OSError(f'Windows known folder lookup failed ({status & 0xffffffff:#010x})')
        return Path(C.wstring_at(path))
    finally:
        release(path)


def saved_games():
    return known_folder('4c5c32ff-bb9d-43b0-b5b4-2d72e54eaaa4')


def local_app_data():
    return known_folder('f1b32785-6fba-4fcf-9d55-7b8e7f157091')


def creation_time(process):
    times = [C.c_uint64() for _ in range(4)]
    checked(get_times(process, *[C.byref(value) for value in times]))
    return times[0].value


def runner_identity():
    return dict(pid=os.getpid(), creation_filetime=creation_time(current_process()))


def runner_active(identity):
    try:
        handle = _winapi.OpenProcess(0x101000, False, identity['pid'])  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
    except OSError as error:
        if error.winerror == 87:  # No such process at the supplied PID.
            return False
        raise
    try:
        return creation_time(handle) == identity['creation_filetime'] and _winapi.WaitForSingleObject(handle, 0) != 0
    finally:
        _winapi.CloseHandle(handle)


@contextmanager
def isolated_test_lease():
    handle = checked(create_mutex(None, False, 'Local\\FDKss.IsolatedGameTests'))
    try:
        if _winapi.WaitForSingleObject(handle, 0) not in (0, 0x80):  # signaled or abandoned
            raise ValueError('Another isolated game test or recovery is active')
        try:
            yield
        finally:
            checked(release_mutex(handle))
    finally:
        _winapi.CloseHandle(handle)


def display_mode(device):
    import struct

    # DEVMODEW records dmSize at 68 and its five primary mode DWORDs at 168.
    data = C.create_string_buffer(220)
    struct.pack_into('<H', data, 68, len(data))
    if not enum_display_settings(device, 0xffffffff, data):  # ENUM_CURRENT_SETTINGS
        raise OSError('Configured display mode is unavailable')
    return dict(zip(('bits', 'width', 'height', 'flags', 'frequency'), struct.unpack_from('<5I', data, 168)))


def primary_display():
    monitor = checked(monitor_from_point(W.POINT(0, 0), 1))  # MONITOR_DEFAULTTOPRIMARY
    detail = MonitorInfo(size=C.sizeof(MonitorInfo))
    checked(get_monitor_info(monitor, C.byref(detail)))
    if not detail.device or detail.flags != 1:  # MONITORINFOF_PRIMARY
        raise OSError('Primary display identity is unavailable')
    return detail.device


@contextmanager
def prevent_idle_sleep(enabled):
    if not enabled:
        yield
        return
    continuous, system_required = 0x80000000, 0x00000001
    original = execution_state(continuous | system_required)
    if not original:
        raise OSError('Temporary system-awake request failed')
    try:
        yield
    finally:
        if not execution_state(continuous | original):
            raise OSError('Temporary system-awake request could not be restored')


class DesktopJob:
    def __init__(self, *, restrict_ui=False, read_only_station=False):
        if object_name(checked(get_window_station())).casefold() != 'winsta0':
            raise ValueError('Interactive Windows station is required for this experiment')
        self.name = 'FDKss-' + uuid.uuid4().hex
        self.desktop = self.job = self.process = None
        self.pid = self.creation_filetime = None
        self.exit = None
        self.restrict_ui = restrict_ui
        self.read_only_station = read_only_station
        self.station_evidence = None

    def __enter__(self):
        # Desktop creation and any thread binding take place away from the observer.
        access = DESKTOP_READOBJECTS | DESKTOP_CREATEWINDOW | DESKTOP_WRITEOBJECTS
        self.desktop = on_worker(lambda: checked(create_desktop(self.name, None, None, 0, access, None)))
        try:
            if foreground_sample()['desktop'] == self.name:
                raise ValueError('Test desktop is unexpectedly active')
            self.job = checked(new_job(None, None))
            limits = JobExtendedLimits()
            limits.basic.flags = (JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_ACTIVE_PROCESS |
                                  JOB_OBJECT_LIMIT_PROCESS_MEMORY)
            limits.basic.max_processes = 1
            limits.process_memory = PROCESS_COMMIT_LIMIT
            checked(job_set(self.job, 9, C.byref(limits), C.sizeof(limits)))
            if self.restrict_ui:
                limits_ui = W.DWORD(PROTECTED_UI_LIMITS)
                checked(job_set(self.job, JOB_OBJECT_BASIC_UI_RESTRICTIONS, C.byref(limits_ui), C.sizeof(limits_ui)))
                self.protected_ui_flags()
            return self
        except BaseException:
            self.__exit__()
            raise

    def protected_ui_flags(self):
        flags = W.DWORD()
        checked(job_query(self.job, JOB_OBJECT_BASIC_UI_RESTRICTIONS, C.byref(flags), C.sizeof(flags), None))
        if flags.value != PROTECTED_UI_LIMITS:
            raise ValueError('Owned job UI restrictions differ from the protected test policy')
        return flags.value

    def check_process_membership(self):
        member = W.BOOL()
        checked(process_in_job(self.process, self.job, C.byref(member)))
        if not member.value:
            raise ValueError('Owned process is outside the protected job')

    def launch(self, executable, args):
        if not self.job or self.process:
            raise ValueError('Desktop job must own exactly one launch')
        executable = Path(executable).resolve(strict=True)
        with ExitStack() as cleanup:
            station = None
            if self.read_only_station:
                station = checked(open_window_station('WinSta0', True, READ_ONLY_STATION_ACCESS))
                cleanup.callback(lambda: checked(close_window_station(station)))
                verify_read_only_station(station)
            attribute_count = 2 if station else 1
            size = DWORD_PTR()
            init_attrs(None, attribute_count, 0, C.byref(size))
            attrs = C.create_string_buffer(size.value)
            checked(init_attrs(attrs, attribute_count, 0, C.byref(size)))
            cleanup.callback(delete_attrs, attrs)
            jobs = (W.HANDLE * 1)(self.job)
            # PROC_THREAD_ATTRIBUTE_JOB_LIST joins the process before it can execute.
            checked(update_attrs(attrs, 0, PROC_THREAD_ATTRIBUTE_JOB_LIST, jobs, C.sizeof(jobs), None, None))
            if station:
                handles = (W.HANDLE * 1)(station)
                checked(update_attrs(attrs, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, handles, C.sizeof(handles), None, None))
            info = StartupInfoEx()
            info.startup.cb = C.sizeof(info)
            # A qualified name can reopen the station with broader rights.
            info.startup.desktop = self.name if station else 'WinSta0\\' + self.name
            info.attrs = C.addressof(attrs)
            process = ProcessInfo()
            argv = C.create_unicode_buffer(subprocess.list2cmdline([str(executable), *args]))
            env = dict(os.environ, __COMPAT_LAYER='RunAsInvoker')
            env_text = '\0'.join(f'{key}={env[key]}' for key in sorted(env, key=str.upper)) + '\0\0'
            flags = EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT | subprocess.BELOW_NORMAL_PRIORITY_CLASS
            if station:
                flags |= CREATE_SUSPENDED
            if self.restrict_ui:
                self.protected_ui_flags()
            error_mode = set_error_mode(0x0001 | 0x0002 | 0x8000)
            try:
                checked(create_process(str(executable), argv, None, None, bool(station), flags,
                                       C.create_unicode_buffer(env_text), str(executable.parent),
                                       C.byref(info.startup), C.byref(process)))
                self.process, self.pid = process.process, process.pid
                cleanup.callback(_winapi.CloseHandle, process.thread)
            finally:
                set_error_mode(error_mode)
            self.creation_filetime = creation_time(self.process)
            if station:
                self.check_process_membership()
                copy = W.HANDLE()
                checked(duplicate_handle(self.process, station, current_process(), C.byref(copy), 0, False, DUPLICATE_SAME_ACCESS))
                try:
                    granted = verify_read_only_station(copy)
                finally:
                    checked(close_window_station(copy))
                if resume_thread(process.thread) != 1:
                    raise ValueError('Owned process primary thread did not resume from its launch suspension')
                self.station_evidence = dict(granted_access=granted, child_handle_verified=True, desktop_name_only=True)

    def poll(self):
        if _winapi.WaitForSingleObject(self.process, 0) == 0:
            return _winapi.GetExitCodeProcess(self.process)
        return None

    def windows(self):
        rows = []

        @CALLBACK
        def collect(hwnd, _):
            pid = W.DWORD()
            tid = owner(hwnd, C.byref(pid))
            if pid.value == self.pid and tid:
                name = C.create_unicode_buffer(256)
                class_name(hwnd, name, len(name))
                rows.append(dict(hwnd=hwnd, tid=tid, visible=bool(visible(hwnd)), minimized=bool(iconic(hwnd)),
                                 window_class=name.value))
            return True

        C.set_last_error(0)
        if not enum_windows(self.desktop, collect, 0) and C.get_last_error():
            raise C.WinError(C.get_last_error())
        return rows

    def close_window(self, expected):
        def close():
            checked(bind_thread(self.desktop))
            if self.poll() is not None or expected not in self.windows():
                raise ValueError('Owned window changed before close')
            checked(post(expected['hwnd'], 0x0010, 0, 0))  # WM_CLOSE to one owned window
        on_worker(close)

    def minimize(self, expected):
        def request():
            checked(bind_thread(self.desktop))
            if self.poll() is not None or expected not in self.windows() or expected['minimized']:
                raise ValueError('Owned window changed before minimize')
            checked(show_async(expected['hwnd'], 7))  # SW_SHOWMINNOACTIVE
        on_worker(request)

    def stop(self, expected=None):
        if self.process is None:
            return None
        method = 'already-exited'
        error = None
        if self.poll() is None and expected is not None:
            try:
                self.close_window(expected)
                method = 'wm-close'
                _winapi.WaitForSingleObject(self.process, 3000)
            except (OSError, ValueError) as detail:
                error = str(detail)
        if self.poll() is None:
            method = 'job-termination'
            checked(job_terminate(self.job, 1))
            if _winapi.WaitForSingleObject(self.process, 3000) != 0:
                raise TimeoutError('Owned job process did not exit')
        stats = JobAccounting()
        checked(job_query(self.job, 1, C.byref(stats), C.sizeof(stats), None))
        if stats.active != 0:
            raise ValueError('Owned job remains active')
        self.exit = dict(method=method, exit_code=self.poll(), active_processes=stats.active, error=error)
        return self.exit

    def __exit__(self, *_):
        try:
            if self.job:
                _winapi.CloseHandle(self.job)
            if self.process and _winapi.WaitForSingleObject(self.process, 3000) != 0:
                raise TimeoutError('Owned process did not exit after its job closed')
        finally:
            try:
                if self.process:
                    _winapi.CloseHandle(self.process)
            finally:
                if self.desktop:
                    checked(close_desktop(self.desktop))
