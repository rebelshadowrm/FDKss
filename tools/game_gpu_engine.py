"""Read and compare raw Windows GPU Engine Running Time for one owned process."""
from contextlib import contextmanager
import re
import struct
import time

from live_actor_query_report import fields, require, uint
from passive_game_report import equal


COUNTER_PATH = r'\GPU Engine(*)\Running Time'
COUNTER_TYPE = 0x00010100  # PERF_COUNTER_LARGE_RAWCOUNT
MORE_DATA = 0x800007d2
MAX_BUFFER_BYTES = 1024*1024
MAX_INSTANCE_CHARS = 160
MAX_OWNED_ENGINES = 128
SAMPLE_COUNT = 5
PERIOD_NS = 200_000_000
MAX_GAP_NS = 600_000_000
MAX_RAW = (1<<63)-1
ENGINE = re.compile(r'luid_0x[0-9a-f]{8}_0x[0-9a-f]{8}_phys_[0-9]{1,5}_eng_[0-9]{1,5}_engtype_[a-z0-9][a-z0-9_ -]{0,63}')
FORMAT = 'fdkss.owned-gpu-engine-running-time'


def selected_rows(items,pid):
    require(uint(pid),'Invalid owned GPU process ID')
    prefix = f'pid_{pid}_'
    result = {}
    for instance,status,value in items:
        instance = instance.lower()
        if not instance.startswith(prefix):
            continue
        engine = instance[len(prefix):]
        require(ENGINE.fullmatch(engine) is not None,f'Invalid owned GPU engine instance label {engine[:MAX_INSTANCE_CHARS]!r}')
        require(engine not in result and len(result)<MAX_OWNED_ENGINES,'Repeated or excessive owned GPU engine instance')
        if status in (0,1):
            require(type(value) is int and 0<=value<=MAX_RAW,'Invalid GPU running-time counter')
            result[engine] = value
        else:
            result[engine] = None
    return result


@contextmanager
def gpu_query():
    import ctypes as C
    from ctypes import wintypes as W

    pdh = C.WinDLL('pdh')
    handle = C.c_void_p
    dword = W.DWORD
    pword = C.POINTER(dword)

    class RawCounter(C.Structure):
        _fields_ = [('status',dword),('timestamp',W.FILETIME),('first',C.c_int64),('second',C.c_int64),('multiple',dword)]

    class Item(C.Structure):
        _fields_ = [('name',C.c_void_p),('raw',RawCounter)]

    def bind(name,*args):
        function = getattr(pdh,name)
        function.argtypes = args
        function.restype = C.c_uint32
        return function

    open_query = bind('PdhOpenQueryW',W.LPCWSTR,C.c_size_t,C.POINTER(handle))
    add = bind('PdhAddEnglishCounterW',handle,W.LPCWSTR,C.c_size_t,C.POINTER(handle))
    info = bind('PdhGetCounterInfoW',handle,W.BOOL,pword,C.c_void_p)
    collect = bind('PdhCollectQueryDataWithTime',handle,C.POINTER(C.c_int64))
    raw_array = bind('PdhGetRawCounterArrayW',handle,pword,pword,C.c_void_p)
    close = bind('PdhCloseQuery',handle)

    def checked(code,label):
        if code:
            raise OSError(f'{label} returned PDH status {code:#010x}')

    query = handle()
    checked(open_query(None,0,C.byref(query)),'Open GPU counter query')
    try:
        counter = handle()
        checked(add(query,COUNTER_PATH,0,C.byref(counter)),'Add GPU Engine Running Time')
        length = dword()
        require(info(counter,False,C.byref(length),None)==MORE_DATA and 8<=length.value<=65536,
                'Unsupported GPU counter metadata')
        metadata = C.create_string_buffer(length.value)
        checked(info(counter,False,C.byref(length),metadata),'Read GPU counter metadata')
        require(struct.unpack_from('<I',metadata,4)[0]==COUNTER_TYPE,'GPU Engine Running Time type differs')

        def read(pid):
            stamp = C.c_int64()
            checked(collect(query,C.byref(stamp)),'Collect GPU Engine Running Time')
            count = dword()
            for attempt in range(2):
                size = dword()
                require(raw_array(counter,C.byref(size),C.byref(count),None)==MORE_DATA and
                        0<size.value<=MAX_BUFFER_BYTES,'GPU counter array size is unavailable or exceeds its bound')
                buffer = C.create_string_buffer(size.value)
                status = raw_array(counter,C.byref(size),C.byref(count),buffer)
                if status!=MORE_DATA or attempt==1:
                    checked(status,'Copy GPU engine instances')
                    break
            stride = C.sizeof(Item)
            extent = C.sizeof(buffer)
            prefix = count.value*stride
            require(prefix<=size.value<=extent,'GPU engine instance array exceeds returned buffer')
            start = C.addressof(buffer)
            width = C.sizeof(C.c_wchar)
            entries = []
            for index in range(count.value):
                item = Item.from_buffer(buffer,index*stride)
                name = item.name
                require(name is not None and start+prefix<=name and name+width<=start+size.value and name%width==0,
                        'Invalid GPU engine instance name pointer')
                limit = min(MAX_INSTANCE_CHARS+1,(start+size.value-name)//width)
                bounded = C.wstring_at(name,limit)
                end = bounded.find('\0')
                require(end>=0,'Unterminated GPU engine instance name')
                entries.append((bounded[:end],item.raw.status,item.raw.first))
            return stamp.value,selected_rows(entries,pid)

        yield read
    finally:
        checked(close(query),'Close GPU counter query')


def report(packet,identity):
    fields(packet,'format version identity_before identity_after samples')
    require(packet['format']==FORMAT and type(packet['version']) is int and packet['version']==1 and
            equal(packet['identity_before'],identity) and equal(packet['identity_after'],identity),'GPU observation identity differs')
    rows = packet['samples']
    require(isinstance(rows,list) and len(rows)==SAMPLE_COUNT,'Incomplete GPU observation')
    previous = None
    covered = 0
    deltas = {}
    for row in rows:
        fields(row,'began_ns ended_ns provider_stamp engines')
        began,ended = row['began_ns'],row['ended_ns']
        require(type(began) is int and type(ended) is int and 0<began<=ended<=began+MAX_GAP_NS and
                uint(row['provider_stamp'],MAX_RAW),'Invalid GPU observation timing')
        engines = row['engines']
        require(isinstance(engines,dict) and len(engines)<=MAX_OWNED_ENGINES and all(
            isinstance(name,str) and ENGINE.fullmatch(name) is not None and
            (value is None or type(value) is int and 0<=value<=MAX_RAW) for name,value in engines.items()),
            'Invalid attributed GPU engine counters')
        if previous is not None:
            require(previous['ended_ns']<=began and PERIOD_NS<=began-previous['began_ns'] and
                    ended-previous['ended_ns']<=MAX_GAP_NS and previous['provider_stamp']<row['provider_stamp'],
                    'GPU samples exceeded their timing bounds')
            for name in engines.keys() & previous['engines'].keys():
                a,b = previous['engines'][name],engines[name]
                if a is None or b is None:
                    continue
                require(a<=b,'An attributed GPU counter reset between samples')
                covered += 1
                deltas[name] = deltas.get(name,0)+b-a
        previous = row
    moving = sorted(name for name,delta in deltas.items() if delta)
    status = 'advancing' if moving else 'idle' if covered else 'unavailable'
    return dict(status=status,covered_engine_pairs=covered,compared_engines=len(deltas),advancing_engines=moving,
                largest_raw_delta=max(deltas.values(),default=None))


def capture(profile,identity,guard,packet):
    from runtime_status import process_identity

    def own():
        guard()
        current = process_identity(identity['pid'],profile)
        require(equal(current,identity),'GPU observation process or module identity changed')
        return current

    packet.update(format=FORMAT,version=1,identity_before=own(),samples=[])
    with gpu_query() as read:
        deadline = time.monotonic_ns()
        for _ in range(SAMPLE_COUNT):
            while remaining := deadline-time.monotonic_ns():
                if remaining<=0:
                    break
                time.sleep(remaining/1e9)
            own()
            began = time.monotonic_ns()
            stamp,engines = read(identity['pid'])
            packet['samples'].append(dict(began_ns=began,ended_ns=time.monotonic_ns(),provider_stamp=stamp,engines=engines))
            deadline = began+PERIOD_NS
    packet['identity_after'] = own()
    return report(packet,identity)
