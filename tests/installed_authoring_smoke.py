"""Exercise the Windows Lua and native authoring workflow from an install."""

import argparse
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


def check_authoring(stage, output, cmake):
    if output.is_relative_to(stage):
        raise ValueError("Smoke output must be outside the installed package")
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
    subprocess.run(
        [sys.executable, "-B", str(stage / "tools" / "run_lua_scenario.py"), "run",
         "--host", str(stage / "bin" / "fdkss_host.exe"), "--mods", str(mods),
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
