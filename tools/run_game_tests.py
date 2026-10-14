"""Shared, profile-bound fresh-process tests. Unsupported scenarios refuse before launch."""
import argparse
from datetime import datetime, timezone
import json
import os
import re
import shutil
from pathlib import Path
import sys
import time
import uuid

from run_sky2_integration import Runner as SkyRunner, digest, inventory

CORE_LUA = """return '{"build_sha256":"'..fdk.call('game.build_sha256')..
'","capabilities":'..fdk.call('game.capabilities')..',"updates":'..
fdk.call('game.update_info')..',"mods":'..fdk.call('game.mod_names')..
',"probe":{"generation":"'..integration_probe.generation..'","starts":'..
integration_probe.starts..',"updates":'..integration_probe.updates..
',"timers":'..integration_probe.timers..'}}'"""


def select_profile(game, scenario, registry=None):
    if (game, scenario) not in (('sky2', 'saved-field'), ('sky2', 'core-lifecycle'), ('ysx', 'core-lifecycle'), ('sky1', 'core-lifecycle'), ('ysxpn', 'core-lifecycle'), ('daybreak1', 'core-lifecycle'), ('daybreak2', 'core-lifecycle'), ('kyoto', 'core-lifecycle'), ('horizon', 'core-lifecycle')):
        raise ValueError('No implemented autonomous adapter/scenario for ' + str(game) + '/' + str(scenario))
    registry = registry or json.loads(Path(__file__).with_name('game_test_profiles.json').read_text())
    matches = [p for p in registry['profiles'] if p['id'] == game]
    if len(matches) != 1 or not matches[0]['verified_core_adapter'] or scenario not in matches[0]['autonomous_scenarios']:
        raise ValueError('No accepted autonomous adapter/scenario for ' + game + '/' + scenario)
    return matches[0]


def validate_core(state, independent, profile, generation):
    if state['build_sha256'] != profile['sha256']: raise AssertionError('Console build mismatch')
    if any(state['capabilities'].get(k) is not profile['actor_api'] for k in ('engine_properties', 'actor_api', 'vm_api')):
        raise AssertionError('Profile capability boundary changed')
    u, p = state['updates'], state['probe']
    expected_source = 'fdk.application.update' if profile['family'] == 'sky' else 'fdk.framework.frame'
    if u['source'] != expected_source or u['thread'] != independent['owner_thread'] or u['count'] <= 0:
        raise AssertionError('Independent Framework owner/update mismatch')
    if p['generation'] != generation or p['starts'] != 1 or p['updates'] <= 0 or p['timers'] != 1:
        raise AssertionError('Probe lifecycle/timer mismatch')
    if 'IntegrationProbe' not in state['mods']: raise AssertionError('Probe not registered')
    if profile['family'] != 'sky' and (not independent['entry_jump'] or not independent['original_tail_matches']):
        raise AssertionError('Frame patch contract differs')


class Runner(SkyRunner):
    def __init__(self, args, backend, profile, command=None):
        super().__init__(args, backend, command)
        self.profile = profile
        self.generations = []
        self.save_isolation = None
        self.result.update(game=profile['id'], scenario=args.scenario_name,
                           scope='Profile-scoped startup/core lifecycle; Sky2 additionally validates a copied known-save identity',
                           startup_transitions=[], optimizations={
                               'save_loading_safe': {'verified': False, 'reason': 'No independently accepted title/menu predicate'},
                               'logo_skip': {'verified': False, 'implemented': False},
                               'native_save_load': {'verified': False, 'implemented': False}})

    def observe(self, transition, evidence):
        self.result['startup_transitions'].append(dict(transition=transition,
            utc=datetime.now(timezone.utc).isoformat(), elapsed_seconds=round(time.monotonic()-self.started, 4), evidence=evidence))

    def bind_ready(self):
        value = super().bind_ready()
        if value: self.observe('fresh-process-readable', value)
        return value

    def source_requirements(self):
        if self.profile['family'] == 'sky':
            return super().source_requirements() + ('src/windows/sky1.cpp', 'include/fdkss/sky1_actor_types.inc')
        return ('tools/console.py', 'tools/verify_framework_restoration.py', 'src/windows/framework_profiles.h')

    def preflight(self):
        if getattr(self.args,'with_scene_loads',False):
            settings=Path(os.environ['LOCALAPPDATA'])/'Falcom/YsX/settings.yaml'
            text=settings.read_text(encoding='utf8')
            coop=re.findall(r'^  coop_enable:\s*(\S+)\s*$',text,re.MULTILINE)
            if coop!=['false']: raise ValueError('Original Nordics baseline requires verified co-op disabled configuration')
            self.result['baseline_coop']=dict(enabled=False,settings_sha256=digest(settings))
        if getattr(self.args, 'resume_latest', False):
            if not getattr(self.args, 'isolate_saves', False):
                raise ValueError('Resume testing requires save isolation')
            resume = self.profile.get('resume_latest', {})
            flag = resume.get('argument')
            if not resume.get('pinned_string_verified') or flag not in ('-latest', '-resume_latest'):
                raise ValueError('Resume switch not verified in the pinned executable')
            if (flag.encode('ascii')+b'\0') not in Path(self.args.executable).read_bytes():
                raise ValueError('Pinned resume switch absent')
            self.backend.launch_arguments = [flag]
            self.result['launch_arguments'] = [flag]
            self.result['optimizations']['builtin_resume'] = dict(argument=flag, gameplay_verified=False,
                scope='Built-in startup request; scenario assertions separately establish loaded gameplay')
        fixture = getattr(self.args, 'save_fixture', None)
        if fixture is not None and (not getattr(self.args, 'isolate_saves', False) or self.args.scenario_name != 'core-lifecycle'):
            raise ValueError('Separate fixture requires isolated core-lifecycle; saved-field retains its exact inventory contract')
        if self.args.scenario_name == 'saved-field':
            super().preflight()
            if getattr(self.args,'isolate_saves',False):
                from sky2_live_backend import running
                from game_test_saves import SaveIsolation
                if running(self.profile['executable']):raise ValueError('Existing game prevents save isolation')
                self.save_isolation=SaveIsolation(self.save_root,self.output)
                self.save_isolation.activate()
            return
        self.scenario = json.loads(Path(self.args.scenario).read_text())
        if (self.scenario.get('format'), self.scenario.get('version'), self.scenario.get('game'), self.scenario.get('kind'), self.scenario.get('build_sha256')) != ('fdkss.core-scenario', 1, self.profile['id'], 'core-lifecycle', self.profile['sha256']):
            raise ValueError('Scenario/build mismatch')
        if not self.save_root.is_dir(): raise ValueError('Save root missing')
        self.before = inventory(self.save_root)
        self.prepare_stage(self.profile['sha256'], dict(scenario_sha256=digest(self.args.scenario)))
        self.write_probe()
        if getattr(self.args,'with_application_viewport',False):
            shutil.copytree(self.repo/'examples/Mods/ViewportObserver',self.stage/'Mods/ViewportObserver')
        if getattr(self.args, 'with_diagnostics', False):
            shutil.copytree(self.repo/'examples/Mods/RuntimeDiagnostics', self.stage/'Mods/RuntimeDiagnostics')
        if getattr(self.args, 'with_application_state', False):
            shutil.copytree(self.repo/'examples/Mods/ApplicationStateObserver', self.stage/'Mods/ApplicationStateObserver')
        if getattr(self.args, 'with_scene_loads', False):
            shutil.copytree(self.repo/'examples/Mods/SceneLoadJournal', self.stage/'Mods/SceneLoadJournal')
        if getattr(self.args,'native_clock',None):
            shutil.copytree(self.repo/'examples/Mods/NativeClock',self.stage/'Mods/NativeClock')
            native=self.stage/'Mods/NativeClock/Native'; native.mkdir(exist_ok=True)
            shutil.copy2(self.args.native_clock,native/'main.dll')
            (self.stage/'Mods/NativeClock/enabled.txt').write_text('')
            self.result['native_clock_sha256']=digest(native/'main.dll')
        if getattr(self.args, 'isolate_saves', False):
            from sky2_live_backend import running
            if running(self.profile['executable']): raise ValueError('Existing game prevents save isolation')
            from game_test_saves import SaveIsolation
            self.save_isolation = SaveIsolation(self.save_root, self.output, fixture)
            self.save_isolation.activate()
            self.result['inputs']['test_save_fixture'] = self.save_isolation.fixture_before

    def restore_save_isolation(self):
        if self.save_isolation is None: return
        from sky2_live_backend import running
        if running(self.profile['executable']):
            raise ValueError('Game still running; protected originals retained at '+str(self.save_isolation.original))
        self.result['cleanup']['save_isolation'] = self.save_isolation.restore()

    def write_probe(self):
        token = uuid.uuid4().hex
        self.generations.append(token)
        source = '''integration_probe={generation="%s",starts=0,updates=0,timers=0}
fdk.on("start",function() integration_probe.starts=integration_probe.starts+1; print("INTEGRATION|start|%s") end)
fdk.on("update",function() integration_probe.updates=integration_probe.updates+1 end)
fdk.delay(0.05,function() integration_probe.timers=integration_probe.timers+1 end)
fdk.on("stop",function() print("INTEGRATION|stop|%s") end)
''' % (token, token, token)
        (self.stage/'Mods/IntegrationProbe/Scripts/main.lua').write_text(source)
        return token

    def state(self):
        return super().state() if self.args.scenario_name == 'saved-field' else json.loads(self.query(CORE_LUA))

    def restoration_command(self, verify=False):
        if self.profile['family'] == 'sky': return super().restoration_command(verify)
        return [sys.executable, self.repo/'tools/verify_framework_restoration.py', self.output/'identity.json', self.originals] + (['--verify'] if verify else [])

    def capture_originals(self):
        if self.args.scenario_name == 'saved-field':
            super().capture_originals()
        else:
            def focus_ready():
                try:
                    self.backend.focus(); return True
                except RuntimeError as error:
                    if any(message in str(error) for message in ('Game window unavailable or ambiguous', 'Genuine foreground activation failed')): return False
                    raise
                except OSError as error:
                    if getattr(error, 'winerror', None) in (24, 299): return False
                    raise
            self.poll(focus_ready, bool, 10)
            def attempt():
                try:
                    self.run_command(self.restoration_command(), limit=8)
                    return True
                except RuntimeError as error:
                    if 'Framework owner/root is not ready for a baseline' in str(error): return False
                    raise
                except OSError as error:
                    if getattr(error, 'winerror', None) in (24, 299): return False
                    raise
            self.poll(attempt, bool, 15)
        baseline = json.loads(self.originals.read_text())
        self.observe('original-engine-contract-ready', baseline)

    def restoration_pending(self, error):
        return super().restoration_pending(error) if self.profile['family'] == 'sky' else 'Complete original frame body is not restored' in str(error)

    def attach(self):
        super().attach()
        if self.args.scenario_name == 'core-lifecycle':
            self.ready_probe()
        else:
            state, independent = self.state(), self.backend.framework()
            if state['updates']['source'] != 'fdk.application.update' or state['updates']['thread'] != independent['owner_thread']:
                raise AssertionError('Independent Sky2 owner mismatch')
            self.observe('engine-owner-update-ready', dict(api=state, independent=independent))

    def ready_probe(self):
        self.backend.focus()
        state = self.poll(self.state, lambda s: s['probe']['generation'] == self.generations[-1] and s['probe']['starts'] == 1 and s['probe']['timers'] == 1 and s['probe']['updates'] > 0, 10)
        independent = self.backend.framework()
        validate_core(state, independent, self.profile, self.generations[-1])
        self.observe('core-owner-lifecycle-and-timer-ready', dict(api=state, independent=independent))
        if getattr(self.args, 'with_diagnostics', False):
            def sample(): return json.loads(self.query('return diagnostics_snapshot()', 'RuntimeDiagnostics'))
            value=self.poll(sample, lambda s: s['samples'] > 0 and s['updates'] > 0, 5)
            if value['build_sha256'] != self.profile['sha256'] or value['owner']['thread'] != independent['owner_thread']:
                raise AssertionError('Diagnostics mod build/owner mismatch')
            if value['observed_delta_seconds'] <= 0:
                raise AssertionError('Diagnostics did not receive advancing engine deltas')
            self.result.setdefault('representative_mod_samples', []).append(value)
            def status_sample():
                from application_state import capture, compare, ObservationTransition
                supported=self.profile['family']!='sky'
                try:
                    before=capture(self.backend.child.pid,self.profile) if supported else None
                    viewport_before=None
                    if self.profile['id']=='kyoto':
                        from application_viewport import capture as viewport_capture
                        viewport_before=viewport_capture(self.backend.child.pid,self.profile)
                    status=json.loads(self.run_command([sys.executable,self.repo/'tools/runtime_status.py',
                        '--game',self.profile['id'],'--pid',self.backend.child.pid,'--mod','RuntimeDiagnostics',
                        '--application-state','--application-viewport'],limit=13))
                    if supported:
                        after=capture(self.backend.child.pid,self.profile)
                        compare(before,status['application_state']['snapshot'],after)
                        status['independent_application_state']=dict(before=before,after=after)
                    elif status['application_state']['supported']:
                        raise AssertionError('Unsupported Sky application state was promoted')
                    if viewport_before is not None:
                        viewport_after=viewport_capture(self.backend.child.pid,self.profile)
                        compare(viewport_before,status['application_viewport']['snapshot'],viewport_after)
                        status['independent_application_viewport']=dict(before=viewport_before,after=viewport_after)
                    elif status['application_viewport']['supported']:
                        raise AssertionError('Unsupported viewport profile was promoted')
                    return status
                except ObservationTransition as error:
                    self.observe('status-state-transition',dict(reason=str(error)))
                    return None
            status=self.poll(status_sample,lambda s:s is not None,12)
            if not status['ready'] or status['observation']['updates']['thread']!=independent['owner_thread']:
                raise AssertionError('Runtime status tool did not match independent owner/readiness')
            self.result.setdefault('runtime_status_samples',[]).append(status)
        if getattr(self.args,'with_inspector',False):
            from application_state import capture,compare,ObservationTransition
            def inspector_sample():
                try:
                    before=capture(self.backend.child.pid,self.profile)
                    viewport_before=None
                    if self.profile['id']=='kyoto':
                        from application_viewport import capture as viewport_capture
                        viewport_before=viewport_capture(self.backend.child.pid,self.profile)
                    raw=self.run_command([sys.executable,self.repo/'tools/inspector.py',self.backend.child.pid,
                        '--mod','RuntimeDiagnostics','--smoke-test'],limit=20)
                    value=json.loads(raw)
                    if value['format']!='fdkss.inspector-smoke' or value['game']!=self.profile['id']:
                        raise AssertionError('Inspector profile/receipt mismatch')
                    snapshot=value['snapshot']
                    if snapshot['observation']['updates']['thread']!=independent['owner_thread']:
                        raise AssertionError('Inspector owner differs from independent memory')
                    after=capture(self.backend.child.pid,self.profile)
                    compare(before,snapshot['application_state']['snapshot'],after)
                    value['independent_state']=dict(before=before,after=after)
                    if viewport_before is not None:
                        viewport_after=viewport_capture(self.backend.child.pid,self.profile)
                        compare(viewport_before,snapshot['application_viewport']['snapshot'],viewport_after)
                        value['independent_viewport']=dict(before=viewport_before,after=viewport_after)
                    return value
                except ObservationTransition as error:
                    self.observe('inspector-state-transition',dict(reason=str(error)))
                    return None
            value=self.poll(inspector_sample,lambda s:s is not None,25)
            self.result.setdefault('inspector_samples',[]).append(value)
        if getattr(self.args,'native_clock',None):
            lua="""local elapsed,frames,pre,post,engine_thread=fdk.invoke('native.clock'); local callback_thread=fdk.invoke('native.clock_callback_thread'); return '{"elapsed":'..elapsed..',"frames":'..frames..',"pre":'..pre..',"post":'..post..',"engine_thread":'..engine_thread..',"callback_thread":'..callback_thread..'}'"""
            value=self.poll(lambda:json.loads(self.query(lua,'NativeClock')),lambda s:s['frames']>0,5)
            if value['callback_thread']!=independent['owner_thread'] or value['elapsed']<=0:
                raise AssertionError('NativeClock callback thread/delta mismatch')
            self.result.setdefault('native_clock_samples',[]).append(value)

    def load(self):
        if self.args.scenario_name == 'saved-field':
            if not getattr(self.args, 'resume_latest', False):
                self.observe('save-menu-fallback-start', dict(predicate_verified=False, delay_seconds=self.scenario['title_settle_seconds'], maximum_inputs=5))
            super().load()
            self.observe('known-save-state-verified', self.result['samples'])
            if getattr(self.args, 'resume_latest', False):
                self.result['optimizations']['builtin_resume']['gameplay_verified'] = True
            return
        samples = []
        for _ in range(2):
            state, independent = self.state(), self.backend.framework()
            validate_core(state, independent, self.profile, self.generations[-1])
            samples.append(dict(api=state, independent=independent))
            time.sleep(min(.3, self.remaining()))
        a, b = [x['api'] for x in samples]
        if b['updates']['count'] <= a['updates']['count'] or b['probe']['updates'] <= a['probe']['updates'] or b['updates']['thread'] != a['updates']['thread']:
            raise AssertionError('Owner updates did not advance stably')
        self.result['samples'] = samples
        if getattr(self.args, 'with_scene_loads', False): self.scene_load_sample()
        if getattr(self.args, 'with_application_state', False): self.application_state_sample()
        self.write_probe()
        # One mutation; timeout never permits replay. Reconcile using generation evidence.
        self.run_command([self.injector, self.backend.child.pid, self.dll, '--reload'], limit=18)
        self.ready_probe()
        if getattr(self.args, 'with_scene_loads', False): self.scene_load_sample()
        if getattr(self.args, 'with_application_state', False): self.application_state_sample()
        self.result['assertions'] = ['pinned-build', 'independent-framework-owner', 'profile-capability-boundaries', 'advancing-owner-updates', 'start-and-owned-timer', 'reload-new-generation']
        if getattr(self.args,'with_scene_loads',False): self.result['assertions'].append('known-save-native-scene-load-copy-and-Lua-journal')

    def scene_load_sample(self):
        from scene_loads import capture
        expected=self.args.expected_scene_path
        def observation():
            raw=self.query("local s=fdk.scene_load_snapshot(); return s and ('{\"sequence\":'..s.sequence..',\"path\":'..string.format('%q',s.path)..',\"succeeded\":'..tostring(s.succeeded)..'}') or 'null'")
            value=json.loads(raw)
            if not value or value['path']!=expected or not value['succeeded']: return None
            before=capture(self.backend.child.pid,self.profile)
            journal=json.loads(self.query('return scene_load_journal_status()','SceneLoadJournal'))
            after=capture(self.backend.child.pid,self.profile)
            if before!=after or after['path']!=value['path']: return None
            if not journal or journal['path']!=value['path'] or journal['sequence']!=value['sequence'] or not journal['succeeded']: return None
            state=self.application_state_sample()
            if state!=dict(state_id=4):
                self.observe('known-scene-loaded-initialization-in-progress',dict(state=state,path=value['path']))
                return None
            return dict(api=value,independent=after,journal=journal)
        value=self.poll(observation,lambda s:s is not None,40)
        if self.query("return tostring(not pcall(fdk.scene_load_snapshot,1) and not pcall(fdk.invoke,'engine.scene_load',1))")!='true':
            raise AssertionError('Scene load arguments accepted')
        if self.query("local a=fdk.scene_load_snapshot(); local path=a.path; a.path='changed copied table'; return tostring(fdk.scene_load_snapshot().path==path)")!='true':
            raise AssertionError('Lua table mutation changed scene observation')
        self.result.setdefault('scene_load_samples',[]).append(value)
        self.observe('known-save-native-scene-copy-verified',value)

    def application_state_sample(self):
        from application_state import capture, compare, ObservationTransition
        def sample():
            try:
                before = capture(self.backend.child.pid, self.profile)
                raw = self.query("local s=fdk.application_state_snapshot(); return s and ('{\"state_id\":'..s.state_id..'}') or 'null'")
                value = json.loads(raw)
                after = capture(self.backend.child.pid, self.profile)
                compare(before, value, after)
                return dict(before=before, api=value, after=after)
            except ObservationTransition as error:
                self.observe('non-atomic-state-transition', dict(reason=str(error)))
                return None
        accepted = self.poll(sample, lambda s: s is not None, 4)
        refused = json.loads(self.query("return tostring(not pcall(fdk.application_state_snapshot, 1) and not pcall(fdk.invoke, 'engine.application_state', 1))"))
        if refused is not True: raise AssertionError('Application-state extra arguments were accepted')
        if json.loads(self.query("return fdk.call('game.capabilities')"))['application_state'] is not True:
            raise AssertionError('Application state capability missing')
        self.result.setdefault('application_state_samples', []).append(accepted)
        if getattr(self.args,'with_application_viewport',False): self.application_viewport_sample()
        return accepted['api']

    def application_viewport_sample(self):
        from application_viewport import capture
        from application_state import compare, ObservationTransition
        def sample():
            try:
                before=capture(self.backend.child.pid,self.profile)
                value=json.loads(self.query("local s=fdk.application_viewport_snapshot(); if not s then return 'null' end; return '{\"x\":'..s.x..',\"y\":'..s.y..',\"width\":'..s.width..',\"height\":'..s.height..'}'"))
                after=capture(self.backend.child.pid,self.profile)
                compare(before,value,after)
                return dict(before=before,api=value,after=after)
            except ObservationTransition as error:
                self.observe('viewport-transition',dict(reason=str(error)))
                return None
        accepted=self.poll(sample,lambda s:s is not None and s['api'] is not None,5)
        if self.query("return tostring(not pcall(fdk.application_viewport_snapshot,1) and not pcall(fdk.invoke,'engine.application_viewport',1))")!='true':
            raise AssertionError('Viewport extra arguments accepted')
        if json.loads(self.query("return fdk.call('game.capabilities')"))['application_viewport'] is not True:
            raise AssertionError('Viewport capability missing')
        self.result.setdefault('application_viewport_samples',[]).append(accepted)
        def observer():return json.loads(self.query('return viewport_observation()','ViewportObserver'))
        value=self.poll(observer,lambda s:s is not None and s['observations']>0,5)
        snapshot={key:value[key] for key in ('x','y','width','height')}
        # Cached observer values must agree with the independently sampled stable fixture.
        if snapshot!=accepted['api']:
            raise AssertionError('Viewport observer differs from independently verified rectangle')
        self.result.setdefault('viewport_observer_samples',[]).append(value)

    def cleanup(self):
        restored = super().cleanup()
        if self.args.scenario_name == 'core-lifecycle' and self.attached:
            try:
                logs = '\n'.join(p.read_text(encoding='utf8', errors='replace') for p in self.stage.rglob('*.log'))
                for token in self.generations:
                    for event in ('start', 'stop'):
                        if logs.count('INTEGRATION|' + event + '|' + token) != 1:
                            raise AssertionError('Lifecycle log missing/duplicated ' + event + ' ' + token)
                self.result['cleanup']['lifecycle_stopped_once_per_generation'] = True
                if getattr(self.args,'with_scene_loads',False):
                    if logs.count('SceneLoadJournal stopped')!=len(self.generations):
                        raise AssertionError('Scene journal lifecycle mismatch')
                    self.result['cleanup']['scene_load_journal_stopped']=True
                if getattr(self.args, 'with_diagnostics', False):
                    for event in ('start', 'stop'):
                        if logs.count('RuntimeDiagnostics '+event+' '+self.profile['sha256']) != len(self.generations):
                            raise AssertionError('Diagnostics lifecycle log mismatch')
                    self.result['cleanup']['representative_mod_stopped'] = True
                if getattr(self.args,'native_clock',None):
                    for event in ('started','stopped'):
                        if logs.count('NativeClock '+event)!=len(self.generations):
                            raise AssertionError('NativeClock lifecycle log mismatch')
                    self.result['cleanup']['native_clock_stopped']=True
                if getattr(self.args, 'with_application_state', False):
                    if logs.count('ApplicationStateObserver: state ') < len(self.generations):
                        raise AssertionError('Application-state observer did not deliver initial copied observations')
                    if logs.count('ApplicationStateObserver stopped') != len(self.generations):
                        raise AssertionError('Application-state observer stop mismatch')
                    self.result['cleanup']['application_state_observer_stopped'] = True
                if getattr(self.args,'with_application_viewport',False):
                    if logs.count('ViewportObserver stopped')!=len(self.generations):
                        raise AssertionError('Viewport observer stop mismatch')
                    self.result['cleanup']['viewport_observer_stopped']=True
            except Exception as error:
                self.result['cleanup']['errors'].append(str(error)); restored = False
        self.observe('cleanup-complete', self.result['cleanup'])
        return restored


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--game')
    parser.add_argument('--scenario', dest='scenario_name')
    parser.add_argument('--scenario-file', dest='scenario', type=Path)
    for flag in ('executable', 'save-root', 'bin-dir', 'output'):
        parser.add_argument('--'+flag, type=Path)
    parser.add_argument('--repo-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--timeout', type=float, default=90)
    parser.add_argument('--with-diagnostics', action='store_true', help='Validate the RuntimeDiagnostics example in the isolated core stage')
    parser.add_argument('--with-inspector',action='store_true',help='Validate the hidden non-Sky copied-runtime inspector; requires --with-diagnostics')
    parser.add_argument('--with-application-state', action='store_true', help='Compare copied state on a separately supported non-Sky build with independent memory')
    parser.add_argument('--with-application-viewport',action='store_true',help='Compare Kyoto presentation rectangle with independent memory; requires --with-application-state')
    parser.add_argument('--isolate-saves', action='store_true', help='Run against copied save files and restore the protected original directory after exit')
    parser.add_argument('--resume-latest', action='store_true', help='Use the pinned built-in resume switch; requires isolated saves and separate gameplay assertions')
    parser.add_argument('--save-fixture', type=Path, help='Copy this private save directory instead of the original inventory; isolated core-lifecycle only')
    parser.add_argument('--with-scene-loads',action='store_true',help='Validate original Nordics copied scene-load path and real Lua journal against native memory')
    parser.add_argument('--expected-scene-path',help='Exact native scene path belonging to the private known save fixture')
    parser.add_argument('--native-clock',type=Path,help='Built NativeClock main.dll to validate in the isolated core stage')
    args = parser.parse_args()
    if args.with_inspector and (args.game not in ('ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon') or not args.with_diagnostics or args.scenario_name!='core-lifecycle'):
        parser.error('Runtime inspector validation requires a non-Sky core-lifecycle profile and --with-diagnostics')
    if args.with_application_viewport and (args.game!='kyoto' or not args.with_application_state or args.scenario_name!='core-lifecycle'):
        parser.error('Viewport comparison requires Kyoto core-lifecycle and --with-application-state')
    if args.list:
        print(Path(__file__).with_name('game_test_profiles.json').read_text()); return 0
    try:
        profile = select_profile(args.game, args.scenario_name)
        if args.with_scene_loads and (args.game!='ysx' or args.scenario_name!='core-lifecycle' or not args.resume_latest or not args.isolate_saves or not args.save_fixture or not args.expected_scene_path or not args.with_application_state):
            raise ValueError('Scene-load acceptance requires original Ys core, resume, isolated fixture, exact expected path and application-state comparison')
        if args.isolate_saves and args.scenario_name not in ('core-lifecycle','saved-field'): raise ValueError('Save isolation requires an implemented scenario')
        if args.with_application_state and (args.game not in ('ysx', 'ysxpn', 'daybreak1', 'daybreak2', 'kyoto', 'horizon') or args.scenario_name != 'core-lifecycle'):
            raise ValueError('Application-state validation requires a supported copied-state core profile')
        if args.with_diagnostics and args.scenario_name != 'core-lifecycle': raise ValueError('Diagnostics validation requires core-lifecycle')
        if args.native_clock and (args.scenario_name!='core-lifecycle' or not args.native_clock.is_file()):raise ValueError('NativeClock validation requires core-lifecycle and its built DLL')
        if any(getattr(args, k) is None for k in ('executable', 'save_root', 'bin_dir', 'output')): raise ValueError('Executable, save-root, bin-dir and output required')
        if not 30 <= args.timeout <= 180: raise ValueError('timeout must be 30..180 seconds')
        if sys.platform != 'win32': raise ValueError('Live execution requires Windows')
        if args.scenario is None:
            args.scenario = args.repo_root/'tests/live'/('sky2_krone_trail.json' if args.scenario_name == 'saved-field' else args.game+'_core_lifecycle.json')
    except ValueError as error:
        print(json.dumps(dict(status='refused', error=str(error)))); return 2
    from game_live_backend import Backend
    value = Runner(args, Backend(args.executable, profile, args.repo_root), profile).run()
    cleanup = {k: v for k, v in value['cleanup'].items() if k != 'hooks_restored'}
    cleanup['original_contract_restored'] = bool(value['cleanup'].get('hooks_restored', {}).get('verified'))
    print(json.dumps(dict(status=value['status'], output=str(args.output), error=value.get('error'), cleanup=cleanup), indent=2))
    return 0 if value['status'] == 'passed' else 1


if __name__ == '__main__': raise SystemExit(main())
