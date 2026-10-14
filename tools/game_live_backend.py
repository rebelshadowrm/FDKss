"""Profile-bound orchestration controls; reuse Sky2 focus/input/exit implementation.

Process keeps its original Sky-only guard. ProfileProcess is separate and requires
an explicitly verified core profile; it exposes existing bounded raw reads only.
"""
import ctypes as C
from ctypes import wintypes as W
import hashlib
import os
from pathlib import Path
import struct
import subprocess

from windows_process import Process, kernel
from sky2_live_backend import Backend as SkyBackend, running
from verify_framework_restoration import PROFILES, original_body


class ProfileProcess(Process):
    def __init__(self, pid, profile):
        if not profile['verified_core_adapter']: raise ValueError('No verified core adapter')
        self.pid = pid
        self.handle = kernel.OpenProcess(0x410, False, pid)
        if not self.handle: raise C.WinError(C.get_last_error())
        try:
            buffer = C.create_unicode_buffer(32768); length = W.DWORD(len(buffer))
            if not kernel.QueryFullProcessImageNameW(self.handle, 0, buffer, C.byref(length)):
                raise C.WinError(C.get_last_error())
            self.path = Path(buffer.value)
            if self.path.name.lower()!=profile['executable'] or hashlib.sha256(self.path.read_bytes()).hexdigest()!=profile['sha256']:
                raise ValueError('Executable differs from pinned game profile')
            self.modules = self._modules()
            self.base = next(m['base'] for m in self.modules if m['name'].lower()==profile['executable'])
        except Exception:
            self.close(); raise


class Backend(SkyBackend):
    def __init__(self, executable, profile, repo_root):
        super().__init__(executable)
        self.profile = profile
        self.repo_root = Path(repo_root)
        self.launch_arguments = []

    def launch(self):
        if C.WinDLL('shell32').IsUserAnAdmin(): raise RuntimeError('Run the orchestrator unelevated')
        if running((self.profile['executable'],)):
            raise RuntimeError('Existing target session: preserve it; no launch or input')
        if self.executable.name.lower()!=self.profile['executable'] or hashlib.sha256(self.executable.read_bytes()).hexdigest()!=self.profile['sha256']:
            raise ValueError('Unknown target executable before launch')
        self.child = subprocess.Popen([str(self.executable), *self.launch_arguments],cwd=self.executable.parent,env=dict(os.environ,__COMPAT_LAYER='RunAsInvoker'))
        return self.child.pid

    def bind(self):
        with ProfileProcess(self.child.pid,self.profile) as p:
            times=[C.c_uint64() for _ in range(4)]
            if not kernel.GetProcessTimes(p.handle,*[C.byref(v) for v in times]):raise C.WinError(C.get_last_error())
            if p.path.resolve()!=self.executable:raise ValueError('Target path changed')
            if any(Path(m['path']).name.lower()=='fdkss.dll' for m in p.modules):raise ValueError('Unexpected preloaded FDKss')
            self.original=dict(pid=p.pid,creation_filetime=times[0].value,path=str(p.path),sha256=self.profile['sha256'],image_base=p.base,modules=p.modules)
        return self.original

    def guard(self):
        if self.child.poll() is not None:raise RuntimeError('Test-owned process exited')
        with ProfileProcess(self.child.pid,self.profile) as p:
            times=[C.c_uint64() for _ in range(4)]
            if not kernel.GetProcessTimes(p.handle,*[C.byref(v) for v in times]):raise C.WinError(C.get_last_error())
            if self.original and (times[0].value!=self.original['creation_filetime'] or p.base!=self.original['image_base'] or p.path.resolve()!=self.executable):raise ValueError('Process identity changed')
        return self.child.pid

    def module(self,dll):
        self.guard()
        with ProfileProcess(self.child.pid,self.profile) as p:
            found=[m for m in p.modules if Path(m['path']).resolve()==Path(dll).resolve()]
        if len(found)!=1:raise ValueError('Expected stage DLL not loaded exactly once')
        return dict(**found[0],sha256=hashlib.sha256(Path(dll).read_bytes()).hexdigest())

    def framework(self):
        self.guard()
        if self.profile['family'] == 'sky':
            with ProfileProcess(self.child.pid,self.profile) as p:
                root_rva, owner_offset = (0xc60ec0,0xa0) if self.profile['id']=='sky2' else (0x8ff030,0x68)
                root=p.pointer(p.base+root_rva)
                table=p.pointer(root)
                owner=struct.unpack('<I',p.read(root+owner_offset,4))[0]
                if p.class_name(root)!='.?AVFramework@fdk@@' or not owner or p.pointer(p.base+root_rva)!=root:
                    raise ValueError('Framework owner/root is not ready for a baseline')
                if self.profile['id']=='sky2' and table!=p.base+0xb1ad08: raise ValueError('Independent Sky2 Framework identity mismatch')
                return dict(root=hex(root),table=hex(table),owner_thread=owner,atomic=False)
        contract=PROFILES[self.profile['executable']]
        expected=original_body((self.repo_root/'src/windows/framework_profiles.h').read_text(),contract)
        with ProfileProcess(self.child.pid,self.profile) as p:
            root=p.pointer(p.base+contract['root'])
            table=p.pointer(root)
            owner=struct.unpack('<I',p.read(p.base+contract['owner'],4))[0]
            body=p.read(p.base+contract['frame'],len(expected))
            if table!=p.base+contract['table'] or not owner:raise ValueError('Independent Framework identity mismatch')
            if p.pointer(p.base+contract['root'])!=root:raise ValueError('Framework root changed during non-atomic read')
            return dict(root=hex(root),table=hex(table),owner_thread=owner,atomic=False,
                        frame_body_sha256=hashlib.sha256(body).hexdigest(),
                        entry_jump=body[0]==0xe9,original_tail_matches=body[5:]==expected[5:],body_bytes=len(body))

    def close(self,timeout):
        if self.profile['id']=='ysx' and self.child is not None and self.child.poll() is None:
            self.guard()
            with ProfileProcess(self.child.pid,self.profile) as p:
                if hashlib.sha256(p.read(p.base+0x2fe310,241)).hexdigest()!='ccbe9ec67cdf474d579f483c8f604ea5e3691a2b0e42ef9ef92d1f320a27f578':
                    raise RuntimeError('Scene loader original body not restored; owned process preserved for recovery')
        result=super().close(timeout)
        if self.child is not None and self.child.returncode!=0:raise RuntimeError('Owned process exited with code '+str(self.child.returncode))
        return result
