"""Windows controls/read-only evidence for one fingerprinted Sky2 test process."""
import ctypes as C
from ctypes import wintypes as W
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import time

from windows_process import Process, kernel

PINNED = "d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf"
USER = C.WinDLL("user32", use_last_error=True)
CALLBACK = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
USER.EnumWindows.argtypes = [CALLBACK, W.LPARAM]
USER.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
USER.GetForegroundWindow.restype = W.HWND
USER.SetForegroundWindow.argtypes = [W.HWND]
USER.BringWindowToTop.argtypes = [W.HWND]
USER.AttachThreadInput.argtypes = [W.DWORD, W.DWORD, W.BOOL]
USER.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
USER.IsWindowVisible.argtypes = [W.HWND]
kernel.GetProcessTimes.argtypes = [W.HANDLE] + [C.POINTER(C.c_uint64)] * 4


class ProcessEntry(C.Structure):
    _fields_ = [("size", W.DWORD), ("usage", W.DWORD), ("pid", W.DWORD),
                ("heap", C.c_size_t), ("module", W.DWORD), ("threads", W.DWORD),
                ("parent", W.DWORD), ("priority", W.LONG), ("flags", W.DWORD),
                ("name", W.WCHAR * 260)]


class Keyboard(C.Structure):
    _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", C.c_size_t)]


class Mouse(C.Structure):
    _fields_ = [("x", W.LONG), ("y", W.LONG), ("data", W.DWORD),
                ("flags", W.DWORD), ("time", W.DWORD), ("extra", C.c_size_t)]


class Payload(C.Union):
    _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]


class Input(C.Structure):
    _fields_ = [("kind", W.DWORD), ("payload", Payload)]


USER.SendInput.argtypes = [W.UINT, C.POINTER(Input), C.c_int]


def running(names=("sora_2nd.exe",)):
    kernel.Process32FirstW.argtypes = [W.HANDLE, C.POINTER(ProcessEntry)]
    kernel.Process32NextW.argtypes = [W.HANDLE, C.POINTER(ProcessEntry)]
    handle = kernel.CreateToolhelp32Snapshot(2, 0)
    if handle == C.c_void_p(-1).value:
        raise C.WinError(C.get_last_error())
    try:
        entry = ProcessEntry(size=C.sizeof(ProcessEntry))
        ok = kernel.Process32FirstW(handle, C.byref(entry))
        result = []
        while ok:
            if entry.name.lower() in names:
                result.append(entry.pid)
            ok = kernel.Process32NextW(handle, C.byref(entry))
        return result
    finally:
        kernel.CloseHandle(handle)


def identity(pid):
    with Process(pid) as process:
        times = [C.c_uint64() for _ in range(4)]
        if not kernel.GetProcessTimes(process.handle, *[C.byref(v) for v in times]):
            raise C.WinError(C.get_last_error())
        digest = hashlib.sha256(process.path.read_bytes()).hexdigest()
        if process.path.name.lower() != "sora_2nd.exe" or digest != PINNED:
            raise ValueError("Unsupported Sky2 executable")
        return dict(pid=pid, creation_filetime=times[0].value,
                    path=str(process.path), sha256=digest, image_base=process.base,
                    modules=process.modules)


class Backend:
    def __init__(self, executable):
        self.executable = Path(executable).resolve()
        self.child = None
        self.original = None
        self.previous_window = USER.GetForegroundWindow()

    def launch(self):
        if C.WinDLL("shell32").IsUserAnAdmin():
            raise RuntimeError("Run the live runner unelevated; RunAsInvoker cannot lower an elevated parent")
        if running():
            raise RuntimeError("Existing Sky2 session: preserve it; no launch or input")
        if self.executable.name.lower() != "sora_2nd.exe" or hashlib.sha256(self.executable.read_bytes()).hexdigest() != PINNED:
            raise ValueError("Unsupported executable before launch")
        env = dict(os.environ, __COMPAT_LAYER="RunAsInvoker")
        self.child = subprocess.Popen([str(self.executable)], cwd=self.executable.parent, env=env)
        return self.child.pid

    def bind(self):
        value = identity(self.child.pid)
        if Path(value['path']).resolve() != self.executable:
            raise ValueError("Launched executable path differs")
        if any(Path(m['path']).name.lower() == 'fdkss.dll' for m in value['modules']):
            raise ValueError("Unexpected pre-existing FDKss module")
        self.original = value
        return value

    def guard(self):
        if self.child.poll() is not None:
            raise RuntimeError("Test-owned process exited")
        with Process(self.child.pid) as process:
            times = [C.c_uint64() for _ in range(4)]
            if not kernel.GetProcessTimes(process.handle, *[C.byref(v) for v in times]):
                raise C.WinError(C.get_last_error())
            if self.original and (times[0].value != self.original['creation_filetime'] or process.base != self.original['image_base'] or process.path.resolve() != self.executable):
                raise ValueError("Process identity changed")
        return self.child.pid

    def window(self):
        pid = self.guard()
        windows = []
        @CALLBACK
        def visit(hwnd, _):
            owner = W.DWORD()
            USER.GetWindowThreadProcessId(hwnd, C.byref(owner))
            if owner.value == pid and USER.IsWindowVisible(hwnd):
                windows.append(hwnd)
            return True
        if not USER.EnumWindows(visit, 0):
            raise C.WinError(C.get_last_error())
        if len(windows) != 1:
            raise RuntimeError("Game window unavailable or ambiguous")
        return windows[0]

    def focus(self):
        hwnd = self.window()
        USER.SetForegroundWindow(hwnd)
        if USER.GetForegroundWindow() != hwnd:
            foreground = USER.GetForegroundWindow()
            ignored = W.DWORD()
            thread = USER.GetWindowThreadProcessId(foreground, C.byref(ignored))
            target = USER.GetWindowThreadProcessId(hwnd, C.byref(ignored))
            own = kernel.GetCurrentThreadId()
            linked = thread != 0 and thread != own and USER.AttachThreadInput(own, thread, True)
            target_linked = target not in (0, own, thread) and USER.AttachThreadInput(own, target, True)
            try:
                USER.BringWindowToTop(hwnd)
                USER.SetForegroundWindow(hwnd)
                if USER.GetForegroundWindow() != hwnd:
                    eligibility = Input()
                    eligibility.payload.mouse.flags = 1
                    USER.SendInput(1, C.byref(eligibility), C.sizeof(Input))
                    USER.SetForegroundWindow(hwnd)
            finally:
                if target_linked: USER.AttachThreadInput(own, target, False)
                if linked: USER.AttachThreadInput(own, thread, False)
        if USER.GetForegroundWindow() != hwnd:
            raise RuntimeError("Genuine foreground activation failed")
        return hwnd

    def key(self, vk, milliseconds):
        hwnd = self.focus()
        down = Input(kind=1)
        down.payload.keyboard.vk = vk
        up = Input(kind=1)
        up.payload.keyboard.vk = vk
        up.payload.keyboard.flags = 2
        if USER.SendInput(1, C.byref(down), C.sizeof(Input)) != 1:
            raise C.WinError(C.get_last_error())
        try:
            until = time.monotonic() + milliseconds / 1000
            while time.monotonic() < until:
                self.guard()
                if USER.GetForegroundWindow() != hwnd:
                    raise RuntimeError("Focus changed during input")
                time.sleep(min(.025, max(0, until-time.monotonic())))
        finally:
            if USER.SendInput(1, C.byref(up), C.sizeof(Input)) != 1:
                raise RuntimeError("Key release failed")
        if USER.GetForegroundWindow() != hwnd:
            raise RuntimeError("Focus changed during input")

    def independent(self):
        self.guard()
        with Process(self.child.pid) as p:
            manager = p.pointer(p.base + 0xc60e08)
            if p.pointer(manager) != p.base + 0xb03a98 or p.class_name(manager) != '.?AVManager@fieldmap@sora@@':
                raise ValueError("Independent fieldmap identity mismatch")
            scene = p.pointer(manager + 0x108)
            controller = p.pointer(manager + 0x660)
            if p.pointer(scene) != p.base+0xb06730 or p.class_name(scene) != '.?AVScene@fieldmap@sora@@':
                raise ValueError("Independent scene identity mismatch")
            if p.pointer(controller) != p.base+0xb05cb8 or p.class_name(controller) != '.?AVPlayer@fieldmap@sora@@':
                raise ValueError("Independent controller identity mismatch")
            player = p.pointer(controller + 0x60)
            if p.pointer(player) != p.base+0xafdec8 or p.class_name(player) != '.?AVActor@chara@sora@@':
                raise ValueError("Independent player identity mismatch")
            raw = p.read(scene+0x30, 32)
            if b'\0' not in raw: raise ValueError("Unterminated map ID")
            position = struct.unpack('<3f', p.read(player+0xd8, 12))
            if (p.pointer(p.base+0xc60e08), p.pointer(manager+0x108), p.pointer(manager+0x660), p.pointer(controller+0x60)) != (manager, scene, controller, player):
                raise ValueError("Independent root chain changed during non-atomic read")
            return dict(map_id=raw.split(b'\0')[0].decode('ascii'),
                        player_address=hex(player), scene_address=hex(scene), position=list(position), atomic=False)

    def module(self, dll):
        self.guard()
        with Process(self.child.pid) as p:
            modules = [m for m in p.modules if Path(m['path']).resolve() == Path(dll).resolve()]
        if len(modules) != 1: raise ValueError("Expected stage DLL not loaded exactly once")
        return dict(**modules[0], sha256=hashlib.sha256(Path(dll).read_bytes()).hexdigest())

    def close(self, timeout):
        if self.child is None: return True
        if self.child.poll() is None:
            deadline = time.monotonic()+timeout
            until = min(deadline, time.monotonic()+min(3, timeout/2))
            while True:
                try:
                    hwnd = self.window()
                    break
                except (OSError, RuntimeError) as error:
                    if time.monotonic() >= until: raise
                    if isinstance(error, OSError) and getattr(error, 'winerror', None) not in (24, 299): raise
                    time.sleep(.1)
            if not USER.PostMessageW(hwnd, 0x10, 0, 0): raise C.WinError(C.get_last_error())
            self.child.wait(timeout=max(.001, deadline-time.monotonic()))
        if self.previous_window:
            USER.SetForegroundWindow(self.previous_window)
        return True
