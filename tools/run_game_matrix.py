"""Sequential repeatable game tests from a private local manifest.

Preflight every selected case before launching any game. Reuses the shared
runner's staged DLLs, deadlines, save protection and cleanup. No native retry,
forced process termination or implicit save/navigation calibration is performed.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

from run_game_tests import external_startup_timing, require_sky1_background_case, require_sky2_title_case, select_profile, FRAMEWORK_TIMING_PROFILES

OPTIONS = {'with-diagnostics','with-state-trace','with-application-state','with-application-timing','with-scene-inventory','with-scene-actors','with-scene-actor-metadata','with-scene-actor-spatial',
           'with-background-trace','with-passive-checks','with-framework-timing','with-sky2-title-state','with-external-startup-trace',
           'with-external-startup-timing','with-sky1-background-updates',
           'with-application-viewport','with-inspector','with-scene-loads',
           'isolate-saves','resume-latest','with-current-scene','with-scene-trace'}
PATHS = {'executable','save_root','scenario_file','save_fixture','scene_preparation','known_field_contract','passive_batch_source','native_clock'}


def utc(): return datetime.now(timezone.utc).isoformat()


def load_cases(path, selected=()):
    path=Path(path).resolve()
    value=json.loads(path.read_text(encoding='utf8'))
    if not isinstance(value,dict) or set(value)!={'format','version','cases'} or (value['format'],value['version'])!=('fdkss.game-test-matrix',1):
        raise ValueError('Expected version1 fdkss.game-test-matrix object with cases')
    rows=value['cases']
    if not isinstance(rows,list) or not 1<=len(rows)<=64: raise ValueError('One to64 matrix cases required')
    cases=[];names=set()
    for row in rows:
        required={'id','game','scenario','executable','save_root'}
        allowed=required|PATHS|{'options','expected_scene_path','timeout'}
        if not isinstance(row,dict) or not required<=set(row)<=allowed:raise ValueError('Unknown/missing matrix case fields')
        name=row['id']
        if not isinstance(name,str) or not re.fullmatch('[a-z0-9][a-z0-9-]{0,63}',name) or name in names:
            raise ValueError('Unique safe lowercase case IDs required')
        names.add(name)
        profile=select_profile(row['game'],row['scenario'])
        options=row.get('options',[])
        if not isinstance(options,list) or any(not isinstance(o,str) or o not in OPTIONS for o in options) or len(options)!=len(set(options)):
            raise ValueError('Unknown/duplicate matrix options')
        case=dict(row,options=options,profile=profile)
        for key in PATHS&set(row):
            if not isinstance(row[key],str) or not row[key]:raise ValueError('Nonempty input paths required')
            case[key]=(path.parent/row[key]).resolve()
        timeout=row.get('timeout',90)
        if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 30<=timeout<=180:
            raise ValueError('Case timeout must be30..180 seconds')
        case['timeout']=timeout
        if 'resume-latest' in options and ('isolate-saves' not in options or not profile.get('resume_latest',{}).get('pinned_string_verified')):
            raise ValueError('Resume requires isolated saves and a proved build switch')
        if 'save_fixture' in case and ('isolate-saves' not in options or row['scenario']!='core-lifecycle'):
            raise ValueError('Separate save fixture requires isolated core scenario')
        if 'native_clock' in case and row['scenario']!='core-lifecycle':
            raise ValueError('NativeClock fixture requires core-lifecycle')
        if 'with-sky2-title-state' in options:
            require_sky2_title_case(row['game'], row['scenario'], 'resume-latest' in options)
        if 'with-sky1-background-updates' in options:
            require_sky1_background_case(row['game'],row['scenario'],isolated='isolate-saves' in options,
                state_trace='with-state-trace' in options,background_trace='with-background-trace' in options)
        if 'with-external-startup-trace' in options and row['scenario']!='core-lifecycle':
            raise ValueError('External startup trace requires core-lifecycle')
        if 'with-external-startup-timing' in options:
            external_startup_timing(profile,'with-external-startup-trace' in options)
        if row['scenario']!='core-lifecycle' and any(o in options for o in ('with-diagnostics','with-inspector','with-application-state','with-application-viewport','with-scene-loads')):
            raise ValueError('Core-only options used with saved-field')
        if 'with-application-state' in options and profile['family']=='sky':raise ValueError('No copied application-state profile for Sky')
        if 'with-current-scene' in options and (row['game'] not in ('kyoto','horizon','daybreak1','daybreak2','ysx','ysxpn') or row['scenario']!='core-lifecycle'):
            raise ValueError('Current scene requires supported non-Sky core lifecycle')
        if 'with-application-timing' in options and (row['game'] not in ('ysx','ysxpn') or row['scenario']!='core-lifecycle'):
            raise ValueError('Application timing requires supported Nordics core lifecycle')
        if 'with-framework-timing' in options and (row['game'] not in FRAMEWORK_TIMING_PROFILES or row['scenario']!='core-lifecycle'):
            raise ValueError('Framework timing requires a supported core lifecycle')
        if 'with-scene-inventory' in options and (row['game'] not in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto') or row['scenario']!='core-lifecycle'):
            raise ValueError('Scene inventory requires supported core lifecycle')
        if 'with-scene-actors' in options and (row['game'] not in ('ysx','ysxpn') or row['scenario']!='core-lifecycle'):
            raise ValueError('Scene actors requires supported Nordics core lifecycle')
        if 'with-scene-actor-metadata' in options and (row['game'] not in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto') or row['scenario']!='core-lifecycle'):
            raise ValueError('Scene actor metadata requires supported core lifecycle')
        if 'with-scene-actor-spatial' in options and (row['game'] not in ('ysx','ysxpn','daybreak2','daybreak1','horizon','kyoto') or row['scenario']!='core-lifecycle'):
            raise ValueError('Scene actor spatial copy requires a supported core lifecycle')
        if 'with-scene-trace' in options and not {'with-current-scene','with-state-trace'}<=set(options):
            raise ValueError('Scene traces require current-scene and state-trace options')
        if 'with-background-trace' in options and ('with-state-trace' not in options or row['scenario']!='core-lifecycle'):
            raise ValueError('Background traces require core-lifecycle and state-trace options')
        if 'passive_batch_source' in case and 'with-passive-checks' not in options:
            raise ValueError('Passive batch source requires with-passive-checks')
        if 'with-passive-checks' in options:
            if 'with-background-trace' not in options or row['scenario']!='core-lifecycle':
                raise ValueError('Passive checks require core-lifecycle and background traces')
            from prepare_passive_game_tests import configuration
            source=case.get('passive_batch_source');extra=dict(reuse_batch=source) if source else dict(with_owned_counts=True)
            configuration(row['game'],None,'IntegrationProbe',**extra)
        if 'with-inspector' in options and (profile['family']=='sky' or 'with-diagnostics' not in options):raise ValueError('Inspector requires non-Sky diagnostics')
        if 'with-application-viewport' in options and (row['game']!='kyoto' or 'with-application-state' not in options):raise ValueError('Viewport requires Kyoto application-state comparison')
        if 'with-scene-loads' in options and (row['game'] not in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto') or not {'isolate-saves','with-application-state'}<=set(options) or 'save_fixture' not in case or not isinstance(row.get('expected_scene_path'),str) or not row['expected_scene_path'] or (row['game'] in ('ysx','ysxpn') and 'resume-latest' not in options) or (row['game'] in ('daybreak1','daybreak2','horizon','kyoto') and ('scene_preparation' not in case or 'resume-latest' in options))):
            raise ValueError('Scene loads require a supported game and explicit isolated known-scene fixture')
        if 'scene_preparation' in case and ('with-scene-loads' not in options or row['game'] not in ('daybreak1','daybreak2','horizon','kyoto')):raise ValueError('Scene preparation requires a supported title-route scene-load case')
        if 'known_field_contract' in case and (row['game'] not in ('sky1','sky2') or row['scenario']!='core-lifecycle'
                or not {'isolate-saves','resume-latest'}<=set(options) or 'save_fixture' not in case):
            raise ValueError('Known field requires a Sky core profile, isolated fixture and builtin resume')
        if row['scenario']=='saved-field' and 'scenario_file' not in case:raise ValueError('Saved-field requires its exact private scenario file')
        cases.append(case)
    if set(selected)-names:raise ValueError('Requested case does not exist')
    return [c for c in cases if not selected or c['id'] in selected]


def preflight(cases, bin_dir, repo, output, check_dependencies=True):
    if output.exists():raise ValueError('Matrix output must be new')
    if check_dependencies and any(importlib.util.find_spec(name) is None for name in ('pefile','capstone')):
        raise ValueError('Use the documented interpreter with pinned pefile/Capstone dependencies')
    for name in ('fdkss.dll','fdkss_inject.exe'):
        if not (bin_dir/name).is_file():raise ValueError('Missing native input: '+name)
    if not (repo/'tools/run_game_tests.py').is_file():raise ValueError('Full source checkout required')
    for case in cases:
        exe=case['executable'];profile=case['profile']
        if exe.name.lower()!=profile['executable'] or hashlib.sha256(exe.read_bytes()).hexdigest()!=profile['sha256']:
            raise ValueError('Unknown executable for case '+case['id'])
        for key in ('save_root','save_fixture'):
            if key not in case:continue
            folder=case[key]
            if not folder.is_dir() or folder==output or folder in output.parents or output in folder.parents:
                raise ValueError('Existing save directories and separate output required')
        scenario=case.get('scenario_file',repo/'tests/live'/(case['game']+'_core_lifecycle.json'))
        data=json.loads(scenario.read_text(encoding='utf8'))
        if data.get('build_sha256')!=profile['sha256']:raise ValueError('Scenario differs from case executable')
        if case['scenario']=='core-lifecycle' and (data.get('format'),data.get('version'),data.get('game'),data.get('kind'))!=('fdkss.core-scenario',1,case['game'],'core-lifecycle'):
            raise ValueError('Core scenario differs from case profile')
        if case['scenario']=='saved-field':
            from run_sky2_integration import check_scenario,inventory,tree_digest,digest
            check_scenario(data)
            files=inventory(case['save_root'])
            if files.get(data['save_file'])!=data['save_sha256'] or tree_digest(files)!=data['save_tree_sha256'] or digest(case['save_root'].parent/'setting.json')!=data['settings_sha256']:
                raise ValueError('Known-save inventory/settings changed before matrix launch')
        case['scenario_file']=scenario
        if 'scene_preparation' in case:
            from scene_preparation import read
            read(case['scene_preparation'],profile,case.get('save_fixture'),case.get('expected_scene_path'))
        if 'known_field_contract' in case:
            from known_field import read_contract
            read_contract(case['known_field_contract'],profile,case['save_fixture'])
        if 'native_clock' in case:
            from game_test_inputs import native_clock_files,file_bytes,digest
            case['native_clock_inputs']={name:digest(file_bytes(path)) for name,path in native_clock_files(repo,case['native_clock']).items()}


def run_case(case, output, bin_dir, repo):
    from run_game_tests import Runner
    from game_live_backend import Backend
    args=SimpleNamespace(game=case['game'],scenario_name=case['scenario'],scenario=case['scenario_file'],
        executable=case['executable'],save_root=case['save_root'],bin_dir=bin_dir,repo_root=repo,
        output=output,timeout=case['timeout'],save_fixture=case.get('save_fixture'),
        expected_scene_path=case.get('expected_scene_path'),native_clock=case.get('native_clock'),
        native_clock_inputs=case.get('native_clock_inputs'),scene_preparation=case.get('scene_preparation'),
        known_field_contract=case.get('known_field_contract'),passive_batch_source=case.get('passive_batch_source'))
    for option in OPTIONS:setattr(args,option.replace('-','_'),option in case['options'])
    return Runner(args,Backend(args.executable,case['profile'],repo),case['profile']).run()


def clean_end(value):
    cleanup=value.get('cleanup',{})
    return (cleanup.get('owned_process_exited') is True and cleanup.get('saves_unchanged') is True and
            cleanup.get('errors')==[] and cleanup.get('save_isolation',{}).get('originals_restored',True) is True)


def write_atomic(path,value):
    temporary=path.with_suffix('.pending')
    temporary.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n',encoding='utf8')
    os.replace(temporary,path)


def execute(cases, output, bin_dir, repo, repeat=1, invoke=run_case, audit=None,input_provider=None):
    if type(repeat) is not int or not 1<=repeat<=20:raise ValueError('repeat must be1..20 fresh processes per case')
    if any('native_clock' in case and (input_provider is None or not case.get('native_clock_inputs')) for case in cases):
        raise ValueError('NativeClock matrix requires frozen preflight inputs')
    def native_inputs():
        return {name:hashlib.sha256((bin_dir/name).read_bytes()).hexdigest() for name in ('fdkss.dll','fdkss_inject.exe')}
    expected_binaries=native_inputs()
    output.mkdir(parents=True,exist_ok=False)
    result=dict(format='fdkss.game-matrix-result',version=2 if input_provider is not None else 1,status='running',started_utc=utc(),
                planned_runs=len(cases)*repeat,runs=[],native_inputs=expected_binaries,
                scope='Selected per-game scenarios; core results never imply gameplay/Actor/VM parity')
    destination=output/'matrix.json'
    write_atomic(destination,result)
    snapshot=None
    if input_provider is not None:
        from game_test_inputs import capture
        try:
            snapshot=capture(input_provider(),output/'input-snapshot')
            result['input_snapshot']=dict(receipt='input-snapshot/inputs.json',sha256=snapshot['content_sha256'],
                                          files=len(snapshot['files']),bytes=snapshot['total_bytes'],scope=snapshot['scope'])
        except (OSError,ValueError) as error:
            result.update(status='stopped',reason='Input snapshot failed before launch: '+str(error),completed_utc=utc())
            write_atomic(destination,result);return result
    def check_inputs():
        if native_inputs()!=expected_binaries:raise ValueError('Native inputs changed during matrix')
        if snapshot is not None:
            from game_test_inputs import verify,environment
            verify(input_provider(),snapshot)
            if environment()!=snapshot['environment']:raise ValueError('Recorded Python environment changed during matrix')
    for iteration in range(1,repeat+1):
        for case in cases:
            try:
                check_inputs()
            except (OSError,ValueError) as error:
                result.update(status='stopped',reason=str(error));break
            if (output/'STOP').exists():
                result.update(status='stopped',reason='STOP file observed between fully cleaned trials');break
            name=f"{case['id']}-{iteration:02}"
            row=dict(case=case['id'],game=case['game'],scenario=case['scenario'],iteration=iteration,
                     options=case['options'],output=name,status='running',started_utc=utc())
            result['runs'].append(row);write_atomic(destination,result)
            value=None
            try:
                value=invoke(case,output/name,bin_dir,repo)
                row.update(status=value['status'],error=value.get('error'),cleanup=value.get('cleanup'),completed_utc=utc())
                if 'stage' in value and (value['stage']['dll_sha256']!=expected_binaries['fdkss.dll'] or value['stage']['injector_sha256']!=expected_binaries['fdkss_inject.exe']):
                    row['status']='failed';row['error']='Trial staged native inputs differ from matrix build'
                if value['status']=='passed' and audit is not None:
                    row['audit']=audit(output/name,'with-state-trace' in case['options'])
                    if row['audit']['status']!='passed':row['status']='failed'
                if snapshot is not None:
                    row['input_snapshot_sha256']=snapshot['content_sha256']
                    if value['status']=='passed':
                        from game_test_inputs import staged_mods
                        row['staged_mod_inputs']=staged_mods(value['stage']['path'],snapshot,case['options'],
                            native_clock_case=case['id'] if 'native_clock' in case else None)
                if not clean_end(value):
                    result.update(status='stopped',reason='Cleanup incomplete; no further game launches')
                if (value.get('error') or {}).get('type')=='KeyboardInterrupt':
                    result.update(status='stopped',reason='Operator interrupted trial; shared runner performed cleanup')
                try:check_inputs()
                except (OSError,ValueError) as error:
                    row.update(status='failed',input_error=str(error))
                    result.update(status='stopped',reason='Inputs changed during completed trial; no further game launches')
            except (Exception,KeyboardInterrupt) as error:
                row.update(status='failed',error=dict(type=type(error).__name__,message=str(error)),completed_utc=utc())
                known_clean=value is not None and clean_end(value)
                result.update(status='stopped',reason='Post-trial validation raised; completed cleanup retained, no further launches' if known_clean else 'Runner raised without a complete cleanup receipt; no replay or forced termination')
            write_atomic(destination,result)
            print(json.dumps(dict(case=name,status=row['status'])),flush=True)
            if result['status']=='stopped':break
        if result['status']=='stopped':break
    if snapshot is not None:
        from game_test_inputs import audit as audit_inputs
        try:result['input_snapshot']['audit']=audit_inputs(output/'input-snapshot',snapshot['content_sha256'])
        except (OSError,ValueError,KeyError,TypeError) as error:
            result.update(status='stopped',reason='Saved input snapshot failed consistency: '+str(error))
    if result['status']=='running':result['status']='passed' if all(r['status']=='passed' for r in result['runs']) else 'failed'
    result['completed_utc']=utc();write_atomic(destination,result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--bin-dir',type=Path,required=True)
    parser.add_argument('--repo-root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--case',action='append',default=[])
    parser.add_argument('--repeat',type=int,default=1)
    parser.add_argument('--plan',action='store_true',help='Validate all selected inputs and show cases without launching or writing')
    args=parser.parse_args()
    try:
        if not 1<=args.repeat<=20:raise ValueError('repeat must be1..20')
        cases=load_cases(args.manifest,args.case)
        repo=args.repo_root.resolve();bin_dir=args.bin_dir.resolve();output=args.output.resolve()
        preflight(cases,bin_dir,repo,output)
        from game_test_inputs import collect,inspect
        input_provider=lambda:{**collect(repo,Path(__file__).resolve().parent,cases),
                               'matrix/manifest.json':args.manifest.resolve()}
        if args.plan:
            result=dict(status='planned',runs=len(cases)*args.repeat,cases=[c['id'] for c in cases],
                        selected_inputs=inspect(input_provider()))
            native_clock={case['id']:case['native_clock_inputs'] for case in cases if 'native_clock' in case}
            if native_clock:result['native_clock']=native_clock
            print(json.dumps(result,indent=2));return 0
        if sys.platform!='win32':raise ValueError('Live matrix execution requires Windows')
        from game_test_report import audit
        result=execute(cases,output,bin_dir,repo,args.repeat,audit=audit,
                       input_provider=input_provider)
        print(json.dumps(dict(status=result['status'],receipt=str(output/'matrix.json'),completed_runs=len(result['runs']),planned_runs=result['planned_runs']),indent=2))
        return 0 if result['status']=='passed' else 1
    except (OSError,ValueError,KeyError,TypeError) as error:
        print(json.dumps(dict(status='refused',error=str(error))));return 2


if __name__=='__main__':raise SystemExit(main())
