"""Exercise the Windows Lua and native authoring workflow from an install."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys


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
    assert(verify_clock(1) ~= initial_instance)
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
reload AuthorProbe
exec AuthorProbe assert(fdk.read_data("author-probe.txt") == "owned"); assert(not fdk.save_new_data("author-probe.txt", "overwrite"))
"""


FAILED_RELOAD_COMMANDS = """\
exec ClockSettings assert(set_clock_sample_frames(1))
tick 0.25
exec AuthorProbe saved_instance = verify_clock(1)
exec NativeClock assert(fdk.save_new_data("reject-reload.txt", "yes"))
reload NativeClock
tick 0.25
exec AuthorProbe assert(verify_clock(2) == saved_instance); return "working NativeClock instance retained"
exec RuntimeDiagnostics local row = fdk.decode_json(diagnostics_snapshot()); assert(row.updates == 2 and row.samples == 2); return "other mod still ticking"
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
    diagnostic = any(line.startswith("[NativeClock] ") and line.endswith("controlled installed reload failure")
                     for line in lines)
    if (len(errors) != 1 or "previous mod retained" not in errors[0] or not diagnostic or
            "working NativeClock instance retained" not in lines or "other mod still ticking" not in lines or
            lines.count("[NativeClock] NativeClock started") != 2 or
            lines.count("[NativeClock] NativeClock stopped") != 2):
        raise RuntimeError(f"Failed replacement did not preserve both installed mods: {run.stderr.strip()}")


def check_installed_evidence(stage):
    ledger = stage / "docs" / "parity" / "CAPABILITIES.json"
    operations = json.loads(ledger.read_text(encoding="utf-8"))["operations"]
    for operation in operations:
        for reference in operation["evidence"]:
            target = (ledger.parent / reference.partition("#")[0]).resolve()
            if not target.is_relative_to(stage) or not target.is_file():
                raise ValueError(f"Missing installed evidence for {operation['id']}: {reference}")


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
        ("[NativeClock] NativeClock started", 2),
        ("[NativeClock] NativeClock stopped", 2),
        ("[RuntimeDiagnostics] RuntimeDiagnostics start standalone", 1),
        ("[RuntimeDiagnostics] RuntimeDiagnostics stop standalone", 1),
    ):
        if log.count(line) != expected:
            raise RuntimeError(f"Expected {expected} occurrences of {line!r} in the host log")
    check_failed_reload(host, mods, output)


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
