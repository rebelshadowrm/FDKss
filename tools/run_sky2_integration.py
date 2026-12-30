"""Run one known-save Sky2 scenario; never reuse an existing game session."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import time

from export_battle import capture as capture_battle

# Exact subprocess diagnostics only. Retain compatibility with earlier console clients.
INITIAL_READ_GAPS = frozenset({
    'FDKss console timed out; the update thread may be paused',
    '[WinError 121] The semaphore timeout period has expired.',
    'FDKss console timed out during request write. Check game state before retrying.',
    'FDKss console timed out during reply read. Check game state before retrying.',
    'FDKss console timed out during acknowledgment write. Check game state before retrying.',
})

PINNED = "d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf"
STATE_LUA = """return '{"build_sha256":"'..fdk.call('game.build_sha256')..
'","scene":'..fdk.call('game.scene')..',"player":'..fdk.call('game.player')..
',"updates":'..fdk.call('game.update_info')..'}'"""


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def inventory(root):
    result = {}
    for f in sorted(Path(root).rglob('*')):
        if f.is_symlink() or f.is_junction(): raise ValueError("Save tree must not contain links or junctions")
        if f.is_file(): result[f.relative_to(root).as_posix()] = digest(f)
    return result


def tree_digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def check_scenario(value):
    if value.get('format') != 'fdkss.sky2-save-scenario' or value.get('version') != 1 or value.get('build_sha256') != PINNED:
        raise ValueError("Unsupported scenario/build")
    if value.get('save_file') != 'save170/savedata':
        raise ValueError("Only the calibrated first autosave scenario is supported")
    for key in ('save_sha256', 'save_tree_sha256', 'settings_sha256'):
        if not isinstance(value.get(key), str) or len(value[key]) != 64 or any(c not in '0123456789abcdef' for c in value[key]):
            raise ValueError("Scenario requires pinned " + key)
    if type(value.get('title_settle_seconds')) not in (int, float) or not 5 <= value['title_settle_seconds'] <= 30: raise ValueError('Bounded calibrated title settling required')
    position = value.get('position')
    if not isinstance(position, list) or len(position) != 3 or any(type(x) not in (int, float) or not math.isfinite(x) for x in position):
        raise ValueError("Scenario requires a finite saved position")
    if value.get('map_id') != 'mp2000': raise ValueError("Only the calibrated Krone Trail map is supported")
    return value


def compare_state(state, independent, scenario):
    if state.get('build_sha256') != PINNED: raise AssertionError("Console build identity mismatch")
    scene, player = state['scene'], state['player']
    if scene.get('available') is not True or player.get('available') is not True:
        raise AssertionError("Known save has no usable scene/player")
    position = [player['position'][k] for k in ('x', 'y', 'z')]
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in position+independent['position']):
        raise AssertionError("Non-finite player position")
    if scene['map_id'] != scenario['map_id'] or independent['map_id'] != scenario['map_id']:
        raise AssertionError("Wrong map after explicit save load")
    if player['actor']['address'].lower() != independent['player_address'].lower() or scene['object']['address'].lower() != independent['scene_address'].lower():
        raise AssertionError("Independent root identity mismatch")
    if math.dist(position, independent['position']) > .002:
        raise AssertionError("Independent player coordinates differ")
    if math.dist(position, scenario['position']) > .05:
        raise AssertionError("Loaded state differs from the pinned saved position")
    updates = state['updates']
    if updates['source'] != 'fdk.application.update' or type(updates['thread']) is not int or updates['thread'] <= 0 or type(updates['count']) is not int or updates['count'] <= 0:
        raise AssertionError("Invalid owner update evidence")


class Runner:
    def __init__(self, args, backend, command=None):
        self.args, self.backend = args, backend
        self.command = command or subprocess.run
        self.started = time.monotonic()
        self.deadline = self.started + args.timeout
        self.result = dict(format='fdkss.live-integration', version=1,
                           scenario='sky2-krone-trail-read-only', status='running',
                           started_utc=datetime.now(timezone.utc).isoformat(), phases=[],
                           assertions=[], cleanup={}, scope='Known-save read-only map/player/battle smoke; no combat/ownership acceptance')
        self.attached = False
        self.originals = None
        self.before = None
        self.settings = None
        self.output_created = False
        self.save_root = Path(args.save_root).resolve()
        self.output = Path(args.output).resolve()
        self.repo = Path(args.repo_root).resolve()

    def remaining(self):
        remaining = self.deadline-time.monotonic()
        if remaining <= 0: raise TimeoutError("Scenario deadline exhausted")
        return remaining

    def step(self, name, action):
        start = time.monotonic()
        phase = dict(name=name, status='running', started_utc=datetime.now(timezone.utc).isoformat(), elapsed_start=round(start-self.started, 4))
        self.result['phases'].append(phase)
        try:
            value = action()
            phase['status'] = 'passed'
            return value
        except Exception as error:
            phase.update(status='failed', error=str(error), error_type=type(error).__name__)
            raise
        finally:
            phase['seconds'] = round(time.monotonic()-start, 4)
            phase['completed_utc'] = datetime.now(timezone.utc).isoformat()

    def run_command(self, argv, limit=8):
        self.backend.guard()
        completed = self.command([str(v) for v in argv], cwd=self.repo,
                                 capture_output=True, text=True, encoding='utf8',
                                 creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0) if sys.platform=='win32' else 0,
                                 timeout=min(limit, self.remaining()), check=False)
        if completed.returncode:
            raise RuntimeError((completed.stderr or completed.stdout).strip()[-4000:])
        return completed.stdout.strip()

    def query(self, source, mod='IntegrationProbe'):
        return self.run_command([sys.executable, self.repo/'tools/console.py',
                                 self.backend.child.pid, mod, source,
                                 '--timeout', '1'], limit=5)

    def state(self):
        return json.loads(self.query(STATE_LUA))

    def poll(self, action, accept, timeout):
        until = min(self.deadline, time.monotonic()+timeout)
        last = None
        while time.monotonic() < until:
            self.remaining()
            last = action()
            if accept(last): return last
            time.sleep(min(.2, max(0, until-time.monotonic())))
        raise TimeoutError("State condition not reached before timeout; last=" + repr(last))

    def preflight(self):
        self.scenario = check_scenario(json.loads(Path(self.args.scenario).read_text(encoding='utf8')))
        if not self.save_root.is_dir(): raise ValueError("Save root missing")
        self.before = inventory(self.save_root)
        if self.before.get(self.scenario['save_file']) != self.scenario['save_sha256'] or tree_digest(self.before) != self.scenario['save_tree_sha256']:
            raise ValueError("Known-save bytes or menu inventory changed; recalibration required")
        setting = self.save_root.parent/'setting.json'
        if digest(setting) != self.scenario['settings_sha256']:
            raise ValueError("Control/settings fingerprint changed; recalibration required")
        self.prepare_stage(PINNED, dict(scenario_sha256=digest(self.args.scenario), settings_sha256=digest(setting)))

    def source_requirements(self):
        return ('tools/console.py', 'tools/verify_sky_restoration.py', 'src/windows/sky2_lifetimes.inc', 'include/fdkss/sky2_actor_types.inc')

    def prepare_stage(self, expected_hash, inputs):
        if self.output == self.save_root or self.save_root in self.output.parents: raise ValueError("Output must be outside the save tree")
        if self.output.exists(): raise ValueError("Output directory must be new")
        self.output.mkdir(parents=True)
        self.output_created = True
        # Retain complete byte copies for diagnosis; this runner never repairs or writes saves.
        shutil.copytree(self.save_root, self.output/'save-backup')
        self.settings = {}
        for name in ('setting.json', 'state.json'):
            f = self.save_root.parent/name
            if f.is_file():
                self.settings[name] = f.read_bytes()
                (self.output/('before-'+name)).write_bytes(self.settings[name])
        self.result['inputs'] = dict(inputs, executable_sha256=digest(self.args.executable), saves=self.before)
        if self.result['inputs']['executable_sha256'] != expected_hash: raise ValueError('Executable differs from pinned profile')
        for p in self.source_requirements():
            if not (self.repo/p).is_file(): raise ValueError("Full source checkout required: " + p)
        self.stage = self.output/'stage/bin'
        (self.stage/'Mods/IntegrationProbe/Scripts').mkdir(parents=True)
        source_bin = Path(self.args.bin_dir).resolve()
        for name in ('fdkss.dll', 'fdkss_inject.exe'):
            shutil.copy2(source_bin/name, self.stage/name)
        (self.stage/'Mods/IntegrationProbe/enabled.txt').write_text('')
        (self.stage/'Mods/IntegrationProbe/Scripts/main.lua').write_text('fdk.on("start", function() print("IntegrationProbe ready") end)\n')
        self.dll = self.stage/'fdkss.dll'
        self.injector = self.stage/'fdkss_inject.exe'
        self.result['stage'] = dict(path=str(self.stage), dll_sha256=digest(self.dll), injector_sha256=digest(self.injector))

    def bind_ready(self):
        try:
            return self.backend.bind()
        except StopIteration:
            return None  # Main image absent from an early loader snapshot.
        except OSError as error:
            if getattr(error, 'winerror', None) in (24, 299): return None
            raise

    def restoration_command(self, verify=False):
        return [sys.executable, self.repo/'tools/verify_sky_restoration.py', self.output/'identity.json', self.originals] + (['--verify'] if verify else ['--before-attach', '--with-resources'])

    def capture_originals(self):
        self.run_command(self.restoration_command(), limit=15)

    def restoration_pending(self, error):
        return 'Restoration incomplete:' in str(error)

    def require_window(self):
        self.backend.focus()

    def attach(self):
        self.originals = self.output/'originals.json'
        identity_file = self.output/'identity.json'
        identity_file.write_text(json.dumps(self.backend.original, indent=2), encoding='utf8')
        self.capture_originals()
        self.attached = True  # An attach timeout is uncertain, not permission to retry.
        self.run_command([self.injector, self.backend.child.pid, self.dll], limit=35)
        self.result['module'] = self.backend.module(self.dll)
        def initial_read_only_state():
            self.require_window()
            try:return self.state()
            except RuntimeError as error:
                # Initial Lua/pipe readiness can lag the first Framework frame.
                # Only this read-only query may be repeated, inside the existing
                # deadline. Never replay injection, writes or snapshot exports.
                if str(error).strip() not in INITIAL_READ_GAPS:
                    raise
                self.result.setdefault('initial_read_gaps',[]).append(dict(reason=str(error),observed_utc=datetime.now(timezone.utc).isoformat()))
                return None
        self.poll(initial_read_only_state, lambda s: s is not None and s['updates']['count'] > 0, 10)

    def load(self):
        self.backend.focus()
        self.result['inputs_sent'] = []
        if not getattr(self.args, 'resume_latest', False):
            time.sleep(min(self.scenario['title_settle_seconds'], self.remaining()))  # Calibrated logo/title wait, not proof of menu readiness.
            baseline = self.state()
            if baseline['scene'].get('available') or baseline['player'].get('available'):
                raise AssertionError("Fresh title process unexpectedly has gameplay state")
            self.result['title_state'] = baseline
            self.result['inputs_sent'] = []
            # Fresh calibration: Continue -> New Game+ -> Load -> first autosave -> Yes.
            # No native save/menu control has an accepted contract. These inputs are scoped
            # to the pinned executable, settings and complete save inventory above.
            for label, vk in [('select-new-game-plus', 83), ('select-load', 83), ('open-load', 13), ('select-first-autosave', 13), ('confirm-load', 13)]:
                self.remaining()
                self.backend.key(vk, 80)
                self.result['inputs_sent'].append(dict(label=label, vk=vk, held_ms=80))
                time.sleep(min(.7, self.remaining()))
        loaded = self.poll(self.state, lambda s: s['scene'].get('available') is True and s['player'].get('available') is True, 20)
        self.result['loaded_state'] = loaded
        self.check_samples()

    def check_samples(self):
        samples = []
        for _ in range(2):
            self.backend.focus()
            state = self.state()
            independent = self.backend.independent()
            compare_state(state, independent, self.scenario)
            samples.append(dict(api=state, independent=independent))
            time.sleep(min(.3, self.remaining()))
        first, second = [s['api']['updates'] for s in samples]
        if first['thread'] != second['thread'] or second['count'] <= first['count']:
            raise AssertionError("Owner identity changed or updates did not advance")
        battle = capture_battle(self.query)
        if not battle['available'] or battle['count'] != 0:
            raise AssertionError("Known idle field save has an unexpected battle roster")
        self.result['samples'], self.result['battle'] = samples, battle
        self.result['assertions'] = ['pinned-build', 'known-save-map-and-position', 'independent-scene-and-player-identities', 'independent-coordinate-comparison', 'owner-thread-stable-and-advancing', 'exported-empty-field-roster']

    def verify_restoration(self):
        self.run_command(self.restoration_command(verify=True), limit=4)
        return json.loads(Path(str(self.originals)+'.verified.json').read_text())

    def verify_save_preservation(self, errors):
        self.restore_save_isolation()
        after = inventory(self.save_root)
        cleanup = self.result['cleanup']
        cleanup['saves_unchanged'] = after == self.before
        cleanup['changed_saves'] = sorted(k for k in set(after)|set(self.before) if after.get(k) != self.before.get(k))
        if after != self.before:
            errors.append('Save bytes changed; preserved backup, no automatic repair or overwrite')
        # Restore only game-written configuration bytes after our process exited.
        if self.backend.child is not None and cleanup.get('owned_process_exited') and self.settings:
            restored = []
            for name, data in self.settings.items():
                path = self.save_root.parent/name
                if path.read_bytes() != data:
                    path.write_bytes(data)
                    restored.append(name)
            cleanup['configuration_restored'] = restored

    def cleanup(self):
        # Separate bounded cleanup budget; never send detach twice after a timeout.
        self.deadline = time.monotonic()+30
        errors = []
        if self.attached and (self.backend.child is None or self.backend.child.poll() is not None):
            errors.append('Process exited before hook restoration could be independently verified')
        if self.attached and self.backend.child is not None and self.backend.child.poll() is None:
            try:
                self.require_window()
                self.run_command([self.injector, self.backend.child.pid, self.dll, '--detach'], limit=18)
                until = min(self.deadline, time.monotonic()+8)
                while True:
                    try:
                        self.result['cleanup']['hooks_restored'] = self.verify_restoration()
                        break
                    except RuntimeError as error:
                        if not self.restoration_pending(error) or time.monotonic() >= until: raise
                        time.sleep(.2)
            except Exception as error:
                errors.append('Hook restoration: '+str(error))
        try:
            self.result['cleanup']['owned_process_exited'] = (self.backend.close(min(8, self.remaining())) if self.backend.child is not None else None)
        except Exception as error:
            errors.append('Owned process close: '+str(error))
        if self.before is not None:
            try:
                self.verify_save_preservation(errors)
            except Exception as error: errors.append('Preservation verification: '+str(error))
        self.result['cleanup']['errors'] = errors
        return not errors

    def restore_save_isolation(self):
        pass

    def run(self):
        error = None
        try:
            self.step('preflight-and-backup', self.preflight)
            self.result['launch_pid'] = self.step('launch-owned-process', self.backend.launch)
            self.step('bind-fresh-identity', lambda: self.poll(self.bind_ready, bool, 10))
            self.step('capture-originals-and-attach', self.attach)
            self.step('execute-scenario-and-assert', self.load)
        except (Exception, KeyboardInterrupt) as failure:
            error = failure
            self.result['error'] = dict(type=type(failure).__name__, message=str(failure))
        restored = self.step('cleanup', self.cleanup)
        if not restored: self.result['phases'][-1]['status'] = 'failed'
        self.result['status'] = 'passed' if error is None and restored else 'failed'
        self.result['seconds'] = round(time.monotonic()-self.started, 4)
        self.result['completed_utc'] = datetime.now(timezone.utc).isoformat()
        if self.output_created:
            (self.output/'result.json').write_text(json.dumps(self.result, indent=2, allow_nan=False)+'\n', encoding='utf8')
        return self.result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--save-root', type=Path, required=True)
    parser.add_argument('--scenario', type=Path, required=True)
    parser.add_argument('--bin-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='New private evidence directory; never commit its contents')
    parser.add_argument('--repo-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--timeout', type=float, default=90)
    args = parser.parse_args()
    if not 30 <= args.timeout <= 180: parser.error('timeout must be 30..180 seconds')
    if sys.platform != 'win32': parser.error('Live execution requires Windows')
    from sky2_live_backend import Backend
    value = Runner(args, Backend(args.executable)).run()
    print(json.dumps(dict(status=value['status'], output=str(args.output), error=value.get('error'), cleanup=value['cleanup']), indent=2))
    return 0 if value['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
