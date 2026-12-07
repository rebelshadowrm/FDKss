"""Record and verify bounded Windows render-session observations for an owned game."""
import json
import math
from pathlib import Path
import shutil
import subprocess
from threading import Event, Thread
import time

from inspect_job_manager import check_sample_window, series_limits
from isolated_copy_search import checked_binary
from live_actor_query_report import AuditError, digest as valid_digest, fields, load, require
from passive_game_report import equal, regular
from run_sky2_integration import digest


FORMAT = 'fdkss.owned-audio-sessions'
PROBE = 'fdkss_audio_session_probe.exe'
LIMITS = series_limits(5,120,label='owned audio')
SCOPE = 'Sparse owned shared render-session samples and existing mute state'
STARTUP_FORMAT = 'fdkss.owned-startup-audio'
STARTUP_SCOPE = 'Sparse owned shared render-session samples from launch to pre-teardown'
STARTUP_INTERVAL_NS = 200_000_000
STARTUP_GAP_NS = 750_000_000
STARTUP_MAX_SAMPLES = 160
# The shared source sleeps for 200 ms after each helper exits and may already
# be between samples at field entry. Keep a separate deadline for that cadence.
SHARED_LIMITS = dict(sample_count=LIMITS['sample_count'], interval_ms=STARTUP_INTERVAL_NS // 1_000_000,
                     maximum_elapsed_ms=2500)
COUNTERS = (
    'endpoint_count','matched_sessions','active_sessions','cross_process_matches',
    'unavailable_attributions','incomplete_endpoints','known_states','volume_states',
    'muted_sessions','active_volume_states','muted_active_sessions','peak_meters',
)


def stage_input(path):
    path = path.absolute()
    require(path.name.casefold()==PROBE and not any(p.is_junction() or p.is_symlink() for p in path.parents),
            'Expected the Windows audio session probe in a regular directory')
    checked_binary(path)
    return path, digest(path)


def stage_copy(probe, expected, output):
    target = output/PROBE
    shutil.copy2(checked_binary(probe),target)
    require(digest(target)==expected, 'Audio probe bytes changed during staging')
    return target


def validate_sample(value, identity):
    fields(value,'status pid creation_filetime maximum_peak ' + ' '.join(COUNTERS))
    require(value['status']=='recorded' and type(value['pid']) is int and type(value['creation_filetime']) is int and
            value['pid']==identity['pid'] and value['creation_filetime']==identity['creation_filetime'],
            'Audio sample differs from the exact owned process')
    require(all(type(value[key]) is int and 0<=value[key]<=64*512 for key in COUNTERS), 'Invalid audio-session counts')
    endpoints, matched, active = (value[key] for key in ('endpoint_count','matched_sessions','active_sessions'))
    require(endpoints<=64 and value['incomplete_endpoints']<=endpoints and
            matched+value['cross_process_matches']+value['unavailable_attributions']<=512*endpoints and
            active<=value['known_states']<=matched and value['muted_sessions']<=value['volume_states']<=matched and
            value['active_volume_states']<=min(active,value['volume_states']) and
            value['muted_active_sessions']<=min(value['active_volume_states'],value['muted_sessions']) and
            value['peak_meters']<=matched, 'Audio-session counts contradict attribution')
    peak = value['maximum_peak']
    if value['peak_meters']:
        require(type(peak) in (float,int) and 0<=peak<=1 and math.isfinite(peak), 'Invalid normalized audio peak')
    else:
        require(peak is None, 'Audio peak present without a meter')
    return value


def sample(probe, identity):
    began = time.monotonic_ns()
    completed = subprocess.run([str(probe),str(identity['pid']),str(identity['creation_filetime'])],
        capture_output=True,text=True,encoding='utf8',creationflags=subprocess.CREATE_NO_WINDOW,timeout=.5)
    ended = time.monotonic_ns()
    require(completed.returncode==0 and len(completed.stdout)<=4096, 'Owned audio probe refused the sample')
    return dict(began_ns=began,ended_ns=ended,reading=validate_sample(json.loads(completed.stdout),identity))


def require_quiet_startup(value):
    require(not any(value[key] for key in ('incomplete_endpoints','unavailable_attributions','cross_process_matches')) and
            value['matched_sessions']==value['known_states'], 'Startup audio attribution or session state is incomplete')
    active = value['active_sessions']
    if not active or value['muted_active_sessions']==active:
        return
    require(value['peak_meters']==value['matched_sessions'], 'Active startup audio has incomplete meter coverage')
    require(value['maximum_peak']==0, 'Startup audio has a nonzero peak without verified mute for every active session')


class StartupObservation:
    def __init__(self, probe, expected, identity):
        self.probe = probe
        self.stop_event = Event()
        self.packet = dict(format=STARTUP_FORMAT,version=1,scope=STARTUP_SCOPE,probe_sha256=expected,
                           identity=dict(identity),origin_ns=time.monotonic_ns(),samples=[])
        self.thread = Thread(target=self.record,daemon=True)
        self.thread.start()

    def record(self):
        rows = self.packet['samples']
        prior = self.packet['origin_ns']
        try:
            while not self.stop_event.is_set():
                require(len(rows)<STARTUP_MAX_SAMPLES, 'Startup audio sample limit reached')
                row = sample(self.probe,self.packet['identity'])
                rows.append(row)
                require(row['ended_ns']-prior<=STARTUP_GAP_NS, 'Startup audio observation gap exceeded its bound')
                require_quiet_startup(row['reading'])
                prior = row['ended_ns']
                deadline = prior + STARTUP_INTERVAL_NS
                while not self.stop_event.is_set():
                    remaining = deadline - time.monotonic_ns()
                    if remaining <= 0:
                        break
                    self.stop_event.wait(remaining/1e9)
        except (OSError,ValueError,RuntimeError,KeyError,subprocess.TimeoutExpired) as error:
            self.packet['error'] = dict(type=type(error).__name__,message=str(error)[:512])

    def guard(self):
        if 'error' in self.packet:
            raise RuntimeError(self.packet['error']['message'])

    def field_samples(self, origin, guard):
        deadline = origin + SHARED_LIMITS['maximum_elapsed_ms'] * 1_000_000
        while True:
            guard()
            self.guard()
            rows = [row for row in self.packet['samples'] if row['began_ns'] >= origin]
            if len(rows) >= SHARED_LIMITS['sample_count']:
                return rows[:SHARED_LIMITS['sample_count']]
            remaining = deadline - time.monotonic_ns()
            if remaining <= 0 or self.stop_event.is_set():
                raise TimeoutError('Startup stream did not supply the bounded field audio samples')
            self.stop_event.wait(min(.025, remaining/1e9))

    def finish(self):
        self.stop_event.set()
        self.thread.join(STARTUP_GAP_NS/1e9)
        self.packet['stopped_ns'] = time.monotonic_ns()
        if self.thread.is_alive():
            return dict(self.packet,status='failed',samples=self.packet['samples'][:],
                        error=dict(type='TimeoutError',message='Startup audio observer did not stop'))
        if 'error' not in self.packet and digest(self.probe)!=self.packet['probe_sha256']:
            self.packet['error'] = dict(type='ValueError',message='Startup audio probe bytes changed')
        return dict(self.packet,status='failed' if 'error' in self.packet else 'recorded')


def capture(probe, profile, identity, expected, guard, *, startup=None):
    from runtime_status import process_identity

    origin = time.monotonic_ns()
    rows = []
    limits = LIMITS if startup is None else SHARED_LIMITS
    result = dict(format=FORMAT,version=1,status='recorded',scope=SCOPE,probe_sha256=expected,
                  identity=identity,identity_after=None,limits=limits,origin_ns=origin,samples=rows)
    try:
        shared_rows = None
        if startup is not None:
            result['source'] = 'startup'
            owned = {key:identity[key] for key in ('pid','creation_filetime')}
            require(startup.probe==probe and equal(startup.packet['identity'],owned) and
                    startup.packet['probe_sha256']==expected, 'Field audio startup source differs from the owned process')
            shared_rows = startup.field_samples(origin,guard)
        for index in range(limits['sample_count']):
            if index and shared_rows is None:
                time.sleep(limits['interval_ms']/1000)
            guard()
            row = sample(probe,identity) if shared_rows is None else shared_rows[index]
            began,ended = row['began_ns'],row['ended_ns']
            previous = rows[-1]['ended_ns']-origin if rows else None
            check_sample_window(began-origin,ended-origin,previous,limits,label='owned audio')
            rows.append(row)
        result['identity_after'] = process_identity(identity['pid'],profile)
        require(equal(result['identity_after'],identity) and digest(probe)==expected, 'Audio process or probe bytes changed')
    except (OSError,ValueError,RuntimeError,KeyError,subprocess.TimeoutExpired) as error:
        result.update(status='failed',error=dict(type=type(error).__name__,message=str(error)[:512]))
    return result


def audit_startup(folder, expected_hash, identity, probe_sha, launch, observed, work_end, exit_ns):
    packet, sha = load(regular(folder/'startup-audio.json'),limit=256*1024)
    failed = isinstance(packet,dict) and packet.get('status')=='failed'
    fields(packet,'format version scope probe_sha256 identity origin_ns stopped_ns samples status' +
           (' error' if failed else ''))
    owned = {key:identity[key] for key in ('pid','creation_filetime')}
    require(sha==expected_hash and packet['format']==STARTUP_FORMAT and type(packet['version']) is int and
            packet['version']==1 and packet['scope']==STARTUP_SCOPE and packet['status'] in ('recorded','failed') and
            valid_digest(probe_sha) and packet['probe_sha256']==probe_sha and
            digest(checked_binary(folder/PROBE))==probe_sha and equal(packet['identity'],owned),
            'Linked startup audio observation differs')
    if failed:
        error = packet['error']
        fields(error,'type message')
        require(all(isinstance(value,str) and 0<len(value)<=512 for value in error.values()),
                'Invalid startup audio failure')
        raise AuditError(f"Startup audio observer failed with {error['type']}. {error['message']}")
    origin,stopped,rows = packet['origin_ns'],packet['stopped_ns'],packet['samples']
    require(type(origin) is int and type(stopped) is int and launch<=origin<=observed[0] and
            work_end<=stopped<=exit_ns and isinstance(rows,list) and 4<=len(rows)<=STARTUP_MAX_SAMPLES,
            'Startup audio coverage does not bracket the owned work')
    previous = origin
    startup = field = after = 0
    peaks = []
    active = 0
    max_gap = 0
    for index,row in enumerate(rows):
        fields(row,'began_ns ended_ns reading')
        began,ended = row['began_ns'],row['ended_ns']
        require(type(began) is int and type(ended) is int and previous<=began<=ended<=stopped and
                ended-previous<=STARTUP_GAP_NS and (index!=0 or ended-launch<=STARTUP_GAP_NS) and
                (index==0 or began-previous>=STARTUP_INTERVAL_NS),
                'Startup audio sample gap or spacing differs')
        max_gap = max(max_gap,ended-(previous if index else launch))
        previous = ended
        if ended<=observed[0]:
            startup += 1
        elif observed[0]<=began and ended<=observed[1]:
            field += 1
        elif began>=observed[1]:
            after += 1
        reading = validate_sample(row['reading'],owned)
        require_quiet_startup(reading)
        active += int(reading['active_sessions']>0)
        if reading['maximum_peak'] is not None:
            peaks.append(reading['maximum_peak'])
    require(startup>=2 and field>=2 and (work_end==observed[1] or after>=1) and
            work_end-previous<=STARTUP_GAP_NS, 'Startup audio lacks launch, field or native-stage coverage')
    return dict(samples=len(rows),startup_samples=startup,field_samples=field,post_field_samples=after,
                active_samples=active,maximum_reported_peak=max(peaks,default=None),
                maximum_sample_gap_ms=round(max(max_gap,work_end-previous)/1e6,3))


def audit(folder, expected_hash, identity, probe_sha, observed, *, startup_hash=None):
    packet, sha = load(regular(folder/'audio.json'),limit=64*1024)
    shared = isinstance(packet,dict) and 'source' in packet
    fields(packet,'format version status scope probe_sha256 identity identity_after limits origin_ns samples' +
           (' source' if shared else ''))
    limits = packet['limits']
    require(sha==expected_hash and packet['format']==FORMAT and type(packet['version']) is int and packet['version']==1 and
            packet['status']=='recorded' and packet['scope']==SCOPE and valid_digest(probe_sha) and
            packet['probe_sha256']==probe_sha and digest(checked_binary(folder/PROBE))==probe_sha and
            equal(packet['identity'],identity) and equal(packet['identity_after'],identity) and
            (equal(limits,LIMITS) or (shared and equal(limits,SHARED_LIMITS))), 'Linked audio observation differs')
    origin, rows = packet['origin_ns'], packet['samples']
    require(type(origin) is int and observed[0]<=origin<=observed[1] and
            isinstance(rows,list) and len(rows)==limits['sample_count'], 'Invalid owned audio observation interval')
    if shared:
        require(packet['source']=='startup' and valid_digest(startup_hash), 'Missing linked startup audio observation')
        startup, linked_hash = load(regular(folder/'startup-audio.json'),limit=256*1024)
        owned = {key:identity[key] for key in ('pid','creation_filetime')}
        require(linked_hash==startup_hash and isinstance(startup,dict) and startup.get('status')=='recorded' and
                equal(startup.get('identity'),owned) and startup.get('probe_sha256')==probe_sha and
                isinstance(startup.get('samples'),list), 'Linked field audio startup stream differs')
        candidates = [row for row in startup['samples'] if isinstance(row,dict) and
                      type(row.get('began_ns')) is int and row['began_ns']>=origin]
        require(equal(rows,candidates[:limits['sample_count']]), 'Field audio samples differ from the linked startup stream')
    previous = None
    readings = []
    for row in rows:
        fields(row,'began_ns ended_ns reading')
        began, ended = row['began_ns'], row['ended_ns']
        require(type(began) is int and type(ended) is int and origin<=began<=ended<=observed[1],
                'Audio sample falls outside the observation interval')
        check_sample_window(began-origin,ended-origin,previous,limits,label='owned audio')
        previous = ended-origin
        readings.append(validate_sample(row['reading'],identity))
    peaks = [row['maximum_peak'] for row in readings if row['maximum_peak'] is not None]
    return dict(samples=len(readings),active_samples=sum(row['active_sessions']>0 for row in readings),
                all_attributed_active_muted_samples=sum(row['active_sessions']>0 and
                    row['active_sessions']==row['muted_active_sessions'] for row in readings),
                meter_samples=len(peaks),maximum_reported_peak=max(peaks,default=None),
                incomplete_attribution_samples=sum(bool(row['incomplete_endpoints'] or row['unavailable_attributions'] or
                    row['cross_process_matches'] or row['matched_sessions']!=row['known_states']) for row in readings))
