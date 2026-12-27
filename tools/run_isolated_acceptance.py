"""Build, test and optionally run a staged Release candidate on a protected fixture."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from game_process_resources import utc
from game_test_saves import write_journal
from prepare_passive_game_tests import output_preflight
from run_game_tests import select_profile
from run_isolated_game_test import WINDOW_STATES, plan, read_contract
from run_sky2_integration import digest


FORMAT = 'fdkss.isolated-acceptance'
BUILD_SECONDS = 900
TEST_SECONDS = 180
INSTALL_SECONDS = 90
BINARIES = ('fdkss.dll','fdkss_inject.exe')


def build_tools(directory):
    cache = directory/'CMakeCache.txt'
    if not cache.is_file() or cache.stat().st_size > 1024*1024:
        raise ValueError('Expected a configured FDKss CMake build directory')
    values = {}
    for line in cache.read_text(encoding='utf-8-sig').splitlines():
        if line.startswith(('#','//')) or '=' not in line:
            continue
        key, value = line.split('=',1)
        values[key.split(':',1)[0]] = value
    configs = values.get('CMAKE_CONFIGURATION_TYPES','').split(';')
    multi = any(configs)
    if (values.get('CMAKE_PROJECT_NAME') != 'FDKss' or
            (multi and 'Release' not in configs) or
            (not multi and values.get('CMAKE_BUILD_TYPE') != 'Release')):
        raise ValueError('Use the documented FDKss Release configuration')
    source = Path(values['CMAKE_HOME_DIRECTORY']).resolve(strict=True)
    cmake = Path(values['CMAKE_COMMAND']).resolve(strict=True)
    ctest = Path(values['CMAKE_CTEST_COMMAND']).resolve(strict=True)
    if not (source/'CMakeLists.txt').is_file() or not cmake.is_file() or not ctest.is_file():
        raise ValueError('Configured source or CMake/CTest executable is unavailable')
    return source, cmake, ctest, multi


def check_live_options(config, *, external_only, actor_methods, audio_sessions, authored_script, read_only_station,
                       class_observer=False,scene_history=False,startup_audio=False,time_scale=False,placement=False,
                       resource_edit=False,character_health=False,character_pose=False):
    if ((config.get('external_only') and not (external_only or class_observer or character_pose or character_health or scene_history)) or
            (external_only and (actor_methods or authored_script))):
        raise ValueError('External-only acceptance requires a compatible protected profile and no native operations')
    if class_observer and (external_only or 'preferences_directory' not in config):
        raise ValueError('Actor class observer acceptance requires a combined Actor native profile')
    if character_pose and (external_only or config['game'] not in ('ysx','ysxpn','horizon') or not startup_audio):
        raise ValueError('Selected pose requires a supported native profile and startup audio observation')
    if character_health and (external_only or config['game'] not in ('ysx','ysxpn') or not startup_audio):
        raise ValueError('Controlled-health acceptance requires a Nordics native profile and startup audio observation')
    if time_scale and (external_only or config['game'] not in ('sky1','sky2')):
        raise ValueError('Conditional time-scale acceptance requires a pinned Sky native profile')
    if placement and (external_only or config['game']!='sky2'):
        raise ValueError('Placement acceptance requires a pinned Sky2 native profile')
    if resource_edit and (external_only or config['game']!='sky2'):
        raise ValueError('CP edit acceptance requires a pinned Sky2 native profile')
    if scene_history:
        from isolated_scene_history import GAMES

        if (config['game'] not in GAMES or config['window_state']!='unminimized' or
                external_only or class_observer or character_pose or character_health or actor_methods or authored_script):
            raise ValueError('Scene history acceptance requires a supported unminimized startup stage as the sole native check')
    if startup_audio and not (audio_sessions and read_only_station):
        raise ValueError('Startup audio requires the read-only station and exact audio probe')
    if 'preferences_directory' in config:
        if not audio_sessions or not read_only_station:
            raise ValueError('Protected scene Release acceptance requires the read-only station and audio')
        if not external_only and (config['window_state']!='unminimized' or actor_methods or authored_script):
            raise ValueError('Protected scene native acceptance requires the unminimized Actor details route')


def live_selection(game, window_state, executable, fixture, contract, actor_methods, output, *,
                   audio_sessions=False, authored_script=False, read_only_station=False, external_only=False,
                   clock_only=False,class_observer=False,scene_history=False,startup_audio=False,time_scale=False,placement=False,
                   resource_edit=False,gpu_observation=False,character_health=False,character_pose=False):
    audio_sessions = audio_sessions or startup_audio
    supplied = [value is not None for value in (game,executable,fixture,contract)]
    if not any(supplied) and not any((actor_methods,audio_sessions,authored_script,read_only_station,external_only,
                                     clock_only,class_observer,scene_history,time_scale,placement,resource_edit,
                                     gpu_observation,character_health,character_pose)):
        return None
    if not all(supplied):
        raise ValueError('Live acceptance requires --game, --executable, --fixture and --field-contract')
    config = plan(game,window_state)
    external_only = external_only or (config.get('external_only',False) and
                                      not (class_observer or character_pose or character_health or scene_history))
    check_live_options(config,external_only=external_only,actor_methods=actor_methods,audio_sessions=audio_sessions,
                       authored_script=authored_script,read_only_station=read_only_station,class_observer=class_observer,
                       scene_history=scene_history,startup_audio=startup_audio,time_scale=time_scale,placement=placement,
                       resource_edit=resource_edit,character_health=character_health,character_pose=character_pose)
    paired = 'preferences_directory' in config
    if sys.platform != 'win32':
        raise ValueError('Live acceptance requires Windows')
    from game_test_desktop import local_app_data, saved_games

    executable, fixture, contract = (path.resolve(strict=True) for path in (executable,fixture,contract))
    game_data = (saved_games()/'FALCOM'/config['data_directory']).resolve()
    protected = (executable.parent,fixture,game_data)
    if paired:
        protected += ((local_app_data()/'Falcom'/config['preferences_directory']).resolve(),)
    if any(output.is_relative_to(path) for path in protected):
        raise ValueError('Acceptance output must be outside the game installation, protected data and fixture')
    if executable.name.lower() != config['executable'] or digest(executable) != config['executable_sha256']:
        raise ValueError('Live acceptance executable differs from the selected exact game')
    profile = select_profile(game,'core-lifecycle')
    read_contract(contract,profile,fixture)
    if authored_script:
        from isolated_script_authoring import prepare

        prepare()
    return dict(game=game,window_state=config['window_state'],executable=executable,fixture=fixture,contract=contract,
                actor_methods=actor_methods,audio_sessions=audio_sessions,authored_script=authored_script,
                read_only_station=read_only_station,external_only=external_only,clock_only=clock_only,
                class_observer=class_observer,scene_history=scene_history,startup_audio=startup_audio,time_scale=time_scale,
                placement=placement,resource_edit=resource_edit,gpu_observation=gpu_observation,
                character_health=character_health,character_pose=character_pose)


def command(arguments, source, environment, output, name, timeout):
    path = output/(name+'.log')
    row = dict(name=name,status='failed',log=path.name)
    with path.open('x',encoding='utf8') as stream:
        try:
            result = subprocess.run([str(argument) for argument in arguments],cwd=source,env=environment,
                                    stdout=stream,stderr=subprocess.STDOUT,timeout=timeout)
            row.update(exit_code=result.returncode,status='passed' if result.returncode==0 else 'failed')
        except subprocess.TimeoutExpired:
            row['error'] = f'Exceeded {timeout} seconds'
        except OSError as error:
            row['error'] = str(error)[:512]
    row['log_sha256'] = digest(path)
    return row


def run(directory, output, *, live=None, private_tests=False):
    if type(private_tests) is not bool:
        raise ValueError('Private CTest selection must be boolean')
    directory = directory.resolve(strict=True)
    source, cmake, ctest, multi = build_tools(directory)
    output.mkdir()
    receipt_path = output/'acceptance.json'
    authored = bool(live and live.get('authored_script'))
    receipt = dict(format=FORMAT,version=3 if authored else 2,status='running',mode='live' if live else 'offline',
                   started_utc=utc(),source=str(source),build=str(directory),configuration='Release',
                   steps=[],active_step=None,private_ctest=private_tests)
    if live:
        receipt['selection'] = dict(game=live['game'],window_state=live['window_state'],
                                    actor_methods=live['actor_methods'])
        if live.get('audio_sessions'):
            receipt['selection']['audio_sessions'] = True
        if authored:
            receipt['selection']['authored_script'] = True
        if live.get('read_only_station'):
            receipt['selection']['read_only_station'] = True
        if live.get('external_only'):
            receipt['selection']['external_only'] = True
        if live.get('clock_only'):
            receipt['selection']['clock_only'] = True
        if live.get('class_observer'):
            receipt['selection']['class_observer'] = True
        if live.get('character_pose'):
            receipt['selection']['character_pose'] = True
        if live.get('character_health'):
            receipt['selection']['character_health'] = True
        if live.get('scene_history'):
            receipt['selection']['scene_history'] = True
        if live.get('startup_audio'):
            receipt['selection']['startup_audio'] = True
        if live.get('time_scale'):
            receipt['selection']['time_scale'] = True
        if live.get('placement'):
            receipt['selection']['placement'] = True
        if live.get('resource_edit'):
            receipt['selection']['resource_edit'] = True
        if live.get('gpu_observation'):
            receipt['selection']['gpu_observation'] = True
    environment = dict(os.environ,MSBUILDDISABLENODEREUSE='1')
    environment.pop('FDKSS_PRIVATE_EVIDENCE',None)

    def begin(name):
        receipt['active_step'] = name
        write_journal(receipt_path,receipt)

    def finish(row):
        receipt['steps'].append(row)
        if row['status'] != 'passed':
            raise ValueError(f"{row['name']} failed")
        receipt['active_step'] = None
        write_journal(receipt_path,receipt)

    def run_step(name, arguments, timeout):
        begin(name)
        finish(command(arguments,source,environment,output,name,timeout))

    try:
        run_step('build',[cmake,'--build',directory,'--config','Release','--parallel','4'],BUILD_SECONDS)
        tests = [ctest,'--test-dir',directory,'-C','Release','--parallel','4','--output-on-failure','--no-tests=error']
        run_step('ctest-public',tests,TEST_SECONDS)
        if private_tests:
            environment['FDKSS_PRIVATE_EVIDENCE'] = '1'
            run_step('ctest-private',tests,TEST_SECONDS)
        if live:
            from audio_session_observation import PROBE
            from isolated_copy_search import checked_binary
            from isolated_game_report import report
            from run_isolated_game_test import run as run_fixture

            stage = output/'candidate'
            bin_dir = stage/'bin'
            compiled = directory/'Release' if multi else directory
            begin('stage-candidate')
            hashes = {name:digest(checked_binary(compiled/name)) for name in BINARIES}
            audio = stage/'tools'/PROBE if live.get('audio_sessions') else None
            expected_audio_sha = digest(checked_binary(compiled/PROBE)) if audio is not None else None
            row = command([cmake,'--install',directory,'--config','Release','--prefix',stage],
                          source,environment,output,'stage-candidate',INSTALL_SECONDS)
            authored_sha = None
            if row['status'] == 'passed':
                staged = {name:digest(checked_binary(bin_dir/name)) for name in BINARIES}
                staged_audio_sha = digest(checked_binary(audio)) if audio is not None else None
                if hashes != staged or expected_audio_sha != staged_audio_sha:
                    row.update(status='failed',error='Staged binaries differ from the completed Release build')
                elif authored:
                    from isolated_script_authoring import preflight

                    try:
                        authored_sha = preflight(stage,compiled)
                    except (OSError,ValueError,RuntimeError,KeyError) as error:
                        row.update(status='failed',error=str(error)[:512])
                if row['status'] == 'passed':
                    receipt['candidate'] = dict(binaries=staged,stage='candidate')
                    if staged_audio_sha is not None:
                        receipt['candidate']['audio_probe_sha256'] = staged_audio_sha
                    if authored_sha is not None:
                        receipt['candidate']['authored_preflight_sha256'] = authored_sha
            finish(row)
            begin('live')
            external = live.get('external_only',False)
            captured = run_fixture(live['game'],live['window_state'],live['executable'],live['fixture'],live['contract'],
                                   output/'live',native_bin=None if external else bin_dir,
                                   native_sha256=None if external else hashes['fdkss.dll'],
                                   native_actor_methods=live['actor_methods'],audio_probe=audio,
                                   native_authored_script=authored,authored_preflight_sha256=authored_sha,
                                   read_only_station=live.get('read_only_station',False),clock_only=live.get('clock_only',False),
                                   native_class_observer=live.get('class_observer',False),
                                   native_scene_history=live.get('scene_history',False),startup_audio=live.get('startup_audio',False),
                                   native_time_scale=live.get('time_scale',False),native_placement=live.get('placement',False),
                                   native_resource_edit=live.get('resource_edit',False),
                                   gpu_observation=live.get('gpu_observation',False),
                                   native_character_health=live.get('character_health',False),
                                   native_character_pose=live.get('character_pose',False))
            row = dict(name='live',status=captured['status'],receipt='live/result.json',
                       receipt_sha256=digest(output/'live/result.json'))
            if captured['status'] == 'passed':
                row['observation'] = report(output/'live/result.json')
                if authored_sha is not None:
                    from isolated_script_authoring import verify_live_preflight,verify_preflight

                    proof,_ = verify_preflight(stage,authored_sha)
                    verify_live_preflight(output/'live/native',proof)
            else:
                row['error'] = captured.get('error')
                row['cleanup'] = captured.get('cleanup')
            finish(row)
        receipt['status'] = 'passed'
    except (OSError,ValueError,RuntimeError,KeyError,KeyboardInterrupt) as error:
        receipt.update(status='failed',error=dict(type=type(error).__name__,message=str(error)[:512]))
    finally:
        receipt['completed_utc'] = utc()
        write_journal(receipt_path,receipt)
    return receipt


def main():
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--build',type=Path)
    mode.add_argument('--report',type=Path,help='audit a saved acceptance.json without reopening its build or game')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--with-private-evidence',action='store_true')
    parser.add_argument('--game')
    parser.add_argument('--window-state',choices=WINDOW_STATES,help='use the game profile default when omitted')
    parser.add_argument('--executable',type=Path)
    parser.add_argument('--fixture',type=Path)
    parser.add_argument('--field-contract',type=Path)
    parser.add_argument('--with-native-actor-methods',action='store_true')
    parser.add_argument('--with-audio-sessions',action='store_true')
    parser.add_argument('--with-startup-audio',action='store_true',help='sample owned audio from launch until before teardown')
    parser.add_argument('--with-authored-script',action='store_true')
    parser.add_argument('--read-only-station',action='store_true')
    parser.add_argument('--external-only',action='store_true',help='observe the owned game without using the staged FDKss DLL')
    parser.add_argument('--clock-only',action='store_true',help='require clock movement and a valid Present observation')
    parser.add_argument('--with-native-class-observer',action='store_true',help='verify the native Scene class observation')
    parser.add_argument('--with-native-character-pose',action='store_true',help='compare the selected character pose with independent memory')
    parser.add_argument('--with-native-character-health',action='store_true',
                        help='compare controlled-character health and callback on a pinned Nordics stage')
    parser.add_argument('--with-native-scene-history',action='store_true',help='verify Scene-load history at protected startup on Nordics, Daybreak or Horizon')
    parser.add_argument('--with-native-time-scale',action='store_true',help='verify a conditional Sky time-scale edit and detach restoration')
    parser.add_argument('--with-native-placement',action='store_true',help='verify a protected Sky2 X adjustment and restoration')
    parser.add_argument('--with-native-resource-edit',action='store_true',help='verify a guarded Sky2 CP edit and restoration')
    parser.add_argument('--with-gpu-observation',action='store_true',help='sample the owned Windows GPU Engine Running Time counters')
    args = parser.parse_args()
    try:
        if args.report is not None:
            if (any(value is not None for value in (args.output,args.game,args.executable,args.fixture,args.field_contract,args.window_state)) or
                    args.with_private_evidence or args.with_native_actor_methods or args.with_audio_sessions or
                    args.with_authored_script or args.read_only_station or args.external_only or args.clock_only or
                    args.with_native_class_observer or args.with_native_character_pose or args.with_native_character_health or args.with_native_scene_history or args.with_startup_audio or
                    args.with_native_time_scale or args.with_native_placement or args.with_native_resource_edit or args.with_gpu_observation):
                raise ValueError('Saved report mode takes only the receipt path')
            from isolated_acceptance_report import report

            result = report(args.report)
            print(json.dumps(result,indent=2))
            return 0 if result['status']=='passed' else 1
        if args.output is None:
            raise ValueError('The build workflow requires --output')
        output = output_preflight(args.output).resolve()
        selection = live_selection(args.game,args.window_state,args.executable,args.fixture,args.field_contract,
                                   args.with_native_actor_methods,output,audio_sessions=args.with_audio_sessions,
                                   authored_script=args.with_authored_script,read_only_station=args.read_only_station,
                                   external_only=args.external_only,clock_only=args.clock_only,class_observer=args.with_native_class_observer,
                                   scene_history=args.with_native_scene_history,startup_audio=args.with_startup_audio,
                                   time_scale=args.with_native_time_scale,placement=args.with_native_placement,
                                   resource_edit=args.with_native_resource_edit,gpu_observation=args.with_gpu_observation,
                                   character_health=args.with_native_character_health,character_pose=args.with_native_character_pose)
        result = run(args.build,output,live=selection,private_tests=args.with_private_evidence)
    except (OSError,ValueError,TypeError,KeyError,RecursionError) as error:
        print(json.dumps(dict(status='refused',error=str(error)[:512])))
        return 2
    print(json.dumps(dict(status=result['status'],mode=result['mode'],receipt=str(output/'acceptance.json'),
                          failed_step=result['active_step'],error=result.get('error')),indent=2))
    return 0 if result['status']=='passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
