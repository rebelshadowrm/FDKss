"""Shared, profile-bound fresh-process tests. Unsupported scenarios refuse before launch."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
import sys
import time
import uuid

from run_sky2_integration import Runner as SkyRunner, digest, inventory
from application_timing import PROFILES as APPLICATION_TIMING_PROFILES
from framework_timing import PROFILES as FRAMEWORK_TIMING_PROFILES

SKY1_FRAMEWORK_TABLE_RVA = 0x802d80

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


def require_sky2_title_case(game, scenario, resume_latest):
    if game != 'sky2' or scenario != 'core-lifecycle' or resume_latest:
        raise ValueError('Sky2 title observation requires natural-startup Sky2 core-lifecycle')


def require_sky1_background_case(game, scenario, *, isolated, state_trace, background_trace):
    if game != 'sky1' or scenario != 'core-lifecycle' or not all((isolated, state_trace, background_trace)):
        raise ValueError('Sky1 background updates require isolated saves and both core state/background trace options')


def external_startup_timing(profile, with_trace):
    if not with_trace:
        raise ValueError('External startup timing requires the external startup trace')
    if profile['id'] in APPLICATION_TIMING_PROFILES:
        return 'application_timing'
    if profile['id'] in FRAMEWORK_TIMING_PROFILES:
        return 'framework_timing'
    raise ValueError('No external startup timing profile for this game')


def validate_core(state, independent, profile, generation):
    if state['build_sha256'] != profile['sha256']: raise AssertionError('Console build mismatch')
    if any(state['capabilities'].get(k) is not profile['actor_api'] for k in ('engine_properties', 'actor_api', 'vm_api')):
        raise AssertionError('Profile capability boundary changed')
    if state['capabilities'].get('title_phase') is not (profile['id']=='daybreak1'):
        raise AssertionError('Title phase capability boundary changed')
    if state['capabilities'].get('scene_loads') is not (profile['id'] in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto')):
        raise AssertionError('Scene load capability boundary changed')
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
        self.scene_preparation = None
        self.known_field_contract = None
        self.result.update(game=profile['id'], scenario=args.scenario_name,
                           scope='Profile-scoped startup/core lifecycle with optional pinned Sky field fixture comparisons',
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
        if getattr(self.args, 'with_sky2_title_state', False):
            require_sky2_title_case(self.profile['id'], self.args.scenario_name, getattr(self.args, 'resume_latest', False))
        if getattr(self.args, 'with_sky1_background_updates', False):
            require_sky1_background_case(self.profile['id'], self.args.scenario_name,
                isolated=getattr(self.args,'isolate_saves',False), state_trace=getattr(self.args,'with_state_trace',False),
                background_trace=getattr(self.args,'with_background_trace',False))
        if getattr(self.args,'with_external_startup_trace',False) and self.args.scenario_name!='core-lifecycle':
            raise ValueError('External startup trace requires core-lifecycle')
        if getattr(self.args,'with_external_startup_timing',False):
            external_startup_timing(self.profile,getattr(self.args,'with_external_startup_trace',False))
        if getattr(self.args,'with_scene_inventory',False) and (self.profile['id'] not in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto') or self.args.scenario_name!='core-lifecycle'):
            raise ValueError('Scene inventory comparison requires a supported core lifecycle')
        if getattr(self.args,'with_scene_actors',False) and (self.profile['id'] not in ('ysx','ysxpn') or self.args.scenario_name!='core-lifecycle'):
            raise ValueError('Scene actors comparison requires a supported Nordics core lifecycle')
        if getattr(self.args,'with_scene_actor_metadata',False) and (self.profile['id'] not in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto') or self.args.scenario_name!='core-lifecycle'):
            raise ValueError('Scene actor metadata comparison requires a supported core lifecycle')
        if getattr(self.args,'with_scene_actor_spatial',False) and (self.profile['id'] not in ('ysx','ysxpn','daybreak2','daybreak1','horizon','kyoto') or self.args.scenario_name!='core-lifecycle'):
            raise ValueError('Scene actor spatial copy requires a supported core lifecycle')

        if getattr(self.args,'with_application_timing',False) and (self.profile['id'] not in ('ysx','ysxpn') or self.args.scenario_name!='core-lifecycle'):
            raise ValueError('Application timing comparison requires a supported Nordics core lifecycle')
        if getattr(self.args,'with_framework_timing',False) and (self.profile['id'] not in FRAMEWORK_TIMING_PROFILES or self.args.scenario_name!='core-lifecycle'):
            raise ValueError('Framework timing comparison requires a supported core lifecycle')
        if getattr(self.args,'with_scene_trace',False) and (not getattr(self.args,'with_current_scene',False) or not getattr(self.args,'with_state_trace',False)):
            raise ValueError('Scene traces require --with-current-scene and --with-state-trace')
        if getattr(self.args,'with_background_trace',False) and (not getattr(self.args,'with_state_trace',False) or self.args.scenario_name!='core-lifecycle'):
            raise ValueError('Background traces require core-lifecycle and --with-state-trace')
        self.passive_configuration=None
        passive=getattr(self.args,'with_passive_checks',False);source=getattr(self.args,'passive_batch_source',None)
        if source and not passive:raise ValueError('Passive batch source requires --with-passive-checks')
        if passive:
            if not getattr(self.args,'with_background_trace',False) or self.args.scenario_name!='core-lifecycle':
                raise ValueError('Passive checks require core-lifecycle and --with-background-trace')
            from prepare_passive_game_tests import configuration
            options=dict(reuse_batch=source) if source else dict(with_owned_counts=True)
            self.passive_configuration=configuration(self.profile['id'],None,'IntegrationProbe',**options)
        if getattr(self.args,'with_current_scene',False) and (self.profile['id'] not in ('kyoto','horizon','daybreak1','daybreak2','ysx','ysxpn') or self.args.scenario_name!='core-lifecycle'):
            raise ValueError('Current scene comparison requires supported non-Sky core lifecycle')
        self.known_field_contract=None
        if getattr(self.args,'known_field_contract',None):
            if (self.profile['id'] not in ('sky1','sky2') or self.args.scenario_name!='core-lifecycle'
                    or not getattr(self.args,'isolate_saves',False) or not getattr(self.args,'save_fixture',None)
                    or not getattr(self.args,'resume_latest',False)):
                raise ValueError('Known field requires a Sky core profile, isolated fixture and builtin resume')
            from known_field import read_contract
            self.known_field_contract=read_contract(self.args.known_field_contract,self.profile,self.args.save_fixture)
        self.scene_preparation=None
        if getattr(self.args,'scene_preparation',None):
            from scene_preparation import read
            if self.profile['id'] not in ('daybreak1','daybreak2','horizon','kyoto') or self.args.scenario_name!='core-lifecycle' or not getattr(self.args,'with_scene_loads',False) or not getattr(self.args,'isolate_saves',False) or getattr(self.args,'resume_latest',False):
                raise ValueError('Scene preparation requires isolated supported core scene testing without builtin resume')
            self.scene_preparation=read(self.args.scene_preparation,self.profile,getattr(self.args,'save_fixture',None),self.args.expected_scene_path)
        if getattr(self.args,'with_scene_loads',False) and self.profile['id']=='ysx':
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
        if self.known_field_contract is not None:
            copied=self.output/'known-field-contract.json'
            copied.write_text(json.dumps(self.known_field_contract,indent=2)+'\n',encoding='utf8')
            self.result['inputs']['known_field_contract_sha256']=digest(copied)
        if self.scene_preparation is not None:
            calibration_copy=self.output/'scene-preparation.json'
            calibration_copy.write_text(json.dumps(self.scene_preparation,indent=2)+'\n',encoding='utf8')
            self.result['inputs']['scene_preparation_sha256']=digest(calibration_copy)
        if getattr(self.args,'with_application_viewport',False):
            shutil.copytree(self.repo/'examples/Mods/ViewportObserver',self.stage/'Mods/ViewportObserver')
        if getattr(self.args, 'with_diagnostics', False):
            shutil.copytree(self.repo/'examples/Mods/RuntimeDiagnostics', self.stage/'Mods/RuntimeDiagnostics')
        if getattr(self.args, 'with_application_state', False):
            shutil.copytree(self.repo/'examples/Mods/ApplicationStateObserver', self.stage/'Mods/ApplicationStateObserver')
        if getattr(self.args, 'with_scene_loads', False):
            shutil.copytree(self.repo/'examples/Mods/SceneLoadJournal', self.stage/'Mods/SceneLoadJournal')
        if getattr(self.args,'with_current_scene',False):
            shutil.copytree(self.repo/'examples/Mods/CurrentSceneObserver',self.stage/'Mods/CurrentSceneObserver')
        if getattr(self.args,'native_clock',None):
            mod=self.stage/'Mods/NativeClock'
            expected=getattr(self.args,'native_clock_inputs',None)
            if expected is None:
                shutil.copytree(self.repo/'examples/Mods/NativeClock',mod)
                native=mod/'Native'; native.mkdir(exist_ok=True)
                shutil.copy2(self.args.native_clock,native/'main.dll')
            else:
                from game_test_inputs import native_clock_files,file_bytes,digest as hash_bytes
                for name,path in native_clock_files(self.repo,self.args.native_clock).items():
                    data=file_bytes(path)
                    if hash_bytes(data)!=expected[name]:
                        raise ValueError('NativeClock input changed before staging: '+name)
                    target=mod/name
                    target.parent.mkdir(parents=True,exist_ok=True)
                    target.write_bytes(data)
                self.result['native_clock_inputs']=dict(expected)
            (mod/'enabled.txt').write_text('')
            self.result['native_clock_sha256']=digest(mod/'Native/main.dll')
        if getattr(self.args, 'isolate_saves', False):
            from sky2_live_backend import running
            if running(self.profile['executable']): raise ValueError('Existing game prevents save isolation')
            from game_test_saves import SaveIsolation
            self.save_isolation = SaveIsolation(self.save_root, self.output, fixture)
            if self.known_field_contract is not None:
                from known_field import validate_contract_inventory
                validate_contract_inventory(self.known_field_contract,self.profile,self.save_isolation.fixture_before)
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
        archive=self.output/'probes'/(token+'.lua');archive.parent.mkdir(exist_ok=True)
        shutil.copy2(self.stage/'Mods/IntegrationProbe/Scripts/main.lua',archive)
        self.result.setdefault('probe_sources',[]).append(dict(generation=token,receipt=archive.relative_to(self.output).as_posix(),sha256=digest(archive)))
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
            # Kyoto can retain a hidden startup window beyond ten seconds.
            # This only bounds the pre-attachment window/focus condition.
            window_budget = 30 if self.profile['id'] == 'kyoto' else 10
            window_started = time.monotonic()
            window_wait = dict(timeout_seconds=window_budget, ready=False, gaps={})
            self.result['startup_window_wait'] = window_wait
            def gap(reason):
                window_wait['gaps'][reason] = window_wait['gaps'].get(reason, 0) + 1
                return False
            def focus_ready():
                try:
                    self.require_window()
                    window_wait.update(ready=True, elapsed_seconds=round(time.monotonic()-window_started, 4))
                    return True
                except RuntimeError as error:
                    for message in ('Game window unavailable or ambiguous', 'Genuine foreground activation failed'):
                        if message in str(error):return gap(message)
                    raise
                except OSError as error:
                    if getattr(error, 'winerror', None) in (24, 299):return gap('WinError '+str(error.winerror))
                    raise
            self.poll(focus_ready, bool, window_budget)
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
        if hasattr(self.backend,'profile'):
            from scene_loads import verify_original_loader
            self.result['scene_loader_baseline']=verify_original_loader(self.backend.child.pid,self.profile)
            from title_phase import verify_original
            self.result['title_phase_baseline']=verify_original(self.backend.child.pid,self.profile)
        if getattr(self.args, 'with_sky2_title_state', False):
            self.capture_sky2_title_state()
        if getattr(self.args,'with_external_startup_trace',False):
            self.capture_external_startup_trace()

    def capture_external_startup_trace(self):
        from memory_state_report import check
        from memory_state_trace import MAX_BYTES, live_record

        pid = self.backend.guard()
        creation = self.backend.original['creation_filetime']
        map_id = self.known_field_contract['map_id'] if self.known_field_contract is not None else None
        timing = external_startup_timing(self.profile,True) if getattr(self.args,'with_external_startup_timing',False) else None
        timing_options = {timing:True} if timing else {}
        record = live_record(pid,self.profile,samples=2,timeout=min(10,self.remaining()),interval=.2,map_id=map_id,
                             expected_creation=creation,require_no_module=True,**timing_options)
        raw = (json.dumps(record,indent=2,allow_nan=False)+'\n').encode('utf8')
        if len(raw)>MAX_BYTES:
            raise ValueError('External startup trace exceeds its receipt bound')
        path = self.output/'external-startup-state.json'
        with path.open('xb') as stream:
            stream.write(raw)
        summary = check(record)
        if summary['status']!='passed' or summary['attachment_observed'] is not False:
            raise ValueError('External startup observation failed before attachment: '+record['status'])
        evidence = dict(receipt=path.name,sha256=hashlib.sha256(raw).hexdigest(),status=record['status'])
        if timing:
            evidence['timing'] = timing
        self.result['external_startup_state'] = evidence
        self.observe('external-startup-state',evidence)
        self.remaining()

    def capture_sky2_title_state(self):
        from sky2_title_state import MAX_BYTES, live_record, options

        pid = self.backend.guard()
        limits = options(samples=3, timeout=min(45, self.remaining()), interval=.25, enabled=True)
        result = live_record(pid, self.profile, limits, expected_creation=self.backend.original['creation_filetime'])
        raw = (json.dumps(result, indent=2, allow_nan=False)+'\n').encode('utf8')
        if len(raw) > MAX_BYTES:
            raise ValueError('Sky2 title recorder exceeded its receipt bound')
        path = self.output/'sky2-title-before-attach.json'
        with path.open('xb') as stream:
            stream.write(raw)
        evidence = dict(receipt=path.name, sha256=hashlib.sha256(raw).hexdigest(), status=result['status'])
        self.result['sky2_title_state'] = evidence
        self.observe('sky2-title-before-attach', evidence)
        if result['status'] != 'condition-met':
            raise RuntimeError('Sky2 title condition failed before attachment: '+result['status'])
        self.remaining()

    def restoration_pending(self, error):
        return super().restoration_pending(error) if self.profile['family'] == 'sky' else 'Complete original frame body is not restored' in str(error)

    def verify_restoration(self):
        if self.profile['family'] == 'sky':
            return super().verify_restoration()
        from verify_framework_restoration import capture

        self.backend.guard()
        deadline = time.monotonic() + min(4, self.remaining())
        error = None
        try:
            evidence = capture(self.output/'identity.json', self.originals, verify=True, repo_root=self.repo)
        except (OSError, ValueError) as refusal:
            error = refusal
        if time.monotonic() >= deadline:
            raise TimeoutError('Framework restoration verification exceeded its read-only deadline') from error
        if error is not None:
            raise RuntimeError(str(error)) from error
        return evidence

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
        self.require_window()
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
                    scene_supported=self.profile['id'] in ('kyoto','horizon','daybreak1','daybreak2','ysx','ysxpn')
                    if scene_supported:
                        from current_scene import capture as scene_capture,compare as scene_compare
                        scene_before=scene_capture(self.backend.child.pid,self.profile)
                    viewport_before=None
                    if self.profile['id']=='kyoto':
                        from application_viewport import capture as viewport_capture
                        viewport_before=viewport_capture(self.backend.child.pid,self.profile)
                    status=json.loads(self.run_command([sys.executable,self.repo/'tools/runtime_status.py',
                        '--game',self.profile['id'],'--pid',self.backend.child.pid,'--mod','RuntimeDiagnostics',
                        '--application-state','--application-viewport','--current-scene'],limit=13))
                    if scene_supported:
                        scene_after=scene_capture(self.backend.child.pid,self.profile)
                        scene_compare(scene_before,status['current_scene']['snapshot'],scene_after,self.profile)
                        status['independent_current_scene']=dict(before=scene_before,after=scene_after)
                    elif status['current_scene']['supported']:
                        raise AssertionError('Unsupported current-scene profile was promoted')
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
                    scene_supported=self.profile['id'] in ('kyoto','horizon','daybreak1','daybreak2','ysx','ysxpn')
                    if scene_supported:
                        from current_scene import capture as scene_capture,compare as scene_compare
                        scene_before=scene_capture(self.backend.child.pid,self.profile)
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
                    if scene_supported:
                        scene_after=scene_capture(self.backend.child.pid,self.profile)
                        scene_compare(scene_before,snapshot['current_scene']['snapshot'],scene_after,self.profile)
                        value['independent_current_scene']=dict(before=scene_before,after=scene_after)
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
            if 'native_clock_inputs' in self.result:
                value['generation']=self.generations[-1]
            self.result.setdefault('native_clock_samples',[]).append(value)

    def load(self):
        if self.args.scenario_name == 'saved-field':
            if not getattr(self.args, 'resume_latest', False):
                self.observe('save-menu-fallback-start', dict(predicate_verified=False, delay_seconds=self.scenario['title_settle_seconds'], maximum_inputs=5))
            super().load()
            self.observe('known-save-state-verified', self.result['samples'])
            if getattr(self.args, 'resume_latest', False):
                self.result['optimizations']['builtin_resume']['gameplay_verified'] = True
            if getattr(self.args, 'with_state_trace', False): self.state_trace('saved-field')
            return
        samples = []
        # Built-in resume can expose a Scene while its Actor collections are
        # still being initialized. Reuse the accepted completion/app-ID gate
        # before inspection; never retry a native copy refusal as readiness.
        resume_scene_gate=getattr(self.args,'resume_latest',False) and getattr(self.args,'with_scene_loads',False)
        if resume_scene_gate:self.scene_load_sample()
        if getattr(self.args,'with_application_timing',False):self.application_timing_sample('startup')
        if getattr(self.args,'with_framework_timing',False):self.framework_timing_sample('startup')
        if getattr(self.args,'with_scene_inventory',False):self.scene_inventory_sample('startup')
        if getattr(self.args,'with_scene_actors',False):self.scene_actors_sample('startup')
        if getattr(self.args,'with_scene_actor_metadata',False):self.scene_actor_metadata_sample('startup')
        if getattr(self.args,'with_scene_actor_spatial',False):self.scene_actor_spatial_sample('startup')
        if getattr(self.args,'with_current_scene',False):self.current_scene_sample('startup')
        if self.scene_preparation is not None:
            from scene_preparation import prepare
            prepare(self,self.scene_preparation)
        for _ in range(2):
            state, independent = self.state(), self.backend.framework()
            validate_core(state, independent, self.profile, self.generations[-1])
            samples.append(dict(api=state, independent=independent))
            time.sleep(min(.3, self.remaining()))
        a, b = [x['api'] for x in samples]
        if b['updates']['count'] <= a['updates']['count'] or b['probe']['updates'] <= a['probe']['updates'] or b['updates']['thread'] != a['updates']['thread']:
            raise AssertionError('Owner updates did not advance stably')
        self.result['samples'] = samples
        if self.known_field_contract is not None:self.known_field_sample('before-reload')
        if getattr(self.args, 'with_scene_loads', False) and not resume_scene_gate: self.scene_load_sample()
        if getattr(self.args,'with_current_scene',False):self.current_scene_sample('before-reload')
        if getattr(self.args,'with_application_timing',False):self.application_timing_sample('before-reload')
        if getattr(self.args,'with_framework_timing',False):self.framework_timing_sample('before-reload')
        if getattr(self.args,'with_scene_inventory',False):self.scene_inventory_sample('before-reload')
        if getattr(self.args,'with_scene_actors',False):self.scene_actors_sample('before-reload')
        if getattr(self.args,'with_scene_actor_metadata',False):self.scene_actor_metadata_sample('before-reload')
        if getattr(self.args,'with_scene_actor_spatial',False):self.scene_actor_spatial_sample('before-reload')
        if getattr(self.args, 'with_application_state', False): self.application_state_sample()
        if getattr(self.args, 'with_state_trace', False): self.state_trace('before-reload')
        self.write_probe()
        # One mutation; timeout never permits replay. Reconcile using generation evidence.
        self.run_command([self.injector, self.backend.child.pid, self.dll, '--reload'], limit=18)
        self.ready_probe()
        if self.known_field_contract is not None:self.known_field_sample('after-reload')
        if getattr(self.args, 'with_scene_loads', False): self.scene_load_sample()
        if getattr(self.args,'with_current_scene',False):self.current_scene_sample('after-reload')
        if getattr(self.args,'with_application_timing',False):self.application_timing_sample('after-reload')
        if getattr(self.args,'with_framework_timing',False):self.framework_timing_sample('after-reload')
        if getattr(self.args,'with_scene_inventory',False):self.scene_inventory_sample('after-reload')
        if getattr(self.args,'with_scene_actors',False):self.scene_actors_sample('after-reload')
        if getattr(self.args,'with_scene_actor_metadata',False):self.scene_actor_metadata_sample('after-reload')
        if getattr(self.args,'with_scene_actor_spatial',False):self.scene_actor_spatial_sample('after-reload')
        if getattr(self.args, 'with_application_state', False): self.application_state_sample()
        if getattr(self.args, 'with_state_trace', False): self.state_trace('after-reload')
        self.result['assertions'] = ['pinned-build', 'independent-framework-owner', 'profile-capability-boundaries', 'advancing-owner-updates', 'start-and-owned-timer', 'reload-new-generation']
        if getattr(self.args, 'with_state_trace', False): self.result['assertions'].append('independent-bounded-state-traces-before-and-after-reload')
        if getattr(self.args,'with_scene_loads',False): self.result['assertions'].append('known-save-native-scene-load-copy-and-Lua-journal')
        if getattr(self.args,'with_current_scene',False):self.result['assertions'].append('independent-stored-scene-field-across-reload')
        if getattr(self.args,'with_application_timing',False):self.result['assertions'].append('independent-application-timing-across-reload')
        if getattr(self.args,'with_framework_timing',False):self.result['assertions'].append('independent-framework-timing-across-reload')
        if getattr(self.args,'with_scene_inventory',False):self.result['assertions'].append('independent-scene-inventory-across-reload')
        if getattr(self.args,'with_scene_actors',False):self.result['assertions'].append('independent-scene-actors-across-reload')
        if getattr(self.args,'with_scene_actor_metadata',False):self.result['assertions'].append('independent-scene-actor-metadata-across-reload')
        if getattr(self.args,'with_scene_actor_spatial',False):self.result['assertions'].append('independent-scene-actor-spatial-across-reload')
        if self.known_field_contract is not None:
            self.result['assertions'].append('known-fixture-independent-map-player-and-empty-roster-across-reload')
            self.result['optimizations']['builtin_resume']['gameplay_verified']=True

    def scene_inventory_sample(self,label):
        from scene_inventory import capture,compare
        from application_state import ObservationTransition
        accepted=[]
        def sample():
            try:
                before=capture(self.backend.child.pid,self.profile)
                status=json.loads(self.run_command([sys.executable,self.repo/'tools/runtime_status.py',
                    '--game',self.profile['id'],'--pid',self.backend.child.pid,'--mod','IntegrationProbe',
                    '--scene-inventory'],limit=13))
                after=capture(self.backend.child.pid,self.profile)
                api=compare(before,status['scene_inventory']['snapshot'],after,self.profile)
                native=self.backend.framework();updates=status['observation']['updates']
                owner=native['owner_thread']
                if (status['ready'] is not True or type(owner) is not int or owner<=0 or updates['thread']!=owner or
                        native['entry_jump'] is not True or native['original_tail_matches'] is not True):
                    raise AssertionError('Scene inventory owner/context differs')
                if accepted:
                    old=accepted[-1]['updates']
                    if updates['thread']!=old['thread'] or updates['count']<old['count']:raise AssertionError('Scene inventory progress regressed')
                    if updates['count']==old['count']:return None
                accepted.append(dict(before=before,api=api,after=after,status=status,updates=updates,independent=native))
                return accepted[-1] if len(accepted)==2 else None
            except ObservationTransition as error:
                accepted.clear();self.observe('scene-inventory-source-transition',dict(reason=str(error)));return None
        self.poll(sample,lambda value:value is not None,12)
        previous=self.result.get('scene_inventory_samples',[])
        if previous:
            old=previous[-1]['observations'][-1]['updates'];new=accepted[0]['updates']
            if old['thread']!=new['thread'] or new['count']<=old['count']:raise AssertionError('Scene inventory phases did not advance')
        self.result.setdefault('scene_inventory_samples',[]).append(dict(label=label,observations=accepted))

    def scene_actors_sample(self,label):self.copied_actor_sample(label,'scene_actors')

    def scene_actor_metadata_sample(self,label):self.copied_actor_sample(label,'scene_actor_metadata')

    def scene_actor_spatial_sample(self,label):self.copied_actor_sample(label,'scene_actor_spatial')

    def record_actor_comparison_failure(self,label,kind,module,before,status,after,error):
        """Keep failed read triplets for diagnosis without weakening comparison."""
        summary=dict(label=label,kind=kind,error_type=type(error).__name__,status='failed-comparison')
        self.result.setdefault('copied_actor_failures',[]).append(summary)
        try:
            api=status[kind]['snapshot'];source=module.validate(before,self.profile);last=module.validate(after,self.profile)
            equal=lambda a,b:module.bits(a)==module.bits(b) if kind=='scene_actor_spatial' else a==b
            summary['source_stable']=equal(source,last)
            try:
                copied=module.validate(api,self.profile);summary['api_valid']=True
                summary.update(source_records=None if source is None else source['actor_count'],
                               api_records=None if copied is None else copied['actor_count'])
                if copied is None and source is not None:summary['classification']='api-absence'
                elif copied is not None and source is not None:
                    from collections import Counter
                    rows=lambda value:Counter(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False) for r in value['actors'])
                    same=rows(source)==rows(copied);summary['record_multiset_equal']=same
                    summary['classification']='record-order-or-header-mismatch' if same else 'record-values-mismatch'
                else:summary['classification']='source-api-availability-mismatch'
            except (ValueError,TypeError):summary.update(api_valid=False,classification='api-schema-refusal')
            original=getattr(self.backend,'original',{})
            packet=dict(format='fdkss.actor-copy-failure',version=1,game=self.profile['id'],build_sha256=self.profile['sha256'],
                summary=dict(summary),identity={k:original[k] for k in ('pid','creation_filetime','path','sha256','image_base') if k in original},
                module=self.result.get('module'),before=before,api=api,after=after,producer_status=status,
                scope='Failed non-atomic copied-value comparison; copy order is not Actor identity, no failure is promoted')
            raw=(json.dumps(packet,separators=(',',':'),allow_nan=False)+'\n').encode('utf8')
            if len(raw)>16*1024*1024:raise ValueError('Failure packet exceeds16MiB')
            output=getattr(self,'output',None)
            if not isinstance(output,Path):raise ValueError('Failure output directory unavailable')
            path=output/(kind+'-'+label+'-comparison-failed.json')
            with path.open('xb') as stream:stream.write(raw)
            summary.update(artifact=path.name,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError) as capture_error:
            summary['capture_error']=type(capture_error).__name__

    def copied_actor_sample(self,label,kind):
        import importlib
        module=importlib.import_module(kind);capture,compare=module.capture,module.compare
        from application_state import ObservationTransition
        accepted=[]
        def sample():
            try:
                before=capture(self.backend.child.pid,self.profile)
                status=json.loads(self.run_command([sys.executable,self.repo/'tools/runtime_status.py',
                    '--game',self.profile['id'],'--pid',self.backend.child.pid,'--mod','IntegrationProbe',
                    '--'+kind.replace('_','-')],limit=35 if kind in ('scene_actor_metadata','scene_actor_spatial') else 13))
                after=capture(self.backend.child.pid,self.profile)
                try:api=compare(before,status[kind]['snapshot'],after,self.profile)
                except AssertionError as error:
                    self.record_actor_comparison_failure(label,kind,module,before,status,after,error)
                    raise
                if kind in ('scene_actor_metadata','scene_actor_spatial') and status[kind]['transfer'].get('cleanup_confirmed') is not True:
                    raise AssertionError('Paged Actor transfer cleanup unresolved')
                native=self.backend.framework();updates=status['observation']['updates']
                owner=native['owner_thread']
                if (status['ready'] is not True or type(owner) is not int or owner<=0 or updates['thread']!=owner or
                        native['entry_jump'] is not True or native['original_tail_matches'] is not True):
                    raise AssertionError('Scene actors owner/context differs')
                if accepted:
                    old=accepted[-1]['updates']
                    if updates['thread']!=old['thread'] or updates['count']<old['count']:raise AssertionError('Scene actors progress regressed')
                    if updates['count']==old['count']:return None
                accepted.append(dict(before=before,api=api,after=after,status=status,updates=updates,independent=native))
                return accepted[-1] if len(accepted)==2 else None
            except ObservationTransition as error:
                accepted.clear();self.observe(kind.replace('_','-')+'-source-transition',dict(reason=str(error)));return None
        self.poll(sample,lambda value:value is not None,45 if kind in ('scene_actor_metadata','scene_actor_spatial') else 12)
        previous=self.result.get(kind+'_samples',[])
        if previous:
            old=previous[-1]['observations'][-1]['updates'];new=accepted[0]['updates']
            if old['thread']!=new['thread'] or new['count']<=old['count']:raise AssertionError('Scene actors phases did not advance')
        self.result.setdefault(kind+'_samples',[]).append(dict(label=label,observations=accepted))

    def application_timing_sample(self,label):
        return self.copied_timing_sample(label,'application_timing')

    def framework_timing_sample(self,label):
        return self.copied_timing_sample(label,'framework_timing')

    def copied_timing_sample(self,label,kind):
        if kind=='application_timing':from application_timing import bracket,validate_packet
        elif kind=='framework_timing':from framework_timing import bracket,validate_packet
        else:raise ValueError('Unknown copied timing kind')
        from application_state import ObservationTransition
        accepted=[]
        def sample():
            try:
                before=self.backend.framework();status=None
                def query():
                    nonlocal status
                    status=json.loads(self.run_command([sys.executable,self.repo/'tools/runtime_status.py',
                        '--game',self.profile['id'],'--pid',self.backend.child.pid,'--mod','IntegrationProbe',
                        '--'+kind.replace('_','-')],limit=13))
                    return status[kind]['snapshot']
                packet=bracket(self.backend.child.pid,self.profile,query)
                if kind=='framework_timing':validate_packet(packet,self.profile)
                else:validate_packet(packet)
                after=self.backend.framework()
                if before!=after:raise ObservationTransition('Framework changed around timing copy')
                updates=status['observation']['updates'];owner=before['owner_thread']
                if (status['ready'] is not True or type(owner) is not int or owner<=0 or
                        updates['thread']!=owner or before['entry_jump'] is not True or before['original_tail_matches'] is not True):
                    raise AssertionError('Timing owner/context differs from independent Framework')
                if accepted:
                    previous=accepted[-1]['updates']
                    if updates['thread']!=previous['thread'] or updates['count']<previous['count']:
                        raise AssertionError('Timing owner/progress regressed')
                    if updates['count']==previous['count']:return None
                row=dict(comparison=packet,status=status,updates=updates,independent=before)
                accepted.append(row);return row if len(accepted)==2 else None
            except ObservationTransition as error:
                accepted.clear();evidence=dict(reason=str(error))
                if hasattr(error,'evidence'):evidence['sampling_gap']=error.evidence
                self.observe('timing-source-transition',evidence);return None
        self.poll(sample,lambda value:value is not None,12)
        previous=self.result.get(kind+'_samples',[])
        if previous:
            old=previous[-1]['observations'][-1]['updates'];new=accepted[0]['updates']
            if new['thread']!=old['thread'] or new['count']<=old['count']:raise AssertionError('Timing phases did not advance')
        self.result.setdefault(kind+'_samples',[]).append(dict(label=label,observations=accepted))

    def current_scene_sample(self,label):
        from current_scene import capture,compare,validate
        from runtime_status import CURRENT_SCENE_LUA
        from application_state import ObservationTransition
        accepted=[]
        def sample():
            self.backend.guard()
            try:
                before=capture(self.backend.child.pid,self.profile)
                api=json.loads(self.query(CURRENT_SCENE_LUA))
                state=self.state();owner=self.backend.framework()
                after=capture(self.backend.child.pid,self.profile)
                compare(before,api,after,self.profile)
                validate_core(state,owner,self.profile,self.generations[-1])
                observer=json.loads(self.query('return current_scene_observer_status()','CurrentSceneObserver'))
                if type(observer['observations']) is not int or observer['observations']<0:
                    raise AssertionError('Malformed current-scene observer count')
                observer_snapshot=validate(observer['snapshot'],self.profile)
                if observer['observations']<1 or observer_snapshot!=api:
                    accepted.clear();return None
                expected=None
                if label!='startup' and getattr(self.args,'with_scene_loads',False):
                    from current_scene import expected_from_path
                    path=self.args.expected_scene_path
                    expected=expected_from_path(path,self.profile)
                    if api!=expected:raise AssertionError('Stored scene differs from accepted fixture identifier')
                if accepted:
                    previous=accepted[-1]['updates']
                    if state['updates']['thread']!=previous['thread'] or state['updates']['count']<previous['count']:
                        raise AssertionError('Current-scene owner/progress regressed')
                    if state['updates']['count']==previous['count']:return None
                accepted.append(dict(before=before,api=api,after=after,updates=state['updates'],independent=owner,expected=expected,observer=observer))
                return list(accepted) if len(accepted)==2 else None
            except ObservationTransition as error:
                accepted.clear();self.observe('current-scene-source-transition',dict(reason=str(error)));return None
        observations=self.poll(sample,lambda value:value is not None,12)
        previous=self.result.get('current_scene_samples',[])
        if previous:
            old=previous[-1]['observations'][-1]['updates'];new=observations[0]['updates']
            if new['thread']!=old['thread'] or new['count']<=old['count']:
                raise AssertionError('Current-scene progress changed across phases')
        self.result.setdefault('current_scene_samples',[]).append(dict(label=label,observations=observations))
        self.observe('current-scene-field-verified',dict(label=label,value=observations[-1]['api']))

    def known_field_sample(self,label):
        from known_field import capture,compare
        from run_sky2_integration import STATE_LUA
        from export_battle import capture as capture_battle
        from application_state import ObservationTransition
        owner=self.result['samples'][-1]['independent']['owner_thread']
        baseline_count=self.result['samples'][-1]['api']['updates']['count']
        if type(owner) is not int or owner<=0 or type(baseline_count) is not int or baseline_count<=0:
            raise AssertionError('Known-field requires an independently validated core owner')
        accepted=[]
        def sample():
            self.backend.guard()
            try:
                before=capture(self.backend.child.pid,self.profile)
                if before is None:accepted.clear();return None
                api=json.loads(self.query(STATE_LUA))
                battle=capture_battle(self.query)
                after=capture(self.backend.child.pid,self.profile)
                match=compare(before,api,battle,after,self.known_field_contract)
                if match is None:accepted.clear();return None
                if match['owner_thread']!=owner or match['update_count']<=baseline_count:
                    raise AssertionError('Known-field owner/progress differs from independently validated core sample')
            except ObservationTransition as error:
                accepted.clear()
                self.observe('known-field-copy-transition',dict(reason=str(error)))
                return None
            if accepted:
                last=accepted[-1]['match']
                if match['owner_thread']!=last['owner_thread'] or match['update_count']<last['update_count']:
                    raise AssertionError('Known-field owner changed or updates regressed')
                if match['update_count']==last['update_count']:return None
            accepted.append(dict(before=before,api=api,battle=battle,after=after,match=match))
            return list(accepted) if len(accepted)==2 else None
        observations=self.poll(sample,lambda value:value is not None,40)
        previous=self.result.get('known_field_samples',[])
        if previous:
            last=previous[-1]['observations'][-1]['match'];now=observations[0]['match']
            if now['owner_thread']!=last['owner_thread'] or now['update_count']<=last['update_count']:
                raise AssertionError('Known-field owner/progress changed across reload')
        value=dict(label=label,observations=observations)
        self.result.setdefault('known_field_samples',[]).append(value)
        self.observe('known-field-verified',dict(label=label,match=observations[-1]['match']))
        return value

    def state_trace(self, label):
        if not getattr(self.args,'with_background_trace',False):return self.capture_state_trace(label)
        from game_window_state import Controller, run_background, BackgroundPhaseError
        preference = self.prepare_sky1_background(label) if getattr(self.args,'with_sky1_background_updates',False) else None
        if not hasattr(self,'window_controller'):self.window_controller=Controller(self.backend)
        def operation():
            self.capture_state_trace(label)
            if getattr(self.args,'with_passive_checks',False):self.passive_check_sample(label)
        try:
            receipt=run_background(self.window_controller,operation)
        except BackgroundPhaseError as error:
            self.result.setdefault('background_traces',[]).append(dict(label=label,**error.receipt));raise
        self.result.setdefault('background_traces',[]).append(dict(label=label,**receipt))
        if preference is not None:
            preference['after'] = self.backend.sky1_background(self.result['module'])
            if preference['after'] != preference['ready']:
                raise ValueError('Sky1 background preference or Framework changed during the monitored phase')

    def prepare_sky1_background(self, label):
        key = 'sky1_background_updates'
        if label not in ('before-reload','after-reload') or (key in self.result) != (label=='after-reload'):
            raise ValueError('Unexpected Sky1 background preference phase')
        module = self.result['module']
        before = self.backend.sky1_background(module)
        if label == 'before-reload':
            original_bytes = self.originals.read_bytes()
            original = json.loads(original_bytes)
            baseline = original['expected_background']
            if type(baseline) is not int or baseline not in (0,1) or before['preference'] != baseline:
                raise ValueError('Sky1 background preference differs from its pre-attachment baseline')
            self.result[key] = dict(original=baseline,
                originals_sha256=hashlib.sha256(original_bytes).hexdigest(), phases=[])
        evidence = self.result[key]
        phases = evidence['phases']
        if label == 'after-reload' and (len(phases) != 1 or before != phases[0].get('after')):
            raise ValueError('Sky1 background preference or Framework changed across reload')
        phase = dict(label=label,before=before,write_attempted=label=='before-reload' and evidence['original']==0)
        phases.append(phase)
        if phase['write_attempted']:
            phase['ack'] = self.query("fdk.engine.framework.run_in_background = true; return 'applied'")
            if phase['ack'] != 'applied':
                raise ValueError('Sky1 background preference write acknowledgment differs')
        ready = self.backend.sky1_background(module)
        phase['ready'] = ready
        if (ready['preference'] != 1 or ready['active'] != 1 or
                any(ready[key] != before[key] for key in ('root','table','owner_thread'))):
            raise ValueError('Sky1 background preference or typed Framework did not become ready')
        return phase

    def passive_check_sample(self,label):
        from passive_game_tests import load_manifest
        from passive_game_report import audit
        manifest=self.output/('passive-'+label+'-manifest.json');preparation=self.output/('passive-'+label+'-preparation.json')
        command=[sys.executable,self.repo/'tools/prepare_passive_game_tests.py','--game',self.profile['id'],
                 '--pid',self.backend.child.pid,'--mod','IntegrationProbe','--output',manifest]
        source=getattr(self.args,'passive_batch_source',None)
        if source:
            from prepare_passive_game_tests import batch_inputs
            frozen=self.output/'passive-source'
            if not frozen.exists():
                files=batch_inputs(source);frozen.mkdir()
                for name,path in files.items():shutil.copyfile(path,frozen/name)
            source=frozen/'result.json'
        command+=['--reuse-batch',source] if source else ['--with-owned-counts']
        raw=self.run_command(command,limit=20);prepared=json.loads(raw)
        preparation.write_text(json.dumps(prepared,indent=2)+'\n',encoding='utf8')
        config,contents=load_manifest(manifest);session=config['sessions'][0];module=self.result['module']
        from pathlib import PureWindowsPath
        if (prepared['status']!='prepared' or prepared['manifest_sha256']!=hashlib.sha256(contents).hexdigest() or
                session['id']!=self.profile['id'] or session['game']!=self.profile['id'] or session['mod']!='IntegrationProbe' or
                session['pid']!=self.backend.child.pid or session['creation_filetime']!=self.backend.original['creation_filetime'] or
                PureWindowsPath(session['module_path'])!=PureWindowsPath(module['path']) or session['module_sha256']!=module['sha256'] or
                config['checks']!=self.passive_configuration['checks'] or config['budget_seconds']!=self.passive_configuration['budget'] or
                prepared['reused_batch']!=self.passive_configuration['reused_batch']):
            raise AssertionError('Prepared passive checks differ from owned identity or preflight definitions')
        output=self.output/('passive-'+label)
        self.run_command([sys.executable,self.repo/'tools/passive_game_tests.py',manifest,'--output',output],limit=config['budget_seconds']+5)
        checked=audit(output)
        if checked['status']!='passed':raise AssertionError('Passive batch failed saved evidence audit')
        self.result.setdefault('passive_batches',[]).append(dict(label=label,manifest=manifest.name,preparation=preparation.name,
            batch=(output/'result.json').relative_to(self.output).as_posix(),sha256=checked['sha256'],
            manifest_sha256=hashlib.sha256(contents).hexdigest(),preparation_sha256=hashlib.sha256(preparation.read_bytes()).hexdigest(),
            source=prepared['reused_batch'],mode='reused-batch' if source else 'supported-counts'))

    def capture_state_trace(self, label):
        receipt = self.output / ('state-trace-' + label + '.json')
        command=[sys.executable, self.repo/'tools/game_state_trace.py',
                          '--game', self.profile['id'], '--pid', self.backend.child.pid,
                          '--creation-filetime', self.backend.original['creation_filetime'],
                          '--mod', 'IntegrationProbe', '--repo-root', self.repo,
                          '--timeout', '10', '--output', receipt]
        if getattr(self.args,'with_scene_trace',False):
            command.append('--current-scene');expected=None
            if getattr(self.args,'with_scene_loads',False):
                from current_scene import expected_from_path
                path=self.args.expected_scene_path
                expected=expected_from_path(path,self.profile)['value']
                command.extend(['--scene-identifier',expected])
            self.result['scene_trace']=dict(version=1,expected_identifier=expected)
        self.run_command(command,limit=12)
        from game_state_trace import summary
        value = json.loads(receipt.read_text(encoding='utf8'))
        if value['status'] != 'passed': raise AssertionError('State trace failed: ' + str(value.get('error')))
        self.result.setdefault('state_traces', []).append(dict(label=label, receipt=receipt.name, **summary(value)))

    def scene_load_sample(self):
        from scene_loads import capture, compare
        from application_state import ObservationTransition
        expected=self.args.expected_scene_path
        def observation():
            raw=self.query("local s=fdk.scene_load_snapshot(); return s and ('{\"sequence\":'..s.sequence..',\"path\":'..string.format('%q',s.path)..',\"succeeded\":'..tostring(s.succeeded)..'}') or 'null'")
            value=json.loads(raw)
            if not value or value['path']!=expected or not value['succeeded']: return None
            before=capture(self.backend.child.pid,self.profile)
            journal=json.loads(self.query('return scene_load_journal_status()','SceneLoadJournal'))
            after=capture(self.backend.child.pid,self.profile)
            try: compare(before,value,after)
            except ObservationTransition: return None
            if not journal or journal['path']!=value['path'] or journal['sequence']!=value['sequence'] or not journal['succeeded']: return None
            state=self.application_state_sample()
            if state!=dict(state_id=3 if self.profile['id']=='kyoto' else 4):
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

    def title_phase_sample(self):
        from title_phase import capture,compare
        from application_state import ObservationTransition
        self.backend.guard()
        try:
            before=capture(self.backend.child.pid,self.profile)
            raw=self.query("local s=fdk.title_phase_snapshot(); if not s then return 'null' end; return '{\"samples\":'..s.samples..',\"stack_position\":'..s.stack_position..',\"state_id\":'..s.state_id..',\"requested_state_id\":'..s.requested_state_id..',\"frame_count\":'..s.frame_count..',\"age_milliseconds\":'..s.age_milliseconds..',\"update_thread\":'..s.update_thread..'}'")
            api=json.loads(raw)
            after=capture(self.backend.child.pid,self.profile)
            compare(before,api,after)
        except ObservationTransition:return None
        value=dict(before=before,api=api,after=after)
        return value

    def title_memory_sample(self):
        from title_phase import capture_daybreak2,capture_horizon,capture_kyoto_route
        from application_state import ObservationTransition
        capture={'daybreak2':capture_daybreak2,'horizon':capture_horizon,'kyoto':capture_kyoto_route}[self.profile['id']]
        self.backend.guard()
        try:
            before=capture(self.backend.child.pid,self.profile)
            state=self.application_state_sample()
            after=capture(self.backend.child.pid,self.profile)
            if before is None or after is None:return None
            fields=('stack_position','state_id','requested_state_id') + (('selection_index','main_selection_id') if self.profile['id']=='kyoto' else ())
            if any(before[k]!=after[k] for k in fields) or after['frame_count']<before['frame_count']:
                return None
            return dict(before=before,after=after,application_state=state,
                        application_state_evidence=self.result['application_state_samples'][-1])
        except ObservationTransition:return None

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
        controller=getattr(self,'window_controller',None)
        if controller is not None and controller.pending is not None:
            try:
                settled=controller.settle()
                self.result['cleanup']['window_request_settled']=settled
                if settled['status']!='completed':raise RuntimeError('Queued OS window request remains pending')
                restored=controller.change(controller.initial['minimized'])
                self.result['cleanup']['window_state_restored']=restored
                if restored['status']!='completed':raise RuntimeError('OS window restoration remains pending')
            except Exception as error:
                self.result['cleanup']['errors']=['Owned window request unresolved; process and protected saves preserved: '+type(error).__name__]
                self.result['cleanup']['pending_window_request']=controller.pending
                self.observe('cleanup-window-request-pending',self.result['cleanup']);return False
        restored = super().cleanup()
        if getattr(self.backend,'loader_restoration',None) is not None:
            self.result['cleanup']['scene_loader_restored']=self.backend.loader_restoration
        if getattr(self.backend,'title_restoration',None) is not None:
            self.result['cleanup']['title_phase_restored']=self.backend.title_restoration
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
                if getattr(self.args,'with_current_scene',False):
                    if logs.count('CurrentSceneObserver stopped')!=len(self.generations):
                        raise AssertionError('Current scene observer lifecycle mismatch')
                    self.result['cleanup']['current_scene_observer_stopped']=True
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
    parser.add_argument('--with-state-trace', action='store_true', help='Record independently checked core/state/viewport progress without screenshots')
    parser.add_argument('--with-background-trace', action='store_true', help='Opt-in minimize/observe/restore of the test-owned window during core traces; requires --with-state-trace')
    parser.add_argument('--with-sky1-background-updates', action='store_true', help='Enable the journaled Sky1 preference for isolated owned background traces')
    parser.add_argument('--with-framework-timing',action='store_true',help='Compare pinned Framework timing at startup and across reload')
    parser.add_argument('--with-current-scene',action='store_true',help='Compare supported non-Sky stored scene fields independently at startup and across reload')
    parser.add_argument('--with-application-timing',action='store_true',help='Compare Nordics application timing independently at startup and across reload')
    parser.add_argument('--with-scene-inventory',action='store_true',help='Compare supported copied Scene class counts independently at startup and across reload')
    parser.add_argument('--with-scene-actors',action='store_true',help='Compare copied Nordics stored name bytes and opaque flags across reload')
    parser.add_argument('--with-scene-actor-metadata',action='store_true',help='Compare supported stored Actor strings/optional hashes/raw flags through bounded pages')
    parser.add_argument('--with-scene-actor-spatial',action='store_true',help='Compare supported stored translation/quaternion bits through bounded pages')
    parser.add_argument('--with-scene-trace',action='store_true',help='Add stored scene copies/fixture condition to state traces; requires --with-current-scene and --with-state-trace')
    parser.add_argument('--with-inspector',action='store_true',help='Validate the hidden non-Sky copied-runtime inspector; requires --with-diagnostics')
    parser.add_argument('--with-application-state', action='store_true', help='Compare copied state on a separately supported non-Sky build with independent memory')
    parser.add_argument('--with-application-viewport',action='store_true',help='Compare Kyoto presentation rectangle with independent memory; requires --with-application-state')
    parser.add_argument('--isolate-saves', action='store_true', help='Run against copied save files and restore the protected original directory after exit')
    parser.add_argument('--resume-latest', action='store_true', help='Use the pinned built-in resume switch; requires isolated saves and separate gameplay assertions')
    parser.add_argument('--save-fixture', type=Path, help='Copy this private save directory instead of the original inventory; isolated core-lifecycle only')
    parser.add_argument('--with-scene-loads',action='store_true',help='Validate supported copied scene-load input and real Lua journal against native memory')
    parser.add_argument('--expected-scene-path',help='Exact native scene path belonging to the private known save fixture')
    parser.add_argument('--known-field-contract',type=Path,help='Exact copied Sky fixture/map/spawn/empty-roster contract; isolated core resume only')
    parser.add_argument('--scene-preparation',type=Path,help='Private pinned Daybreak route: API phases (v2), diagnostic memory (v3), or calibrated waits (v1)')
    parser.add_argument('--with-passive-checks',action='store_true',help='Run supported passive checks inside owned background traces before/after reload')
    parser.add_argument('--passive-batch-source',type=Path,help='Reuse audited saved checks; requires --with-passive-checks, otherwise default supported counts')
    parser.add_argument('--native-clock',type=Path,help='Built NativeClock main.dll to validate in the isolated core stage')
    parser.add_argument('--with-sky2-title-state', action='store_true', help='Observe the advancing stored Sky2 title menu before attaching')
    parser.add_argument('--with-external-startup-trace',action='store_true',help='Record external stored state before attaching in core-lifecycle')
    parser.add_argument('--with-external-startup-timing',action='store_true',help='Include the pinned external timing mode in the startup trace')
    args = parser.parse_args()
    if args.with_inspector and (args.game not in ('ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon') or not args.with_diagnostics or args.scenario_name!='core-lifecycle'):
        parser.error('Runtime inspector validation requires a non-Sky core-lifecycle profile and --with-diagnostics')
    if args.with_application_viewport and (args.game!='kyoto' or not args.with_application_state or args.scenario_name!='core-lifecycle'):
        parser.error('Viewport comparison requires Kyoto core-lifecycle and --with-application-state')
    if args.list:
        print(Path(__file__).with_name('game_test_profiles.json').read_text()); return 0
    try:
        profile = select_profile(args.game, args.scenario_name)
        if args.with_sky2_title_state:
            require_sky2_title_case(args.game, args.scenario_name, args.resume_latest)
        if args.with_sky1_background_updates:
            require_sky1_background_case(args.game,args.scenario_name,isolated=args.isolate_saves,
                                         state_trace=args.with_state_trace,background_trace=args.with_background_trace)
        if args.with_external_startup_trace and args.scenario_name!='core-lifecycle':
            raise ValueError('External startup trace requires core-lifecycle')
        if args.with_external_startup_timing:
            external_startup_timing(profile,args.with_external_startup_trace)
        if args.known_field_contract and (args.game not in ('sky1','sky2') or args.scenario_name!='core-lifecycle'
                or not args.isolate_saves or not args.save_fixture or not args.resume_latest):
            raise ValueError('Known field requires a Sky core profile, isolated fixture and builtin resume')
        if args.with_scene_loads and (args.game not in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto') or args.scenario_name!='core-lifecycle' or not args.isolate_saves or not args.save_fixture or not args.expected_scene_path or not args.with_application_state or (args.game in ('ysx','ysxpn') and not args.resume_latest) or (args.game in ('daybreak1','daybreak2','horizon','kyoto') and (not args.scene_preparation or args.resume_latest))):
            raise ValueError('Scene-load acceptance requires a supported core profile, profile-specific preparation, isolated fixture, exact expected path and application-state comparison')
        if args.scene_preparation and not args.with_scene_loads:raise ValueError('Scene preparation requires --with-scene-loads')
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
