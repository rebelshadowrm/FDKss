"""Copied core runtime status for pinned game profiles; no engine objects retained."""
import argparse
import ctypes as C
from datetime import datetime, timezone
import json
import hashlib
import math
from pathlib import Path
import subprocess
import sys

STATUS_LUA = """return '{"build_sha256":"'..fdk.call('game.build_sha256')..
'","capabilities":'..fdk.call('game.capabilities')..',"updates":'..
fdk.call('game.update_info')..',"mods":'..fdk.call('game.mod_names')..'}'"""


def validate(value, profile):
    if value.get('build_sha256') != profile['sha256']: raise ValueError('Console build mismatch')
    caps, updates = value['capabilities'], value['updates']
    source='fdk.application.update' if profile['family']=='sky' else 'fdk.framework.frame'
    if updates.get('source') != source or caps.get('update_source') != source:
        raise ValueError('Update source differs from accepted profile')
    if any(caps.get(k) is not profile['actor_api'] for k in ('engine_properties','actor_api','vm_api')):
        raise ValueError('Capability boundary differs from accepted profile')
    if type(updates.get('count')) is not int or updates['count'] < 0 or type(updates.get('thread')) is not int or not 0 <= updates['thread'] <= 0xffffffff:
        raise ValueError('Invalid owner/count')
    delta=updates.get('delta_seconds')
    if type(delta) not in (int,float) or not math.isfinite(delta) or delta < 0:
        raise ValueError('Invalid copied engine delta')
    if not isinstance(value.get('mods'),list) or any(not isinstance(v,str) for v in value['mods']):
        raise ValueError('Invalid mod names')
    return dict(format='fdkss.runtime-status',version=1,game=profile['id'],
        observed_utc=datetime.now(timezone.utc).isoformat(),ready=updates['count']>0 and updates['thread']>0,
        observation=value,scope='Copied core API values; no Actor lifetime, gameplay or save-menu readiness inferred')


STATE_LUA = """local s=fdk.application_state_snapshot(); if not s then return 'null' end; return '{"state_id":'..s.state_id..'}'"""


VIEWPORT_LUA = """local s=fdk.application_viewport_snapshot(); if not s then return 'null' end; return '{"x":'..s.x..',"y":'..s.y..',"width":'..s.width..',"height":'..s.height..'}'"""


def capture(query, profile, with_application_state=False, with_application_viewport=False):
    result = validate(json.loads(query(STATUS_LUA)),profile)
    if with_application_state:
        from application_state import PROFILES
        binding = PROFILES.get(profile['executable'])
        supported = binding is not None and binding[0] == profile['sha256']
        if result['observation']['capabilities'].get('application_state') is not supported:
            raise ValueError('Application-state capability differs from accepted build')
        snapshot = json.loads(query(STATE_LUA)) if supported else None
        slots = 12 if profile['id'] in ('ysx','ysxpn') else 8 if profile['id']=='daybreak1' else 6
        if snapshot is not None and (not isinstance(snapshot,dict) or set(snapshot)!={'state_id'} or
                type(snapshot['state_id']) is not int or not 0<=snapshot['state_id']<slots):
            raise ValueError('Invalid copied application-state result')
        result['application_state'] = dict(supported=supported,available=snapshot is not None,snapshot=snapshot,
            scope='Game-specific non-atomic copied ID; no gameplay or save-loading readiness inferred')
    if with_application_viewport:
        from application_state import PROFILES
        from application_viewport import decode
        supported=profile['executable']=='kyoto_xanadu.exe' and profile['sha256']==PROFILES['kyoto_xanadu.exe'][0]
        if result['observation']['capabilities'].get('application_viewport') is not supported:
            raise ValueError('Viewport capability differs from accepted build')
        snapshot=json.loads(query(VIEWPORT_LUA)) if supported else None
        if snapshot is not None:
            if not isinstance(snapshot,dict) or set(snapshot)!={'x','y','width','height'}:
                raise ValueError('Invalid copied viewport shape')
            dimensions=(snapshot['width'],snapshot['height']);offsets=(snapshot['x'],snapshot['y'])
            if decode(dimensions,offsets,dimensions,offsets)!=snapshot:raise ValueError('Invalid available viewport')
        result['application_viewport']=dict(supported=supported,available=snapshot is not None,snapshot=snapshot,
            scope='Non-atomic presentation rectangle before renderer scaling; dynamic resize/device-loss unverified')
    return result


def process_identity(pid,profile):
    from game_live_backend import ProfileProcess
    from windows_process import kernel
    with ProfileProcess(pid,profile) as p:
        kernel.GetProcessTimes.argtypes=[C.c_void_p]+[C.POINTER(C.c_uint64)]*4
        times=[C.c_uint64() for _ in range(4)]
        if not kernel.GetProcessTimes(p.handle,*[C.byref(v) for v in times]):raise C.WinError(C.get_last_error())
        return dict(pid=p.pid,creation_filetime=times[0].value,path=str(p.path),image_base=p.base,
            modules=[dict(m,disk_sha256=hashlib.sha256(Path(m['path']).read_bytes()).hexdigest())
                     for m in p.modules if Path(m['path']).name.lower()=='fdkss.dll'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game',required=True)
    parser.add_argument('--pid',required=True,type=int)
    parser.add_argument('--mod',default='RuntimeDiagnostics',help='An already loaded Lua mod; this tool does not attach or start one')
    parser.add_argument('--timeout',type=float,default=3)
    parser.add_argument('--application-state',action='store_true',help='Include a copied state ID where independently supported')
    parser.add_argument('--application-viewport',action='store_true',help='Include the Kyoto presentation rectangle where independently supported')
    args=parser.parse_args()
    if sys.platform!='win32' or not 0<args.pid<=0xffffffff or not .1<=args.timeout<=10:
        parser.error('Windows, positive bounded PID and timeout .1..10 required')
    from run_game_tests import select_profile
    profile=select_profile(args.game,'core-lifecycle')
    def identity():return process_identity(args.pid,profile)
    before=identity()
    if not before['modules']:raise ValueError('No loaded FDKss module')
    def query(source):
        result=subprocess.run([sys.executable,str(Path(__file__).with_name('console.py')),str(args.pid),args.mod,source,
                               '--timeout',str(args.timeout)],capture_output=True,text=True,timeout=args.timeout+1)
        if result.returncode:raise RuntimeError((result.stderr or result.stdout).strip())
        return result.stdout.strip()
    result=capture(query,profile,args.application_state,args.application_viewport)
    if identity()!=before:raise ValueError('Process/module identity changed during observation')
    result['identity']=before
    print(json.dumps(result,indent=2,allow_nan=False))
    return 0


if __name__=='__main__':raise SystemExit(main())
