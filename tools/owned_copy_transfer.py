"""Transfer one serialized owned value in bounded console pages.

The caller supplies a bounded console query for one verified process/mod. This
module never retains native references or repeats a timed-out capture request.
"""
import json
import math
import re
import time
import uuid

MAX_BYTES=2*1024*1024
PAGE_BYTES=8192


class CaptureError(RuntimeError):
    def __init__(self,key,token,primary,cleanup,state):
        self.receipt=dict(key=key,token=token,cleanup_confirmed=cleanup is None,cleanup_state=state,
            error=None if primary is None else str(primary)[:512],
            cleanup_error=None if cleanup is None else str(cleanup)[:512])
        super().__init__('Owned Actor export failed: '+json.dumps(self.receipt))


def reconcile(query,key,token):
    """Remove only a matching export cache, without repeating the native copy."""
    if (not isinstance(key,str) or re.fullmatch(r'__fdkss_owned_[0-9a-f]{32}',key) is None or
        not isinstance(token,str) or re.fullmatch(r'[0-9a-f]{32}',token) is None):
        raise ValueError('Invalid owned export cache identity')
    quoted=json.dumps(key);nonce=json.dumps(token)
    state=query(f'''local s=rawget(_G,{quoted}); if s==nil then return 'absent' end;
        if type(s)~='table' or s.token~={nonce} then return 'foreign-preserved' end;
        rawset(_G,{quoted},nil); return 'deleted' ''')
    if state not in ('absent','deleted','foreign-preserved'):
        raise ValueError('Owned export deletion was not confirmed')
    return state


def capture(query,build_sha256,producer,decode,*,timeout=20):
    """One producer execution; pages contain only its already-owned serialized copy.

    query(source) must have its own bounded transport timeout. Normal work has
    one overall deadline; cleanup is always attempted once, even after failure.
    The serialized live console accepts the cleanup connection only after an
    earlier begin finishes. A confirmed deletion reconciles a lost begin reply.
    A failed cleanup is reported explicitly; do not replay the capture blindly.
    """
    if not isinstance(build_sha256,str) or re.fullmatch(r'[0-9a-f]{64}',build_sha256) is None:
        raise ValueError('Exact build SHA-256 required')
    if not isinstance(producer,str) or not 1<=len(producer)<=32768 or not producer.isascii() or '\0' in producer or not callable(decode):
        raise ValueError('Bounded ASCII producer and strict decoder required')
    if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0<timeout<=60:
        raise ValueError('Export deadline must be in (0,60] seconds')
    key='__fdkss_owned_'+uuid.uuid4().hex;quoted=json.dumps(key);build=json.dumps(build_sha256)
    token=uuid.uuid4().hex;nonce=json.dumps(token);collision=False;cleanup_state=None
    until=time.monotonic()+timeout;primary=cleanup=None;value=None;pages=0;metadata=None
    def call(source):
        if time.monotonic()>=until:raise TimeoutError('Owned Actor export deadline expired')
        result=query(source)
        if not isinstance(result,str):raise ValueError('Console result must be text')
        return result
    try:
        source='''
            if rawget(_G,@KEY@)~=nil then
                return string.format('{"key":%q,"collision":true}',@KEY@)
            end
            assert(fdk.call('game.build_sha256')==@BUILD@,'Export build differs')
            @PRODUCER@
            assert(#body<=@MAX@,'Export byte bound exceeded')
            rawset(_G,@KEY@,{body=body,build=@BUILD@,token=@NONCE@})
            return string.format('{"key":%q,"bytes":%d,"build_sha256":%q}',@KEY@,#body,@BUILD@)
        '''.replace('@KEY@',quoted).replace('@BUILD@',build).replace('@MAX@',str(MAX_BYTES)).replace('@NONCE@',nonce).replace('@PRODUCER@',producer)
        metadata=json.loads(call(source))
        if (isinstance(metadata,dict) and set(metadata)=={'key','collision'} and
            metadata['key']==key and metadata['collision'] is True):
            collision=True;raise ValueError('Export cache collision; existing value preserved')
        if (not isinstance(metadata,dict) or set(metadata)!={'key','bytes','build_sha256'} or
            metadata['key']!=key or metadata['build_sha256']!=build_sha256 or
            type(metadata['bytes']) is not int or not 4<=metadata['bytes']<=MAX_BYTES):
            raise ValueError('Invalid owned export metadata')
        chunks=[]
        for first in range(1,metadata['bytes']+1,PAGE_BYTES):
            last=min(first+PAGE_BYTES-1,metadata['bytes'])
            page=call(f'''local s=assert(rawget(_G,{quoted}),'Owned export missing or mod reloaded');
                assert(s.token=={nonce} and s.build=={build} and #s.body=={metadata['bytes']},'Owned export changed');
                return string.sub(s.body,{first},{last})''')
            if len(page)!=last-first+1 or not page.isascii() or '\0' in page:
                raise ValueError('Owned export page length/encoding differs')
            chunks.append(page);pages+=1
        value=decode(''.join(chunks))
    except BaseException as error:
        primary=error
    finally:
        try:
            if collision:
                cleanup_state='collision-preserved'
            else:
                cleanup_state=reconcile(query,key,token)
        except Exception as error:cleanup=error
    if primary is not None and not isinstance(primary,Exception):
        primary.export_receipt=dict(key=key,token=token,cleanup_confirmed=cleanup is None,
            cleanup_state=cleanup_state,cleanup_error=None if cleanup is None else str(cleanup)[:512])
        primary.add_note('Owned export cleanup: '+str(cleanup_state if cleanup is None else cleanup))
        raise primary
    if primary is not None or cleanup is not None:raise CaptureError(key,token,primary,cleanup,cleanup_state) from primary
    return dict(snapshot=value,transfer=dict(key=key,bytes=metadata['bytes'],pages=pages,cleanup_confirmed=True,cleanup_state=cleanup_state))
