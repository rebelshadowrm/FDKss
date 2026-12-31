"""Exercise the Windows Lua and native authoring workflow from an install."""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


PROBE = """\
local initial_instance

function verify_clock(frame)
    local sample, revision, instance = fdk.read_mod_snapshot("NativeClock", "update_counts", 1)
    local frames, pre, post, thread = sample:match("^(%d+) (%d+) (%d+) (%d+)$")
    assert(tonumber(frames) == frame and pre == "0" and post == "0")
    assert(tonumber(thread) > 0 and revision > 0 and instance > 0)
    assert(fdk.read_mod_snapshot("NativeClock", "update_counts", 2) == nil)
    return instance
end

function capture_initial_instance()
    initial_instance = verify_clock(2)
end

function verify_reloaded_instance()
    assert(initial_instance and verify_clock(1) ~= initial_instance)
end
"""

COMMANDS = """\
exec ClockSettings assert(set_clock_sample_frames(1))
tick 0.25
tick 0.25
exec RuntimeDiagnostics local row = fdk.decode_json(diagnostics_snapshot()); assert(row.native_game == false and row.updates == 2 and row.samples == 2)
exec AuthorProbe capture_initial_instance()
exec NativeClock local seconds, frames = fdk.invoke("native.clock"); assert(seconds == 0.5 and frames == 2)
exec AuthorProbe assert(fdk.save_new_data("author-probe.txt", "owned"))
reload NativeClock
exec AuthorProbe assert(fdk.read_mod_snapshot("NativeClock", "update_counts", 1) == nil)
tick 0.25
exec AuthorProbe verify_reloaded_instance()
exec NativeClock local seconds, frames = fdk.invoke("native.clock"); assert(seconds == 0.25 and frames == 1)
exec AuthorProbe prior = verify_clock(1)
exec NativeClock assert(fdk.request_self_reload()); assert(not fdk.request_self_reload()); assert(fdk.reload_status() == "queued")
exec AuthorProbe assert(verify_clock(1) == prior)
tick 0.25
exec AuthorProbe assert(prior and verify_clock(1) ~= prior)
exec RuntimeDiagnostics local row = fdk.decode_json(diagnostics_snapshot()); assert(row.updates == 4 and row.samples == 4)
exec AuthorProbe assert(fdk.request_self_reload())
tick 0.25
exec AuthorProbe assert(prior == nil and fdk.reload_status() == "idle"); verify_clock(2)
reload AuthorProbe
exec AuthorProbe assert(fdk.read_data("author-probe.txt") == "owned"); assert(not fdk.save_new_data("author-probe.txt", "overwrite"))
exec NativeClock assert(fdk.request_self_reload())
unload NativeClock
exec AuthorProbe assert(fdk.read_mod_snapshot("NativeClock", "update_counts", 1) == nil)
tick 0.25
exec AuthorProbe assert(fdk.read_mod_snapshot("NativeClock", "update_counts", 1) == nil)
exec RuntimeDiagnostics local row = fdk.decode_json(diagnostics_snapshot()); assert(row.updates == 6 and row.samples == 6)
"""


FAILED_RELOAD_COMMANDS = """\
exec ClockSettings assert(set_clock_sample_frames(1))
tick 0.25
exec AuthorProbe saved_instance = verify_clock(1)
reload nativeclock
exec NativeClock assert(fdk.save_new_data("reject-reload.txt", "yes"))
reload NativeClock
tick 0.25
exec AuthorProbe assert(verify_clock(2) == saved_instance); return "working NativeClock instance retained"
exec RuntimeDiagnostics local row = fdk.decode_json(diagnostics_snapshot()); assert(row.updates == 2 and row.samples == 2); return "other mod still ticking"
exec NativeClock assert(fdk.request_self_reload())
tick 0.25
exec NativeClock assert(fdk.reload_status() == "failed")
tick 0.25
exec AuthorProbe assert(verify_clock(4) == saved_instance); return "failed self reload retained the same instance"
exec RuntimeDiagnostics local row = fdk.decode_json(diagnostics_snapshot()); assert(row.updates == 4 and row.samples == 4)
quit
"""


def check_failed_reload(host, mods, output):
    failure_mods = output / "failed-reload-mods"
    shutil.copytree(mods, failure_mods)
    script = failure_mods / "NativeClock" / "Scripts" / "main.lua"
    original = script.read_text(encoding="utf-8")
    script.write_text(
        'if fdk.read_data("reject-reload.txt") then error("controlled installed reload failure") end\n' + original,
        encoding="utf-8",
    )
    run = subprocess.run([str(host), str(failure_mods)], cwd=output, input=FAILED_RELOAD_COMMANDS,
                         capture_output=True, encoding="utf-8", timeout=30, check=True)
    (output / "failed-reload.stdout.log").write_text(run.stdout, encoding="utf-8")
    (output / "failed-reload.stderr.log").write_text(run.stderr, encoding="utf-8")
    lines = run.stdout.splitlines()
    errors = [line for line in run.stderr.splitlines() if line.startswith("Status ")]
    diagnostics = sum(line.startswith("[NativeClock] ") and line.endswith("controlled installed reload failure")
                      for line in lines)
    alias_error = "exact" if (failure_mods / "nativeclock").exists() else "not enabled"
    if (len(errors) != 2 or alias_error not in errors[0] or "previous mod retained" not in errors[1] or
            diagnostics != 2 or any(line.startswith("[nativeclock] ") for line in lines) or
            "working NativeClock instance retained" not in lines or "other mod still ticking" not in lines or
            "failed self reload retained the same instance" not in lines or
            lines.count("[NativeClock] NativeClock started") != 3 or
            lines.count("[NativeClock] NativeClock stopped") != 3):
        raise RuntimeError(f"Failed replacement did not preserve both installed mods: {run.stderr.strip()}")


def check_requirements(host, mods, output):
    """Require a Lua service in the rebuilt hybrid and read it from an earlier-sorting client."""
    root = output / "requirements"
    clock = root / "NativeClock"
    shutil.copytree(mods / "NativeClock", clock)
    (clock / "fdkss.requires").write_text("ZuluService\n", encoding="ascii")
    with (clock / "Scripts" / "main.lua").open("a", encoding="utf-8") as script:
        script.write("""
local ready = assert(fdk.read_mod_snapshot('ZuluService', 'ready', 1))
assert(fdk.binding_kind('native.clock') == 'typed')
fdk.publish_mod_snapshot('service', 1, ready)
""")
    client = root / "AlphaClient"
    (client / "Scripts").mkdir(parents=True)
    (client / "enabled.txt").touch()
    (client / "fdkss.requires").write_bytes(b"NativeClock\r\n")
    (client / "Scripts" / "main.lua").write_text("""
local _, _, id = fdk.read_mod_snapshot("NativeClock", "service", 1)
assert(id and id > 0)
print("client ready")
fdk.on("update", function()
    local sample, _, owner = fdk.read_mod_snapshot("NativeClock", "update_counts", 1)
    assert(owner == id and sample:match("^1 "))
    print("client saw first frame")
end)
fdk.on("stop", function() print("client stopped") end)
""", encoding="ascii")
    service = root / "ZuluService"
    (service / "Scripts").mkdir(parents=True)
    (service / "Scripts" / "main.lua").write_text("""
fdk.publish_mod_snapshot("ready", 1, "available")
fdk.on("stop", function() print("provider stopped") end)
""", encoding="ascii")
    assets = root / "ContentPack"
    (assets / "Assets").mkdir(parents=True)
    (assets / "enabled.txt").touch()
    (assets / "fdkss.requires").write_text("AlphaClient\n", encoding="ascii")

    def launch(label):
        run = subprocess.run([str(host), "--batch", str(root)], input="tick 0.25\nquit\n",
                             cwd=output, capture_output=True, encoding="utf-8", timeout=30, check=True)
        (output / f"requirements-{label}.log").write_text(run.stdout, encoding="utf-8")
        if run.stderr or "stack traceback" in run.stdout:
            raise RuntimeError(f"Installed requirements check failed during {label}")
        return run.stdout.splitlines()

    blocked = launch("disabled")
    if (len(blocked) != 3 or
            "[NativeClock] missing or disabled required mod ZuluService" not in blocked or
            "[AlphaClient] required mod NativeClock is unavailable" not in blocked or
            "[ContentPack] required mod AlphaClient is unavailable" not in blocked):
        raise RuntimeError("A disabled provider did not block the hybrid before native startup")
    (service / "enabled.txt").touch()
    started = launch("enabled")
    # With no settings publisher the native observer reports the default
    # interval on the owner thread before the client's first update.
    settings = r"\[NativeClock\] ClockSettings interval 60 \(instance 0 revision 0, thread [1-9]\d*\)"
    if len(started) != 11 or not re.fullmatch(settings, started[6]):
        raise RuntimeError(f"Missing initial native settings observation: {started!r}")
    if started != [
        "[ZuluService] loaded", "[NativeClock] NativeClock started", "[NativeClock] loaded",
        "[AlphaClient] client ready", "[AlphaClient] loaded",
        "[ContentPack] loaded content-only mod; content requires a supporting adapter",
        started[6], "[AlphaClient] client saw first frame", "[AlphaClient] client stopped",
        "[NativeClock] NativeClock stopped", "[ZuluService] provider stopped",
    ]:
        raise RuntimeError(f"Installed mod lifecycle order changed: {started!r}")


def check_version(stage, lines):
    """Compare the installed declaration with both SDK and running Lua states."""
    readme = (stage / "README.md").read_text(encoding="utf-8-sig")
    header = (stage / "include/fdkss/api.h").read_text(encoding="utf-8")
    declared = re.match(r"# FDKss\s+\*\*Experimental release candidate \((\d+\.\d+\.\d+-rc\.[1-9]\d*)\)\.\*\*", readme)
    sdk = re.findall(r'^#define FDKSS_SDK_VERSION "([^"]+)"$', header, re.MULTILINE)
    versions = [line.removeprefix("runtime=") for line in lines if line.startswith("runtime=")]
    if not declared or sdk != [declared[1]] or versions != sdk * 3:
        raise RuntimeError(f"Installed version mismatch: README={declared and declared[1]}, SDK={sdk}, Lua={versions}")


def check_default_examples(stage, host):
    """A failed Lua startup can leave the host running with a successful exit code."""
    with tempfile.TemporaryDirectory(prefix="fdkss-examples-") as scratch:
        mods = Path(scratch) / "Mods"
        shutil.copytree(stage / "bin" / "Mods", mods)
        enabled = {marker.parent.name for marker in mods.glob("*/enabled.txt")}
        commands = """\
exec HelloFDK return "runtime=" .. fdk.version
reload HelloFDK
exec HelloFDK return "runtime=" .. fdk.version
tick 0.25
unload HelloFDK
tick 0.25
exec RuntimeDiagnostics return fdk.decode_json(diagnostics_snapshot()).updates
reload HelloFDK
exec HelloFDK return "runtime=" .. fdk.version
quit
"""
        run = subprocess.run([str(host), "--batch", str(mods)], input=commands, cwd=scratch,
                             capture_output=True, encoding="utf-8", timeout=30)
        if run.returncode:
            raise RuntimeError(f"Installed examples exited {run.returncode}\n{run.stdout}\n{run.stderr}")
        lines = run.stdout.splitlines()
        check_version(stage, lines)
        missing = sorted(name for name in enabled
                         if lines.count(f"[{name}] loaded") != (3 if name == "HelloFDK" else 1))
        stops = [line for line in lines if line in ("[HelloFDK] Goodbye!", "2")]
        if (missing or run.stderr or "stack traceback" in run.stdout or
                stops != ["[HelloFDK] Goodbye!", "[HelloFDK] Goodbye!", "2", "[HelloFDK] Goodbye!"] or
                "[CurrentSceneObserver] CurrentSceneObserver: stored scene fields unavailable" not in lines or
                "[SceneLoadJournal] SceneLoadJournal: scene load observation unavailable on this attachment" not in lines):
            raise RuntimeError(f"Default mod startup or unload failed for {missing!r}\n{run.stdout}\n{run.stderr}")


def check_installed_evidence(stage):
    ledger = stage / "docs" / "parity" / "CAPABILITIES.json"
    operations = json.loads(ledger.read_text(encoding="utf-8"))["operations"]
    for operation in operations:
        for reference in operation["evidence"]:
            target = (ledger.parent / reference.partition("#")[0]).resolve()
            if not target.is_relative_to(stage) or not target.is_file():
                raise ValueError(f"Missing installed evidence for {operation['id']}: {reference}")


def check_panel(stage, host):
    """Use only the disabled example, SDK files and host from this installation."""
    example = stage / "bin/Mods/SceneDisplay"
    if (example / "enabled.txt").exists():
        raise RuntimeError("SceneDisplay should be opt-in")
    for name in ("inspector_panel.lua", "configuration.lua"):
        if (example / "Scripts" / name).read_bytes() != (stage / "include/fdkss" / name).read_bytes():
            raise RuntimeError(f"Stale helper in SceneDisplay: {name}")
    with tempfile.TemporaryDirectory(prefix="fdkss-panel-") as scratch:
        mods = Path(scratch) / "Mods"
        mod = mods / example.name
        shutil.copytree(example, mod)
        (mod / "enabled.txt").touch()
        commands = """\
exec SceneDisplay p=require('inspector_panel'); function read(n) return fdk.decode_json(p._view(('%032x'):format(n))) end
exec SceneDisplay assert(not read(1).panel.available); fdk.scene_identity=function() return {kind='name',value='sample'} end
tick 0.5
exec SceneDisplay v=read(2); assert(v.panel.available and v.panel.status=='sample'); return fdk.encode_json(v)
exec SceneDisplay assert(p._apply(v.ticket,v.instance,v.revision,'show_kind',true)=='applied')
exec SceneDisplay v=read(3); assert(v.panel.status=='name = sample')
exec SceneDisplay config=require('configuration'); save=config.commit; attempts=0
exec SceneDisplay config.commit=function() attempts=attempts+1; error('busy') end
exec SceneDisplay assert(p._apply(v.ticket,v.instance,v.revision,'show_kind',false)=='unconfirmed')
tick 0.5
exec SceneDisplay v=read(4); assert(attempts==1 and v.panel.available and v.panel.status=='name = sample')
exec SceneDisplay config.commit=function(...) attempts=attempts+1; assert(save(...)); error('interrupted after saving') end
exec SceneDisplay assert(p._apply(v.ticket,v.instance,v.revision,'show_kind',false)=='unconfirmed')
exec SceneDisplay load_value=config.read; config.read=function() error('still busy') end
tick 0.5
exec SceneDisplay assert(not read(5).panel.available); config.read=load_value
tick 0.5
exec SceneDisplay assert(attempts==2 and read(6).panel.status=='sample')
reload SceneDisplay
exec SceneDisplay local c=require('configuration'); local x,r=c.read('show_kind'); assert(x==false and r==2)
unload SceneDisplay
quit
"""
        run = subprocess.run([str(host), "--batch", str(mods)], input=commands, cwd=scratch,
                             encoding="utf-8", capture_output=True, timeout=30)
        if run.returncode:
            raise RuntimeError(f"SceneDisplay host failed\n{run.stdout}\n{run.stderr}")
        snapshot, = [line for line in run.stdout.splitlines() if line.startswith("{")]
        check = """\
import sys
from pathlib import Path
tools = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(tools))
import inspector_panel
import inspector_slots
import inspect_exported_actor_slot
for reader in (inspector_slots, inspect_exported_actor_slot):
    if Path(reader.__file__).resolve() != tools / (reader.__name__ + '.py'):
        raise RuntimeError('Slot reader imported from outside the installation')
if Path(inspector_panel.__file__).resolve() != tools / 'inspector_panel.py':
    raise RuntimeError('Panel imported from outside the installation')
view = inspector_panel.parse_view(sys.stdin.read(), 'SceneDisplay', '2'.zfill(32))
if not view.available or view.status != 'sample' or view.controls[0].id != 'show_kind':
    raise RuntimeError('Wrong installed panel view')
"""
        subprocess.run([sys.executable, "-I", "-B", "-c", check, str(stage / "tools")],
                       input=snapshot, cwd=scratch, encoding="utf-8", check=True, timeout=15)
    help_text = subprocess.run([sys.executable, "-B", str(stage / "tools/inspector.py"), "--help"],
                               cwd=stage, check=True, timeout=15, capture_output=True).stdout
    if b"--slots" not in help_text or b"--record" not in help_text:
        raise RuntimeError("Missing saved slot selector")


def check_settings_capacity(stage, host):
    """Run the installed Lua helper through a complete directory, reload and restart."""
    with tempfile.TemporaryDirectory(prefix="fdkss-settings-") as scratch:
        mods = Path(scratch) / "Mods"
        mod = mods / "Settings"
        scripts = mod / "Scripts"
        scripts.mkdir(parents=True)
        (mod / "enabled.txt").touch()
        shutil.copyfile(stage / "include/fdkss/configuration.lua", scripts / "configuration.lua")
        (scripts / "main.lua").write_text("settings = require('configuration')\n", encoding="utf-8")
        data = mod / "Data"
        data.mkdir()
        # Hidden names do not appear in the Lua listing but still consume capacity.
        for n in range(4093):
            (data / f".other-{n}").touch()
        interrupted = data / ".pending-older"
        interrupted.mkdir()
        (interrupted / "contents").write_bytes(b"incomplete")

        def session(commands):
            subprocess.run([str(host), "--batch", str(mods)], input=commands, cwd=scratch,
                           encoding="utf-8", check=True, timeout=30)

        session("""\
exec Settings assert(settings.commit('display', 0, 'first') == 1)
exec Settings assert(settings.commit('display', 1, 'second') == 2)
exec Settings local ok, err = pcall(settings.commit, 'display', 2, 'overflow'); assert(not ok and err:find('4096', 1, true))
exec Settings local s = settings.for_save('sky1', 'save-a'); local ok, err = pcall(s.commit, 'display', 0, 'full'); assert(not ok and err:find('4096', 1, true))
exec Settings assert(not fdk.save_new_data('fdk-config-display.00000002.cfg', 'replace'))
reload Settings
exec Settings local value, rev = settings.read('display'); assert(value == 'second' and rev == 2 and #fdk.list_data() == 2)
quit
""")
        if len(list(data.iterdir())) != 4096:
            raise RuntimeError("Full settings directory changed size")
        (data / ".other-0").unlink()
        session("""\
exec Settings local value, rev = settings.read('display'); assert(value == 'second' and rev == 2)
exec Settings local rev, reason = settings.commit('display', 1, 'stale'); assert(not rev and reason == 'revision conflict')
exec Settings assert(settings.commit('display', 2, 'recovered') == 3)
exec Settings local value, rev = settings.read('display'); assert(value == 'recovered' and rev == 3)
quit
""")
        (data / ".other-1").unlink()
        session("""\
exec Settings local s = settings.for_save('sky1', 'save-a'); assert(s.commit('display', 0, 'private') == 1)
reload Settings
exec Settings local s = settings.for_save('sky1', 'save-a'); assert(s.read('display') == 'private')
exec Settings local ok, err = pcall(settings.commit, 'display', 3, 'full'); assert(not ok and err:find('4096', 1, true))
exec Settings assert(settings.read('display') == 'recovered')
quit
""")
        if (data / "fdk-sv1.sky1.save-a.display.00000001.cfg").read_bytes() != b'"private"':
            raise RuntimeError("Save journal did not recover with one free slot")
        for index, value in enumerate(("first", "second", "recovered"), 1):
            if json.loads((data / f"fdk-config-display.{index:08d}.cfg").read_bytes()) != value:
                raise RuntimeError("An existing revision changed during recovery")
        if len(list(data.iterdir())) != 4096 or (interrupted / "contents").read_bytes() != b"incomplete":
            raise RuntimeError("Settings storage or an unrelated staging directory changed")


def check_save_journals(stage, host):
    """Use the installed module and profiles with two synthetic save labels per game."""
    profiles = json.loads((stage / "tools/game_test_profiles.json").read_bytes())["profiles"]
    ids = [row["id"] for row in profiles]
    if len(ids) != 8 or len(set(ids)) != 8 or any(not re.fullmatch("[a-z0-9]+", i) for i in ids):
        raise ValueError("Unexpected installed profile set")
    with tempfile.TemporaryDirectory(prefix="fdkss-journals-") as scratch:
        mods = Path(scratch) / "Mods"
        mod = mods / "Journal"
        scripts = mod / "Scripts"
        scripts.mkdir(parents=True)
        (mod / "enabled.txt").touch()
        shutil.copyfile(stage / "include/fdkss/configuration.lua", scripts / "configuration.lua")
        (scripts / "main.lua").write_text("""\
local config = require('configuration')
function write_pair(profile)
    local a = config.for_save(profile, 'save-a')
    local b = config.for_save(profile, 'save-b')
    assert(a.commit('receipt', 0, profile) == 1)
    assert(select(2, b.read('receipt')) == 0)
    assert(b.commit('receipt', 0, false) == 1)
    assert(a.commit('receipt', 1, profile .. '-updated') == 2)
    return 'wrote ' .. profile
end
function verify_pair(profile)
    local a = config.for_save(profile, 'save-a')
    local b = config.for_save(profile, 'save-b')
    local value, revision = a.read('receipt')
    assert(value == profile .. '-updated' and revision == 2)
    local stale, why = a.commit('receipt', 1, 'stale')
    assert(stale == nil and why == 'revision conflict')
    value, revision = b.read('receipt')
    assert(value == false and revision == 1)
    assert(config.read('receipt') == 'shared')
    return 'verified ' .. profile
end
""", encoding="ascii")
        data = mod / "Data"
        data.mkdir()
        # Simulate a setting from an earlier version and an incomplete publication.
        expected = {"fdk-config-receipt.00000001.cfg": b'"shared"', ".pending-older": b'{"incomplete"'}
        for name, content in expected.items():
            (data / name).write_bytes(content)
        for profile in ids:
            prefix = f"fdk-sv1.{profile}."
            expected[prefix + "save-a.receipt.00000001.cfg"] = json.dumps(profile).encode()
            expected[prefix + "save-a.receipt.00000002.cfg"] = json.dumps(profile + "-updated").encode()
            expected[prefix + "save-b.receipt.00000001.cfg"] = b"false"
        write = [f"exec Journal return write_pair('{p}')" for p in ids]
        verify = [f"exec Journal return verify_pair('{p}')" for p in ids]
        wrote = ["[Journal] loaded"] + [f"wrote {p}" for p in ids]
        checked = ["[Journal] loaded"] + [f"verified {p}" for p in ids]
        for commands, lines in ((write + ["reload Journal"] + verify, wrote + checked), (verify, checked)):
            run = subprocess.run([str(host), "--batch", str(mods)], input="\n".join(commands + ["quit", ""]),
                                 cwd=scratch, capture_output=True, encoding="utf-8", timeout=30, check=True)
            if run.stderr or run.stdout.splitlines() != lines:
                raise RuntimeError(f"Unexpected journal session output: {run.stdout!r} {run.stderr!r}")
            if {p.name: p.read_bytes() for p in data.iterdir()} != expected:
                raise RuntimeError("Save journals, prior settings or pending bytes changed")


def check_authoring(stage, output, cmake):
    if output.is_relative_to(stage):
        raise ValueError("Smoke output must be outside the installed package")
    check_installed_evidence(stage)
    output.mkdir(parents=True)
    example = output / "NativeClock"
    build = output / "native-build"
    shutil.copytree(stage / "examples" / "NativeClock", example)
    subprocess.run(
        [cmake, "-S", str(example), "-B", str(build), "-G", "Visual Studio 17 2022",
         "-A", "x64", f"-DFDKSS_INCLUDE_DIR={stage / 'include'}"],
        check=True, timeout=180,
    )
    subprocess.run(
        [cmake, "--build", str(build), "--config", "Release"],
        check=True, timeout=180,
    )

    mods = output / "Mods"
    for name in ("ClockSettings", "NativeClock", "RuntimeDiagnostics"):
        mod = mods / name
        shutil.copytree(stage / "bin" / "Mods" / name / "Scripts", mod / "Scripts")
        (mod / "enabled.txt").touch()
    native = mods / "NativeClock" / "Native"
    native.mkdir()
    shutil.copyfile(build / "Release" / "main.dll", native / "main.dll")

    probe = mods / "AuthorProbe"
    (probe / "Scripts").mkdir(parents=True)
    (probe / "Scripts" / "main.lua").write_text(PROBE, encoding="utf-8")
    (probe / "enabled.txt").touch()
    commands = output / "commands.txt"
    commands.write_text(COMMANDS, encoding="utf-8")
    scenario = output / "scenario"
    host = stage / "bin" / "fdkss_host.exe"
    subprocess.run(
        [sys.executable, "-B", str(stage / "tools" / "run_lua_scenario.py"), "run",
         "--host", str(host), "--mods", str(mods),
         "--commands", str(commands), "--output", str(scenario)],
        cwd=output, check=True, timeout=60,
    )
    log = (scenario / "stdout.log").read_text(encoding="utf-8").splitlines()
    for line, expected in (
        ("[NativeClock] NativeClock started", 3),
        ("[NativeClock] NativeClock stopped", 3),
        ("[RuntimeDiagnostics] RuntimeDiagnostics start standalone", 1),
        ("[RuntimeDiagnostics] RuntimeDiagnostics stop standalone", 1),
    ):
        if log.count(line) != expected:
            raise RuntimeError(f"Expected {expected} occurrences of {line!r} in the host log")
    check_failed_reload(host, mods, output)
    check_requirements(host, mods, output)
    check_default_examples(stage, host)
    check_panel(stage, host)
    check_settings_capacity(stage, host)
    check_save_journals(stage, host)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cmake", default="cmake")
    args = parser.parse_args()
    try:
        check_authoring(args.stage.resolve(strict=True), args.output.resolve(), args.cmake)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
