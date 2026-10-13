"""Independent original-Nordics timing words; no engine objects retained."""
import math
import struct
import threading
import time
from application_state import PROFILES, ObservationTransition


def decode(counter,fps,delta):
    if type(counter) is not int or not 0<=counter<=0xffffffff or not math.isfinite(fps) or not 0<=fps<=10000 or not math.isfinite(delta) or not 0<=delta<=60:
        raise ValueError('Invalid bounded native application timing')
    return dict(update_counter=counter,delta_seconds=delta,reported_fps=fps)


def read(process):
    _,root_rva,storage,table=PROFILES['ysx.exe'];base=process.base
    root=process.pointer(base+root_rva)
    if root!=base+storage or process.pointer(root)!=base+table:raise ValueError('Application identity differs')
    counter=struct.unpack('<I',process.read(root+0x30d8,4))[0]
    fps,delta=struct.unpack('<ff',process.read(root+0x30e0,8))
    after=struct.unpack('<I',process.read(root+0x30d8,4))[0]
    if counter!=after:raise ObservationTransition('Application counter advanced during copy')
    if process.pointer(base+root_rva)!=root:raise ValueError('Application root changed')
    return decode(counter,fps,delta)


def bracket(pid,profile,query):
    if profile['executable']!='ysx.exe' or profile['sha256']!=PROFILES['ysx.exe'][0]:raise ValueError('No accepted timing reader')
    from game_live_backend import ProfileProcess
    started=threading.Event();stop=threading.Event();observations=[];errors=[]
    def sample():
        try:
            with ProfileProcess(pid,profile) as process:
                deadline=time.monotonic()+6
                while not stop.is_set() and time.monotonic()<deadline:
                    try: observations.append(read(process));started.set()
                    except ObservationTransition:pass
                    stop.wait(.0005)
        except BaseException as error:errors.append(error);started.set()
    worker=threading.Thread(target=sample);worker.start()
    try:
        if not started.wait(2):raise TimeoutError('Independent timing reader not ready')
        if errors:raise errors[0]
        value=query()
    finally:stop.set();worker.join(7)
    if worker.is_alive():raise TimeoutError('Independent timing reader did not stop')
    if errors:raise errors[0]
    if value not in observations:raise ObservationTransition('API timing tuple not captured in bounded independent sampling')
    return dict(api=value,matching_native=value,independent_samples=len(observations),atomic=False)
