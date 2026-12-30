"""Exercise the Windows Lua and native authoring workflow from an install."""

import argparse
import json
from pathlib import Path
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


def check_installed_evidence(stage):
    ledger = stage / "docs" / "parity" / "CAPABILITIES.json"
    operations = json.loads(ledger.read_text(encoding="utf-8"))["operations"]
    for operation in operations:
        for reference in operation["evidence"]:
            target = (ledger.parent / reference.partition("#")[0]).resolve()
            if not target.is_relative_to(stage) or not target.is_file():
                raise ValueError(f"Missing installed evidence for {operation['id']}: {reference}")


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
        for index, value in enumerate(("first", "second", "recovered"), 1):
            if json.loads((data / f"fdk-config-display.{index:08d}.cfg").read_bytes()) != value:
                raise RuntimeError("An existing revision changed during recovery")
        if len(list(data.iterdir())) != 4096 or (interrupted / "contents").read_bytes() != b"incomplete":
            raise RuntimeError("Settings storage or an unrelated staging directory changed")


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
    check_settings_capacity(stage, host)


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
