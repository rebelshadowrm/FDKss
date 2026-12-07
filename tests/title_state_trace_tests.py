"""Synthetic passive title traces; no game files, injection or screenshots."""
import copy
import math
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import sys
import unittest
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from application_state import PROFILES,ObservationTransition
from title_state_trace import BOUNDS,record,checked_sample,validate_options


def profile(game='horizon'):
    exe=BOUNDS[game][0]
    return dict(id=game,executable=exe,sha256=PROFILES[exe][0])


def packet(frames=1,phase=7,app=4,position=0):
    title=None if frames is None else dict(stack_position=position,state_id=phase,requested_state_id=phase,frame_count=frames)
    side=dict(application=dict(state_id=app),title=title)
    return dict(before=copy.deepcopy(side),after=copy.deepcopy(side),atomic=False)


class Clock:
    def __init__(self):self.now=0
    def time(self):return self.now
    def sleep(self,n):self.now+=n


class TraceTests(unittest.TestCase):
    def run_trace(self,values,**kw):
        clock=Clock();values=iter(values);last=[packet(None)]
        def sample():
            try:last[0]=next(values)
            except StopIteration:pass
            if isinstance(last[0],Exception):raise last[0]
            return last[0]
        return record(profile(),lambda:dict(creation_filetime=9),sample,clock=clock.time,sleep=clock.sleep,**kw)

    def test_absence_is_recorded_without_condition_or_readiness_claim(self):
        r=self.run_trace([packet(None,app=3)],samples=3)
        self.assertEqual(r['status'],'recorded');self.assertEqual(r['summary']['missing_or_inactive_title'],3)
        self.assertEqual(r['summary']['consecutive_matches'],0)

    def test_phase_condition_requires_consecutive_advancing_same_context(self):
        r=self.run_trace([packet(1),packet(1),packet(2),packet(3)],samples=2,phase_id=7,application_state_id=4)
        self.assertEqual(r['status'],'condition-met');self.assertEqual(len(r['observations']),4)
        r=self.run_trace([packet(10),packet(1),packet(2)],samples=2,phase_id=7,timeout=.5)
        self.assertEqual(r['status'],'timed-out')

    def test_context_changes_and_pending_requests_cannot_shortcut_streak(self):
        pending=packet(2);pending['before']['title']['requested_state_id']=8;pending['after']['title']['requested_state_id']=8
        r=self.run_trace([packet(1),pending,packet(3,position=1),packet(4,position=1)],samples=2,phase_id=7)
        self.assertEqual(r['status'],'condition-met');self.assertEqual(len(r['observations']),4)
        r=self.run_trace([packet(1),packet(2,app=3)],samples=2,phase_id=7,application_state_id=4,timeout=.5)
        self.assertEqual(r['status'],'timed-out')

    def test_transitions_reset_streak_and_count_bound_stops_zero_time_callback(self):
        r=self.run_trace([packet(1),ObservationTransition('replaced'),packet(2),packet(3)],samples=2,phase_id=7)
        self.assertEqual(r['status'],'condition-met');self.assertEqual(r['summary']['transition_gaps'],1)
        r=record(profile(),lambda:{},lambda:(_ for _ in ()).throw(ObservationTransition('moving')),
                 clock=lambda:0,sleep=lambda _:None)
        self.assertEqual(r['status'],'timed-out');self.assertEqual(len(r['gaps']),240)

    def test_missing_title_is_not_a_phase_match_and_refusals_are_not_retried(self):
        r=self.run_trace([packet(None)],phase_id=7,timeout=.5)
        self.assertEqual(r['status'],'timed-out');self.assertGreater(r['summary']['missing_or_inactive_title'],0)
        r=self.run_trace([ValueError('unknown build body')])
        self.assertEqual(r['status'],'refused');self.assertEqual(r['error']['message'],'unknown build body')
        self.assertEqual(r['observations'],[])

    def test_identity_replacement_even_on_transition_and_mutable_identity_refuse(self):
        ids=iter([dict(creation_filetime=9),dict(creation_filetime=9),dict(creation_filetime=10)])
        r=record(profile(),lambda:next(ids),lambda:(_ for _ in ()).throw(ObservationTransition('moving')))
        self.assertEqual(r['status'],'refused')
        identity=dict(creation_filetime=9)
        def sample():identity['creation_filetime']=10;return packet()
        r=record(profile(),lambda:identity,sample)
        self.assertEqual(r['status'],'refused');self.assertEqual(r['identity']['creation_filetime'],9)
        r=record(profile(),lambda:dict(creation_filetime=9),lambda:self.fail('sample after mismatched creation'),expected_creation=10)
        self.assertEqual(r['status'],'refused')

    def test_late_final_observation_cannot_meet_condition(self):
        clock=Clock();calls=[0]
        def sample():calls[0]+=1;clock.now+=.6;return packet(calls[0])
        r=record(profile(),lambda:{},sample,samples=2,phase_id=7,timeout=1,clock=clock.time,sleep=clock.sleep)
        self.assertEqual(r['status'],'timed-out');self.assertGreaterEqual(r['seconds'],1)

    def test_brackets_expose_transitions_and_scalar_refusals(self):
        app=lambda:dict(snapshot=dict(state_id=4));states=iter([packet(1)['before']['title'],None])
        with self.assertRaises(ObservationTransition):checked_sample(profile(),app,lambda:next(states))
        for mutate in [lambda p:p.update(atomic=True),lambda p:p['after']['title'].update(frame_count=True),
                       lambda p:p['after']['title'].update(state_id=45),lambda p:p['after'].update(application={'state_id':True})]:
            value=packet();mutate(value);r=self.run_trace([value]);self.assertEqual(r['status'],'refused')

    def test_exact_build_and_options_refuse_before_access(self):
        for game,(exe,phases,positions,slots) in BOUNDS.items():
            p=profile(game);validate_options(p,2,1,.1,phases-1,slots-1)
            for phase in (True,-1,phases):
                with self.assertRaises(ValueError):validate_options(p,2,1,.1,phase,None)
        bad=profile();bad['sha256']='0'*64
        with self.assertRaises(ValueError):record(bad,lambda:self.fail('identity after unknown build'),lambda:None)
        for key,value in [('samples',True),('samples',121),('timeout',math.nan),('timeout',61),('interval',0),('application_state_id',4)]:
            options=dict(samples=2,timeout=1,interval=.1,phase_id=None,application_state_id=None);options[key]=value
            with self.assertRaises(ValueError):validate_options(profile(),**options)

    def test_live_dispatch_uses_each_own_reader_and_cli_preserves_existing_receipt(self):
        from title_state_trace import live_record,main
        for game,name in [('daybreak1','capture'),('daybreak2','capture_daybreak2'),('horizon','capture_horizon'),('kyoto','capture_kyoto')]:
            clock=Clock()
            with patch('runtime_status.process_identity',return_value={'creation_filetime':9}),patch('application_state.capture',return_value={'snapshot':{'state_id':1}}),\
                 patch('title_phase.'+name,side_effect=[packet(n,phase=1)['after']['title'] for n in range(1,5)]) as reader:
                r=live_record(10,profile(game),samples=2,phase_id=1,application_state_id=1,clock=clock.time,sleep=clock.sleep)
            self.assertEqual(r['status'],'condition-met');self.assertEqual(reader.call_count,4)
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'existing.json';output.write_text('original')
            args=['trace','--game','horizon','--pid','10','--output',str(output)]
            with patch('sys.argv',args),patch('sys.platform','win32'),patch('title_state_trace.live_record',side_effect=AssertionError('observed before file refusal')),redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(),2)
            self.assertEqual(output.read_text(),'original');self.assertEqual(json.loads(stdout.getvalue())['status'],'refused')


if __name__=='__main__':unittest.main()
