"""Record independently checked game state without screenshots or game mutations.

Uses an existing FDKss attachment and loaded Lua mod. No launch, input, attach,
reload, detach, native game call or memory write is performed by this tool.
"""
import argparse
from datetime import datetime, timezone
import importlib
import json
import math
from pathlib import Path
import sys
import time

from application_state import ObservationTransition, compare
import runtime_status

TIMING_VERSIONS = {None:1,'framework_timing':2,'application_timing':3}


def select_timing(framework, application):
    if type(framework) is not bool or type(application) is not bool or framework and application:
        raise ValueError('Select at most one boolean core timing mode')
    if framework:
        return 'framework_timing'
    if application:
        return 'application_timing'
    return None


def timing_reader(timing):
    if timing not in TIMING_VERSIONS or timing is None:
        raise ValueError('Unknown core timing mode')
    return importlib.import_module(timing)


def utc():
    return datetime.now(timezone.utc).isoformat()


def validate_options(samples, timeout, interval, state_id, profile, with_current_scene=False, scene_identifier=None,
                     with_framework_timing=False, with_application_timing=False):
    if type(samples) is not int or not 2 <= samples <= 120:
        raise ValueError('samples must be 2..120')
    if type(timeout) not in (int,float) or not .1 <= timeout <= 60 or not math.isfinite(timeout):
        raise ValueError('timeout must be .1..60 seconds')
    if type(interval) not in (int,float) or not .05 <= interval <= 5 or not math.isfinite(interval):
        raise ValueError('interval must be .05..5 seconds')
    if state_id is not None:
        slots = {'ysx': 12, 'ysxpn': 12, 'daybreak1': 8,
                 'daybreak2': 6, 'kyoto': 6, 'horizon': 6}.get(profile['id'])
        if slots is None or type(state_id) is not int or not 0 <= state_id < slots:
            raise ValueError('state-id is outside this build\'s independently verified slots')
    if type(with_current_scene) is not bool:raise ValueError('current-scene selection must be boolean')
    timing = select_timing(with_framework_timing,with_application_timing)
    if timing:
        timing_reader(timing).profile_check(profile)
    if with_current_scene or scene_identifier is not None:
        from current_scene import PROFILES,validate
        # Validate profile even with no target, before any process/query access.
        validate(None,profile)
        if scene_identifier is not None:
            validate(dict(kind=PROFILES[profile['id']]['kind'],value=scene_identifier,atomic=False),profile)
    return timing


def check_core(status, before, after, profile):
    if any(type(row.get('owner_thread')) is not int or row['owner_thread']<=0 for row in (before,after)):
        raise AssertionError('Independent Framework owner is invalid')
    if before != after:
        raise ObservationTransition('Framework changed across non-atomic observation')
    updates = status['observation']['updates']
    if updates['thread'] != before['owner_thread'] or status['ready'] is not True:
        raise AssertionError('API owner/progress differs from independent Framework')
    if profile['family'] != 'sky' and any(row[k] is not True for row in (before,after) for k in ('entry_jump','original_tail_matches')):
        raise AssertionError('Independent frame patch differs from accepted core contract')


def checked_sample(profile, query, framework, scalar, with_current_scene=False, timing_bracket=None, *, timing='framework_timing'):
    """Bracket API copies with independent native reads; retry only transitions."""
    from application_state import PROFILES
    if type(with_current_scene) is not bool:raise ValueError('current-scene selection must be boolean')
    if timing_bracket is not None:
        timing_reader(timing).profile_check(profile)
    if with_current_scene:
        from current_scene import validate,compare as compare_scene
        validate(None,profile)
    supported = profile['executable'] in PROFILES
    viewport = profile['id'] == 'kyoto'
    before = dict(framework=framework())
    if supported:
        before['application_state'] = scalar('application_state')
    if viewport:
        before['application_viewport'] = scalar('application_viewport')
    if with_current_scene:before['current_scene']=scalar('current_scene')
    status = runtime_status.capture(query, profile, True, True, with_current_scene)
    if timing_bracket is not None:
        def query_timing():
            section=getattr(runtime_status,timing+'_section')(query,profile,status['observation'])
            status[timing]=section
            return section['snapshot']
        timing_packet=timing_bracket(query_timing)
    after = dict(framework=framework())
    if supported:
        after['application_state'] = scalar('application_state')
    if viewport:
        after['application_viewport'] = scalar('application_viewport')
    if with_current_scene:after['current_scene']=scalar('current_scene')
    check_core(status, before['framework'], after['framework'], profile)
    for key in ('application_state', 'application_viewport'):
        if key in before:
            compare(before[key], status[key]['snapshot'], after[key])
    if with_current_scene:compare_scene(before['current_scene'],status['current_scene']['snapshot'],after['current_scene'],profile)
    value=dict(api=status, independent_before=before, independent_after=after, atomic=False)
    if timing_bracket is not None:
        value[timing+'_comparison']=timing_packet
        check_timing(value,profile,timing)
    return value


def check_timing(evidence,profile,timing='framework_timing'):
    reader = timing_reader(timing)
    reader.profile_check(profile)
    status=evidence['api'];section=status[timing]
    value=reader.validate_packet(evidence[timing+'_comparison'],profile)
    if (status['observation']['capabilities'].get(timing) is not True or
            section['supported'] is not True or section['available'] is not True or
            reader.bits(section['snapshot'],profile)!=reader.bits(value,profile)):
        raise ValueError('Core timing section differs from the exact independent comparison')
    return value


def trace_scope(scene,timing):
    scope=('Non-atomic copied core/state/viewport/stored-scene evidence; exact identifiers imply neither load success nor lifetime' if scene else
           'Non-atomic copied core/state/viewport evidence; no gameplay, save-menu or receiver-lifetime inference')
    if timing:
        clock = 'Application' if timing=='application_timing' else 'Framework'
        scope+=f'; independent {clock} timing copies do not imply owner progress'
    return scope


def compact(sample):
    status = sample['api']
    updates = status['observation']['updates']
    result=dict(owner_thread=updates['thread'], update_count=updates['count'],
                application_state=status['application_state']['snapshot'],
                application_viewport=status['application_viewport']['snapshot'])
    if 'current_scene' in status:result['current_scene']=status['current_scene']['snapshot']
    return result


def record(profile, identity, sample, *, samples=3, timeout=10, interval=.2,
           state_id=None, with_current_scene=False,scene_identifier=None,with_framework_timing=False,with_application_timing=False,
           expected_creation=None, clock=time.monotonic, sleep=time.sleep):
    """Return an evidence receipt on success, timeout or refusal; never hide gaps.

    samples is the number of consecutive matching/progressing observations needed.
    A state-id condition is a numeric equality, never a gameplay/readiness label.
    """
    timing = validate_options(samples, timeout, interval, state_id, profile,with_current_scene,scene_identifier,
                              with_framework_timing,with_application_timing)
    reader = timing_reader(timing) if timing else None
    scene_mode=with_current_scene or scene_identifier is not None
    started = clock()
    result = dict(format='fdkss.game-state-trace', version=TIMING_VERSIONS[timing], game=profile['id'],
                  status='running', started_utc=utc(), observations=[], transitions=[], gaps=[],
                  condition=dict(state_id=state_id, consecutive_samples=samples),
                  scope=trace_scope(scene_mode,timing))
    if scene_mode:
        result['condition'].update(current_scene=True,scene_identifier=scene_identifier)
    if timing:
        result['condition'][timing]=True
        result['limits']=dict(timeout_seconds=timeout,interval_seconds=interval)
    last = None
    streak = 0
    try:
        original = identity()
        result['identity'] = original
        if expected_creation is not None and original['creation_filetime'] != expected_creation:
            raise ValueError('Process creation time differs from requested identity')
        if not original['modules']:
            raise ValueError('No loaded FDKss module; recorder does not attach')
        while clock() - started < timeout:
            # Check both sides of every attempt, including transition gaps.
            if identity() != original:
                raise ValueError('Process/module identity changed during trace')
            try:
                value = sample()
            except ObservationTransition as error:
                if identity() != original:
                    raise ValueError('Process/module identity changed during transition') from error
                gap=dict(elapsed_seconds=round(clock()-started, 4), reason=str(error))
                if reader and isinstance(error,reader.SamplingGap):
                    reader.validate_gap(error.evidence,profile)
                    gap[timing]=error.evidence
                result['gaps'].append(gap)
                streak = 0
            else:
                if identity() != original:
                    raise ValueError('Process/module identity changed during trace')
                current = compact(value)
                if timing:
                    check_timing(value,profile,timing)
                if any(mode!=timing and (mode+'_comparison' in value or mode in value['api'])
                       for mode in TIMING_VERSIONS if mode is not None):
                    raise ValueError('Unexpected timing evidence for the selected core trace')
                if scene_mode:
                    from current_scene import validate
                    section=value['api'].get('current_scene')
                    if (not isinstance(section,dict) or section.get('supported') is not True or
                            section.get('available') is not (section.get('snapshot') is not None)):
                        raise AssertionError('Requested current-scene evidence is missing or unsupported')
                    validate(current['current_scene'],profile)
                elapsed = round(clock()-started, 4)
                result['observations'].append(dict(elapsed_seconds=elapsed, evidence=value))
                if last is not None:
                    if current['owner_thread'] != last['owner_thread'] or current['update_count'] < last['update_count']:
                        raise AssertionError('Owner changed or update count regressed; start a fresh trace after replacement/restart')
                changed = {k: v for k, v in current.items() if k != 'update_count' and (last is None or last[k] != v)}
                if changed:
                    result['transitions'].append(dict(elapsed_seconds=elapsed, values=changed))
                matches = state_id is None or current['application_state'] == dict(state_id=state_id)
                if scene_identifier is not None:
                    matches=matches and current['current_scene'] is not None and current['current_scene']['value']==scene_identifier
                advancing = last is None or current['update_count'] > last['update_count']
                streak = streak + 1 if matches and advancing else 0
                last = current
                if streak >= samples:
                    if clock() - started >= timeout:
                        raise TimeoutError('Final observation completed after the trace deadline')
                    result['status'] = 'passed'
                    break
            # A transition loop is also bounded in count to cap receipt size.
            if len(result['observations']) + len(result['gaps']) >= 240:
                raise TimeoutError('Observation budget exhausted before condition')
            sleep(min(interval, max(0, timeout - (clock()-started))))
        else:
            raise TimeoutError('State/progress condition not reached within trace deadline')
    except (Exception, KeyboardInterrupt) as error:
        result.update(status='failed', error=dict(type=type(error).__name__, message=str(error)))
    result['completed_utc'] = utc()
    result['seconds'] = round(clock() - started, 4)
    result['summary'] = dict(verified_samples=len(result['observations']), transition_gaps=len(result['gaps']),
                             consecutive_matches=streak, last=last)
    return result


def live_record(pid, profile, mod, repo_root, **options):
    from console import execute
    from game_live_backend import capture_framework
    from application_state import capture as state_capture
    from application_viewport import capture as viewport_capture
    scene_mode=options.get('with_current_scene',False) or options.get('scene_identifier') is not None
    if scene_mode:from current_scene import capture as scene_capture
    timing_bracket=None
    timing = select_timing(options.get('with_framework_timing',False),options.get('with_application_timing',False))
    timing_options = dict(timing=timing) if timing=='application_timing' else {}
    if timing:
        reader = timing_reader(timing)
        timing_bracket=lambda query:reader.bracket(pid,profile,query)
    deadline = time.monotonic() + options.get('timeout', 10)

    def query(source):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Trace query deadline exhausted')
        return execute(pid, mod, source, timeout=max(1, int(min(3, remaining)*1000)))

    def scalar(kind):
        readers=dict(application_state=state_capture,application_viewport=viewport_capture)
        if scene_mode:readers['current_scene']=scene_capture
        return readers[kind](pid,profile)

    return record(profile, lambda: runtime_status.process_identity(pid, profile),
                  lambda: checked_sample(profile, query, lambda: capture_framework(pid, profile, repo_root), scalar,scene_mode,timing_bracket,**timing_options),
                  **options)


def summary(result):
    return {key: result[key] for key in ('status', 'game', 'seconds', 'summary', 'error') if key in result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', required=True)
    parser.add_argument('--pid', required=True, type=int)
    parser.add_argument('--creation-filetime', type=int)
    parser.add_argument('--mod', default='RuntimeDiagnostics', help='An already loaded Lua mod')
    parser.add_argument('--repo-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--timeout', type=float, default=10)
    parser.add_argument('--interval', type=float, default=.2)
    parser.add_argument('--state-id', type=int, help='Wait for this numeric ID; no gameplay label inferred')
    parser.add_argument('--current-scene',action='store_true',help='Record a separately supported stored scene identifier with independent memory checks')
    parser.add_argument('--scene-identifier',help='Wait for this exact stored identifier; implies --current-scene, without gameplay/lifetime inference')
    parser.add_argument('--framework-timing',action='store_true',help='Require an independent native Framework timing comparison at each observation')
    parser.add_argument('--application-timing',action='store_true',help='Require independent Application timing on a pinned Nordics attachment')
    parser.add_argument('--output', required=True, type=Path, help='New private JSON receipt; never overwritten')
    args = parser.parse_args()
    from run_game_tests import select_profile
    try:
        profile = select_profile(args.game, 'core-lifecycle')
        validate_options(args.samples, args.timeout, args.interval, args.state_id, profile,args.current_scene,args.scene_identifier,
                         args.framework_timing,args.application_timing)
        if sys.platform != 'win32' or not 0 < args.pid <= 0xffffffff:
            raise ValueError('Windows and positive bounded PID required')
        # Reserve before observing so an existing receipt cannot be overwritten.
        with args.output.open('x', encoding='utf8') as output:
            result = live_record(args.pid, profile, args.mod, args.repo_root,
                                 samples=args.samples, timeout=args.timeout, interval=args.interval,
                                 state_id=args.state_id, with_current_scene=args.current_scene,scene_identifier=args.scene_identifier,
                                 with_framework_timing=args.framework_timing,with_application_timing=args.application_timing,
                                 expected_creation=args.creation_filetime)
            output.write(json.dumps(result, indent=2, allow_nan=False)+'\n')
    except (ValueError, OSError) as error:
        print(json.dumps(dict(status='refused', error=str(error))))
        return 2
    print(json.dumps(summary(result), indent=2))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
