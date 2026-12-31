# Installation and supported builds

## Windows x64 candidate package

Download the Windows x64 ZIP and `package.json` from the same
[release](https://github.com/rebelshadowrm/FDKss/releases).
In PowerShell, run `Get-FileHash -Algorithm SHA256 .\package.json`
and repeat with the ZIP path. Compare both digests with the
[release record](https://github.com/rebelshadowrm/FDKss/blob/main/docs/parity/RELEASES.md)
for that tag.

Extract the ZIP to a new writable directory outside all game
installations. Keep its `bin`, SDK headers, examples and tools together.
The package contains the standalone host and NativeClock example
for exercising the mod APIs. Attaching to a game requires an exact supported
build, as listed below.

## Build from source

Use Windows x64, Visual Studio 2022 Build Tools with C++ support, and CMake 3.24
or newer. CMake downloads hash-pinned Lua, MinHook, Dear ImGui and yyjson sources.

```powershell
python -m pip install -r tools/test-requirements.txt
cmake -S . -B build -G "Visual Studio 17 2022" -A x64
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
cmake --install build --config Release --prefix dist
```

CMake must select the Python interpreter containing the pinned dependencies.
The public suite
explicitly skips local original-byte research checks; see the
[fixture policy](../../tests/fixtures/README.md) and [contribution guide](../../CONTRIBUTING.md).
Public tests do not provide fresh live game acceptance.

The install includes binaries and examples in `dist/bin`, native headers, tools,
the README and these public reference guides.

## Run the standalone host

From the extracted package directory, start the host without a game.

```powershell
.\bin\fdkss_host.exe .\bin\Mods
```

From a source build, use `.\build\Release\fdkss_host.exe .\examples\Mods`.
With the supplied HelloFDK and RuntimeDiagnostics examples enabled,
enter these commands in a fresh host.

```text
tick 0.25
unload HelloFDK
tick 0.25
exec RuntimeDiagnostics return fdk.decode_json(diagnostics_snapshot()).updates
reload HelloFDK
quit
```

HelloFDK prints `Goodbye!` when it stops. RuntimeDiagnostics reports `2`
updates because it kept running. The `unload` command leaves `enabled.txt`
in place, so `reload` can start a fresh instance. The final `quit` stops
all remaining mods. These commands also work in batch mode.

Use the exact mod folder name, including case. Unload clients before
their required providers. A refused unload leaves the running mods
intact. Interactive mode accepts another command after a refusal.
A running mod can also [request its own reload](lua-api.md#reload-one-running-mod).
If a mod needs another mod at startup, list that provider in
[`fdkss.requires`](lua-api.md#require-another-mod) and enable both folders.
Check the host log for missing or cyclic requirements.
Engine APIs are unavailable in this host. The command `emit map.loaded Rolent`
simulates a map event.

For an offline scenario, send commands on stdin. Each `tick` takes a
finite number of seconds from 0 through 60. Split longer intervals
across several ticks. Each tick dispatches its own update. Run this
example from the extracted package directory.

```powershell
@'
tick 0.016
exec HelloFDK assert(fdk.call('host.echo', 'ready') == 'ready')
'@ | .\bin\fdkss_host.exe --batch .\bin\Mods
```

Commands containing a NUL byte are rejected in both modes.
Batch mode stops at the first invalid command or failed runtime operation.
It reports the line number, runs the runtime's stop handlers and returns
a failing process exit code. Use `exec` with Lua assertions to verify mod
state after a tick, simulated event or reload.

Use the scenario runner to preserve the command stream, original mod
fixtures, logs and exit status in one output directory. It runs the host in
a separate working copy and stops the owned host on timeout. Save the two
commands from the batch example above in `commands.txt`, one per line.
Run the following commands from the package directory. Choose a new
output directory for each run.

```powershell
python .\tools\run_lua_scenario.py run --host .\bin\fdkss_host.exe --mods .\bin\Mods --commands .\commands.txt --output .\captures\lua-scenario
python .\tools\run_lua_scenario.py report .\captures\lua-scenario\result.json
```

Save the command file as UTF-8. The runner accepts a UTF-8 byte order mark and
normalizes Windows line endings. Saved report replay verifies the archived
inputs and logs without opening the host or the source mod directory.

## Pinned game builds

| Game | Executable | SHA-256 |
| --- | --- | --- |
| Trails in the Sky 1st Chapter | `sora_1st.exe` | `4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf` |
| Trails in the Sky 2nd Chapter | `sora_2nd.exe` | `d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf` |
| Ys X: Nordics | `ysx.exe` | `224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246` |
| Ys X: Proud Nordics | `ysx_pn.exe` | `34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e` |
| Trails through Daybreak | `kuro.exe` | `089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a` |
| Trails through Daybreak II | `kuro2.exe` | `2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27` |
| Kyoto Xanadu | `kyoto_xanadu.exe` | `3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610` |
| Trails beyond the Horizon | `kai.exe` | `d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b` |

FDKss checks the executable hash before loading the DLL and again during
attachment. Other hashes are refused.

All eight builds support Lua and native mod lifecycle, frame updates, reload
and the external console. For an Actor's position and rotation, start with
[a direct Scene slot](scene-actor-spatial.md#copy-a-scene-slot-pose-across-games).
Each read returns a copy. To stop at the first failed check across updates,
[bind a slot pose](scene-actor-spatial.md#bind-a-slot-pose-for-later-reads).

Both Sky builds also expose guarded Actor references. The two Nordics builds,
both Daybreak games, Kyoto and Horizon use copied Scene data. Check the
[per-game support matrix](supports.md) for available properties, edits
and hooks. A matching slot alone cannot establish Actor lifetime.

## Attach and control

Start a supported game normally. Keep the installed DLL, injector and Mods in a
writable location outside the game folder. Use a fresh PID and absolute DLL path:

```powershell
Get-Process sora_1st,sora_2nd,ysx_pn,ysx -ErrorAction SilentlyContinue | Select-Object Id,StartTime,Path
.\dist\bin\fdkss_inject.exe <pid> "C:\FDKss\dist\bin\fdkss.dll"
```

Replace the PID placeholder and example path. Inspect `FDKss.log` beside the DLL.
Injection success alone does not prove Lua readiness: the game update thread must
advance before initialization and queued commands execute. Title/loading states
may have no player or scene.

In Sky, with game focus, F9 opens the console, F10 reloads enabled mods and F11 stops Lua.
Escape closes the console. Reload/stop/detach can also be requested through the
injector using the same PID/path and `--reload`, `--stop` or `--detach`.
Check completion in the log; a queued request is not a completed operation.
Both Ys builds use the external console and injector commands; their render and
in-game console are unavailable. Frame callbacks can continue while gameplay is
paused, so advancing mod counts do not prove background world simulation.

Stop and detach do not provide a public runtime restart. The same DLL remains
pinned and inactive; restart the game before reattaching that module. Do not
replace a loaded DLL file. Cleanup callbacks are not guaranteed on process
termination. A console timeout does not cancel a queued mutation. Background
pause can prevent requests from executing even without system overload.
