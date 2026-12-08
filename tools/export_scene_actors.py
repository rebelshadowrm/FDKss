"""Export one accepted Nordics stored Actor-record copy through bounded pages."""
import json
import math
import os
from pathlib import Path
import time
import uuid
from scene_actors import _profile,validate
from owned_copy_transfer import CaptureError,reconcile,MAX_BYTES,PAGE_BYTES,capture as transfer_owned

PRODUCER = 'local s=fdk.scene_actors_snapshot()\nlocal body=\'null\'\nif s then\n    local rows={}\n    for i,r in ipairs(s.actors) do\n        rows[i]=string.format(\'[%q,%q,%d,%d]\',r.class_name,r.name_hex,r.name_hash,r.update_flags)\n    end\n    body=string.format(\'{"actor_count":%d,"scene_count":%d,"atomic":false,"actors":[%s]}\',s.actor_count,s.scene_count,table.concat(rows,\',\'))\nend'


def decode(text,profile):
    value=json.loads(text)
    if value is not None:
        if not isinstance(value,dict) or not isinstance(value.get('actors'),list):
            raise ValueError('Invalid Scene Actor wire copy')
        rows=[]
        for row in value['actors']:
            if not isinstance(row,list) or len(row)!=4:raise ValueError('Invalid Scene Actor wire row')
            rows.append(dict(zip(('class_name','name_hex','name_hash','update_flags'),row)))
        value=dict(value,actors=rows)
    return validate(value,profile)


def capture(query,profile,*,timeout=20):
    own=_profile(profile)
    value=transfer_owned(query,own['sha256'],PRODUCER,lambda text:decode(text,profile),timeout=timeout)
    return dict(format='fdkss.scene-actors-export',version=1,game=own['id'],build_sha256=own['sha256'],**value,
        scope='One non-atomic owned stored-record copy; transfer pages retain no native receiver or persistent Actor identity')


def live(pid,mod,profile,*,timeout=20,cleanup_receipt=None,operation=None,format_prefix='fdkss.scene-actors-export',
         require_module=False,expected_identity=None):
    """Fresh identity checks bracket every bounded query on an existing mod."""
    import ctypes as C
    from console import execute
    from game_live_backend import ProfileProcess,kernel
    kernel.GetProcessTimes.argtypes=[C.c_void_p,*([C.POINTER(C.c_uint64)]*4)]
    kernel.GetProcessTimes.restype=C.c_int
    def creation(process):
        times=[C.c_uint64() for _ in range(4)]
        if not kernel.GetProcessTimes(process.handle,*[C.byref(v) for v in times]):
            raise C.WinError(C.get_last_error())
        return times[0].value
    def identity_from_process():
        with ProfileProcess(pid,profile) as process:
            result=dict(pid=pid,creation_filetime=creation(process),path=str(process.path),
                        executable_sha256=profile['sha256'],image_base=process.base)
            if require_module:
                from runtime_status import opened_process_identity
                modules=opened_process_identity(process,profile)['modules']
                if len(modules)!=1:raise ValueError('Expected the attached FDKss module')
                result['module']=modules[0]
            return result
    identity=identity_from_process()
    if expected_identity is not None and identity != expected_identity:
        raise ValueError('Saved locator belongs to a different process or module')
    if cleanup_receipt is not None and (cleanup_receipt.get('identity')!=identity or
            cleanup_receipt.get('game')!=profile['id'] or cleanup_receipt.get('mod')!=mod):
        raise ValueError('Cleanup receipt process/build/mod identity differs; no query sent')
    def guard():
        if identity_from_process()!=identity:
            raise ValueError('Owned export process or module identity changed')
    def query(source):
        guard();result=execute(pid,mod,source,timeout=1000);guard();return result
    try:
        if cleanup_receipt is None:value=(operation or capture)(query,profile,timeout=timeout)
        else:
            receipt=cleanup_receipt['failure']
            state=reconcile(query,receipt['key'],receipt['token'])
            value=dict(format=format_prefix+'-cleanup',version=1,cleanup_confirmed=True,cleanup_state=state)
    except BaseException as error:
        error.export_context=dict(identity=identity,game=profile['id'],mod=mod)
        raise
    return dict(value,identity=identity,game=profile['id'],mod=mod)


def write_artifact(path, value, *, replace=False):
    """Publish a fully serialized artifact, with exclusive creation by default."""
    temporary = path.with_name(path.name+'.'+uuid.uuid4().hex+'.pending')
    with temporary.open('x',encoding='utf8') as stream:
        json.dump(value,stream,indent=2,allow_nan=False)
        stream.write('\n')
    if replace:
        os.replace(temporary,path)
    elif os.name=='nt':
        os.rename(temporary,path)
    else:
        os.link(temporary,path)
        temporary.unlink()


def main(*,operation=None,profiles=None,format_prefix='fdkss.scene-actors-export',description=None,class_validator=None,
         stored_name_validator=None,derived_selection=False,cached_transfer=True):
    import argparse
    from functools import partial
    from scene_actors import PROFILES
    from run_game_tests import select_profile
    parser=argparse.ArgumentParser(description=description or __doc__)
    parser.add_argument('--game',required=True,choices=sorted(PROFILES if profiles is None else profiles))
    parser.add_argument('--pid',required=True,type=int)
    parser.add_argument('--mod',default='HelloFDK')
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--timeout',type=float,default=20,help='Overall export deadline in seconds, up to60; each console query is bounded to1s')
    if cached_transfer:
        parser.add_argument('--cleanup',type=Path,help='Reconcile this failed export receipt without taking another snapshot')
    else:
        parser.set_defaults(cleanup=None)
    parser.add_argument('--replace',action='store_true',help='Replace an existing output artifact')
    if class_validator is not None:
        parser.add_argument('--class-name',type=class_validator,help='Copy the exact stored Actor class')
    if derived_selection:
        parser.add_argument('--include-derived',action='store_true',help='Include classes derived from --class-name')
    if stored_name_validator is not None:
        parser.add_argument('--slot',type=int,choices=(1,2),help='Select the stored Actor string slot (one-based)')
        parser.add_argument('--stored-name',type=stored_name_validator,help='Match the exact stored bytes in lowercase hex')
    args=parser.parse_args()
    if not 0<args.pid<=0xffffffff:parser.error('Positive bounded process ID required')
    if not args.mod or len(args.mod.encode('utf8'))>255 or any(c in args.mod for c in '\0\r\n'):
        parser.error('Invalid loaded mod name')
    if not math.isfinite(args.timeout) or not 0<args.timeout<=60:parser.error('Export deadline must be in (0,60] seconds')
    if args.output.exists() and not args.replace:parser.error('Output exists; select a fresh path or --replace')
    class_name=getattr(args,'class_name',None)
    if class_name is not None:
        if args.cleanup:parser.error('--class-name requires a fresh snapshot')
        operation=partial(operation,class_name=class_name)
    if getattr(args,'include_derived',False):
        if class_name is None:
            parser.error('--include-derived requires --class-name')
        operation=partial(operation,include_derived=True)
    slot,stored_name=getattr(args,'slot',None),getattr(args,'stored_name',None)
    if slot is not None or stored_name is not None:
        if slot is None or stored_name is None or args.cleanup:
            parser.error('--slot and --stored-name require each other and a fresh snapshot')
        operation=partial(operation,slot=slot,stored_name=stored_name)
    cleanup=None
    if args.cleanup:
        try:
            if args.cleanup.stat().st_size>65536:raise ValueError('Cleanup receipt exceeds64KiB')
            cleanup=json.loads(args.cleanup.read_text(encoding='utf8'))
            if not isinstance(cleanup,dict) or cleanup.get('format')!=format_prefix+'-failure':raise ValueError('Expected failed export receipt')
            failure=cleanup.get('failure')
            if not isinstance(failure,dict) or not all(isinstance(failure.get(k),str) for k in ('key','token')):
                raise ValueError('Failure receipt has no owned cache to reconcile')
            if args.cleanup.resolve()==args.output.resolve():raise ValueError('Preserve the original failure receipt')
        except (OSError,ValueError) as error:parser.error(str(error))
    code=0
    try:
        value=live(args.pid,args.mod,select_profile(args.game,'core-lifecycle'),timeout=args.timeout,cleanup_receipt=cleanup,
                   operation=operation,format_prefix=format_prefix,require_module=not cached_transfer)
    except (Exception,KeyboardInterrupt) as error:
        failure=getattr(error,'receipt',getattr(error,'export_receipt',None))
        value=dict(format=format_prefix+'-failure',version=1,error=str(error)[:1024],
            failure=failure,**getattr(error,'export_context',dict(game=args.game,mod=args.mod,pid=args.pid)))
        code=130 if isinstance(error,KeyboardInterrupt) else 1
    args.output.parent.mkdir(parents=True,exist_ok=True)
    write_artifact(args.output,value,replace=args.replace)
    print(json.dumps(dict(status='passed' if code==0 else 'failed',output=str(args.output),
        actor_count=(value.get('snapshot') or {}).get('actor_count'),transfer=value.get('transfer'),
        cleanup_confirmed=value.get('cleanup_confirmed',(value.get('transfer') or value.get('failure') or {}).get('cleanup_confirmed')))))
    return code


if __name__=='__main__':raise SystemExit(main())
