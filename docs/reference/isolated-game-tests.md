# Game tests on a separate Windows desktop

`run_isolated_game_test.py` launches one supported game on a new Windows desktop
in the current session. The launcher never activates that desktop and sends no
keyboard or mouse input. It records the input desktop, the current foreground
window's PID, and the test-owned window throughout the run. The game still
creates a real Win32 window and uses the Windows graphics stack. A separate
login session, graphics-free operation and GPU completion remain unverified.
[Windows desktop behavior](https://learn.microsoft.com/windows/win32/winstation/desktops)

The pinned Sky 1st and 2nd Chapter builds each have a supported field fixture. The test
uses the existing single-slot field contract and the built-in resume argument.
It checks map, player position and empty battle roster around a bounded
Framework clock, CPU/memory and Present-counter observation. Choose an
unminimized window or a minimized window on the same separate desktop.
The minimized condition must settle before the observation starts. If the two
primary clock samples show the same cursor, one short series checks for movement
between closer samples. This handles rotations of Sky1's two-entry clock ring.
The isolated test uses an ordinary windowed preset on the copied configuration.
The game directory comes from the running user's Windows Saved Games known
folder. The test protects originals by rename, uses a private copy for the
whole run, and checks original save and configuration hashes after exit.

Both Sky games require a JSON object for `Graphics`. Sky 1 uses the
current primary display name in its windowed copy. Sky 2
keeps a working configured device. If Windows can no longer read the
mode for a saved display name after renumbering, the runner reads the
current primary mode and substitutes its device name in the copy only.
The stored Sky 2 display ID is preserved. A failed primary mode check
stops preparation before save isolation or launch.

Both pinned Nordics builds have independent Adamas observations. They use
`-latest`, the copied save inventory, and independent reads of
`scene/mp_s0001.json` and application state 4. The runner also protects the
game's separate LocalAppData preferences and uses a quiet windowed copy.
Select `--game ysx` or `--game ysxpn` with that game's private fixture and
field contract, plus `--read-only-station --audio-probe $audioProbe`. The
original Nordics copy also disables co-op. The default window condition is
unminimized on the unswitched desktop. The minimized trials reached Adamas
and verified cleanup, with both counters flat during the observation.
The pinned `WM_SIZE` response clears a Framework frame gate on minimization.
Replay of the original entry code reached the early return when its other
gate conditions agreed. This accounts for the observed stall in that
condition. [Win32 size notifications](https://learn.microsoft.com/windows/win32/winmsg/wm-size)
The optional native stage checks a combined Actor details copy; see
[the native test](#verify-a-candidate-native-build).

The pinned Daybreak II build also supports an external observation at
Montmart Bistro. Its `-latest` fixture contains `save000` and `sdmem000`.
The checks bracket the stored scene name `c0000` and application state 4.
Use `run --game daybreak2` with its field contract, `--read-only-station`
and `--audio-probe $audioProbe`. The default unminimized trial advanced the
Framework clock and CPU-side Present returns. The minimized trial reached
the same field and advanced the Framework clock, with a flat Present
counter. Both restored the original saved data and YAML preferences.
The unminimized fixture also supports a native exact-class copy after the
independent Actor inventory reaches the recorded loaded-field count.

The disposable Daybreak I/II YAML also sets the environmental audio channel
(`Audio.env_volume`) to zero. The startup audio check still measures the
process's actual output before accepting the field.

Horizon uses the same protected external workflow for the copied VAR-halla
Sector fixture. Its `save000` and `sdmem000` pair resumes to stored scene
name `d6010` and application state 4. Select `--game horizon` with
`--read-only-station` and the audio probe. The unminimized trial advanced
the Framework clock and Present counter. The minimized trial advanced the
Framework clock with a flat Present counter. Both restored the save and
preference directories and sampled the existing Windows audio mute.

Daybreak I resumes its own Montmart Bistro fixture with `--game daybreak1`
and the same station and audio options. If the original YAML is absent, the
runner creates the quiet settings in the protected copy. The test reads the
loaded preset values from the pinned game and verifies the original file's
absence after restoration. The unminimized trial advanced both counters.
The minimized trial advanced the Framework clock with a flat Present
counter.

```powershell
python tools/run_isolated_game_test.py plan --game sky2 --window-state minimized
python tools/run_isolated_game_test.py run --game sky2 --window-state minimized `
  --executable $gameExe --fixture $copiedSave --field-contract $fieldContract `
  --output captures/sky2-isolated-run
python tools/run_isolated_game_test.py report captures/sky2-isolated-run/result.json
```

## Verify Kyoto at the title

The pinned Kyoto build has a protected core lifecycle route from the title.
It launches on the same private Windows desktop with an unminimized window
and a read-only station handle. The runner copies the entire Kyoto profile,
including `savedata` and `state.json`, and starts with no resume flag or menu
input. Independent reads match the stored title scene `scene/e9999.json` and
an advancing title controller in phase 3 or 4.

Use a source checkout for the shared lifecycle tools and a complete Windows
install for the runtime, injector, and NativeClock example. Supply the DLL
hash from the candidate under test.

```powershell
python tools/run_isolated_game_test.py plan-core --game kyoto
python tools/run_isolated_game_test.py run-core --game kyoto `
  --executable $gameExe --native-bin $candidateBin --native-sha256 $candidateDllSha `
  --output captures/kyoto-isolated-core
python tools/run_isolated_game_test.py report-core captures/kyoto-isolated-core/result.json
```

The core receipt checks both NativeClock generations against the independent
Framework owner and records advancing state before and after reload. A pass
requires the exact original Framework frame and scene-loader bodies after
detach, normal process exit with an empty job, and matching original profile
data. Use `recover --game kyoto` with the same private output if a controller
exits before save restoration.

### Verify Kyoto in the copied-save field

Run `run-core` from the complete Windows install with
`--kyoto-copied-route $copiedSave $calibration`. The copied directory must
contain the pinned `save179` and `sdmem000` data from the
[version 5 Kyoto calibration](game-tests.md). The install includes the
route driver. It sends the three gated menu selections to the owned game
window's Framework thread. The test runs on the private desktop and
checks `scene/d0052.json`, the scene-loader journal, and the application
state through reload and restoration.

Add `--core-actor-query metadata $queryFile` or
`--core-actor-query spatial $queryFile` to compare an
[Actor projection](live-actor-query.md) in both generations. The query
receipt records two advancing independent comparisons per generation.
Keep the copied fixture and all run receipts private.

```powershell
python tools/run_isolated_game_test.py run-core --game kyoto `
  --executable $gameExe --native-bin $candidateBin --native-sha256 $candidateDllSha `
  --kyoto-copied-route $copiedSave $calibration --core-actor-query spatial $queryFile `
  --output captures/kyoto-isolated-field
python tools/run_isolated_game_test.py report-core captures/kyoto-isolated-field/result.json
```

## Verify NativeClock in a protected field

Add `--core-lifecycle-repo` to an unminimized copied-save trial to run
NativeClock on the already verified field process. Supply the source checkout,
the complete Windows install's `bin` directory, and the expected runtime DLL
hash. The install supplies the NativeClock DLL. Use the read-only station and
the audio probe required by the protected field profile.

```powershell
python tools/run_isolated_game_test.py run --game horizon --window-state unminimized `
  --executable $gameExe --fixture $copiedSave --field-contract $fieldContract `
  --read-only-station --audio-probe $audioProbe --native-bin $candidateBin `
  --native-sha256 $candidateDllSha --core-lifecycle-repo $sourceCheckout `
  --output captures/horizon-isolated-core
python tools/run_isolated_game_test.py report captures/horizon-isolated-core/result.json
```

The field must match before attachment, after initial startup, after reload,
and after detach. The nested receipt checks both NativeClock generations
against independently sampled Framework state. The outer receipt verifies
detachment, an empty job, and restoration of the protected saves and
preferences. It records autosaves and other changes in the disposable copy
alongside the unchanged original inventory.

Add `--core-actor-query spatial $queryFile` to the `run` command to compare
an [Actor projection](live-actor-query.md) before and after NativeClock
reload. `$queryFile` uses the same format as `live_actor_query.py`.
The runner accepts `spatial` and `metadata` on the protected field profiles
for both Nordics builds, both Daybreak builds, and Horizon. The Nordics
profiles also accept `records`. Each phase requires two advancing comparisons
and can return up to two selected rows. The runner checks the field on both
sides of each query and links the saved results to the owned lifecycle and
cleanup. A native refusal or unstable projection fails the trial. Use the
installed runner to exercise the installed query client. Each query command
adds up to seven seconds to the trial budget.

For a prepared field fixture with a known complete Actor reference count, add
`--core-query-ready-count COUNT`. Before each query phase, the runner waits up
to ten seconds for three identical independent Scene inventory copies over at
least 400 milliseconds while the owner thread advances. The count describes
the full inventory. A query filter may match fewer references. The receipt
treats a missing inventory as unavailable and accepts an empty inventory when
the caller supplies zero and the other readiness checks pass.

Keep the output directory private. It contains copied fixture bytes,
configuration, generated saves, process and window identities, and the
restoration journal. Keep the complete directory to replay the report.
Run the test unelevated and close unrelated FDK game sessions beforehand.
The launcher refuses when it finds a pinned game already running.

Windows places the launched game in a single-process, kill-on-close job at
creation. The game runs below normal CPU priority with an 8 GiB process commit
limit and a 30-second observation deadline. The normal teardown sends one
close message to the identified game window on its own desktop. The job
provides a bounded fallback if the window cannot be identified or closed.
The runner waits on the owned process handle after closing the job. A forced exit keeps
the trial failed and still permits protected file restoration after exit is
verified. Job limits and the test preset reduce contention. The standard
resource receipt measures CPU and memory.
[Windows job objects](https://learn.microsoft.com/windows/win32/procthread/job-objects)

The job also denies the documented Win32 display-settings and desktop
creation or switching calls. The runner checks the limits before launch and
again with owned process membership after launch. Version two and later
receipts require both observations.

Version-three game receipts also include the primary display identity and
configured mode immediately before launch, approximately every 200 ms
during ownership, and after the owned process exits. The audit checks
width, height, color depth, flags and refresh rate. A change stops the
owned trial and preserves the observed sample. The check reads the
primary display and can detect sampled changes. Other displays, changes
between samples and GPU presentation require separate evidence.

Select `--with-gpu-observation` to sample the owned game's Windows GPU
Engine Running Time counters during field observation. Five bounded samples
retain only instances for the pinned process. The audit compares raw values
over adjacent samples with the same engine identity. It reports advancing
counters, matched counters with no increase, or unavailable attribution.
The CPU-side Present count and the configured display mode remain independent
measurements. GPU scheduler activity alone cannot establish visible scanout.
In the protected Horizon field, the unminimized trial advanced CPU Present
and the GPU 3D and copy counters. The minimized trial advanced the Framework
clock and the copy counter while CPU Present stayed flat.
[Windows GPU accounting](https://devblogs.microsoft.com/directx/gpus-in-the-task-manager/) ·
[Win32 raw counter arrays](https://learn.microsoft.com/windows/win32/api/pdh/nf-pdh-pdhgetrawcounterarrayw)
[Windows job UI limits](https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-jobobject_basic_ui_restrictions)

Add `--read-only-station` to the direct or Release acceptance run to inherit a
WinSta0 handle without its write-attributes right. The runner names the private
desktop without a station qualifier, verifies the inherited handle and job
membership before resuming the child, and records the granted access. The
write-attributes right is required to confine or release the shared cursor.
The option is process-local and leaves the host station permissions intact.
[Window station inheritance](https://learn.microsoft.com/windows/win32/winstation/process-connection-to-a-window-station) · [Cursor access](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-clipcursor)

To abort, create an empty `ABORT` file inside the new output directory, or
interrupt the runner and let it finish cleanup. A failed result includes any
recorded cleanup error and exits with code 1.

Replay a failed result with the same `report` command. Its cleanup audit
checks the saved owned process exit and empty job separately from the
completed original save and preference journals. The process status is
`not_started` when the receipt records no launch attempt. Missing or
contradictory evidence remains `unverified`. A verified cleanup leaves the
trial result failed, including when it required owned job termination.

If the runner itself was forcibly terminated, retain the entire output
directory. Run the recovery command against that directory before another
isolated trial. The supported journal records filesystem directory identities
before either rename. Recovery verifies the recorded controller and selected
game have exited, matches the original directory and its file hashes, then
restores original data and archives any owned copies. The saved recovery
receipt is `storage/save-recovery.json`. The session permits one isolated
trial or recovery at a time.

```powershell
python tools/run_isolated_game_test.py recover --game sky2 --output captures/sky2-isolated-run
python tools/run_isolated_game_test.py report-recovery captures/sky2-isolated-run/storage/save-recovery.json
```

The file-only recovery report checks the recorded controller, game pin and
each completed save or preference journal. It preserves a paired recovery's
per-directory outcomes. New receipts link the controller and completed
journals by hash. Replay also accepts earlier receipts and reports which
links were recorded.

For older journals without directory identity and controller evidence, keep
the named paths and verify the originals and process exit before manual recovery.

## Build and accept one candidate

`run_isolated_acceptance.py` uses the configured FDKss build directory's CMake
and CTest. It builds Release with up to four parallel jobs and runs the public
suite. Use `--with-private-evidence` to run the opt-in originals suite as well.
The command without a game selection completes after offline verification.

```powershell
python tools/run_isolated_acceptance.py --build build --output captures/offline-check
python tools/run_isolated_acceptance.py --build build --output captures/sky2-candidate `
  --game sky2 --executable $gameExe --fixture $copiedSave --field-contract $fieldContract `
  --with-native-actor-methods --with-audio-sessions --with-authored-script
python tools/run_isolated_acceptance.py --report captures/sky2-candidate/acceptance.json
```

Use `--external-only` to run the protected observation after building,
testing and staging Release. In that mode the owned game runs without an
FDKss attachment. Daybreak I and Horizon use this mode by default and require
the read-only station and audio options. Select `--with-native-class-observer`
or `--with-native-scene-history` to run the corresponding staged check in
an unminimized window. The receipt identifies whether the staged DLL was
exercised in the live step.

Add `--clock-only` in either runner for a test that only requires game-clock
movement. The test still records and verifies the Present series and allows
its count to stay flat. The receipts and coverage matrix mark this selection.
The default test requires both clock and Present progress.

The live command checks the complete selection, exact game executable and
copied fixture before building. It stages the build into the new output
directory and verifies the installed DLL and injector hashes before the protected
trial. The audio option also verifies the installed observation helper against
the compiled binary and links its archived copy. The default window condition
is minimized. The offline phases must pass
before staging and launch. The command records each phase, log hash, candidate
and linked game receipt in `acceptance.json`. For live abort or recovery, use
the `live` subdirectory as the isolated runner's output directory.
Saved replay checks phase order, logs, the installed binary hashes and the
linked game receipt without opening the recorded source, build or process.
Retain the complete output directory. A stopped run remains incomplete.

## Verify a candidate native build

Add `--native-bin <candidate bin directory> --native-sha256 <candidate DLL hash>`
to the same `run` command. The runner stages the pinned DLL and injector in
its output directory and starts one probe mod after the external observation.
The probe waits for advancing owner updates and compares the
[Lua copied Actor search](engine-api.md#current-roots-and-scene-actors)
with independent counts from the known field. It verifies original hook slots,
function bodies and imports after detach and before owned process exit.
The foreground observer covers the native phase as well.
For Sky, the restoration tool applies the parsed x64 pointer relocations
directly to the hash-verified original image copy. The complete relocated
image matched the prior implementation on both pinned builds. The protected
preflight still checks the original slots, bodies and imports within its
existing deadline.
On a supported combined Actor details profile, `--with-native-class-observer`
also checks stable present and empty class callbacks, callback-copy ownership,
and cancellation while owner updates continue.
When the staged name-count binding is available, the Proud Nordics fixture
also checks the `mp_s0001` Terrain name and an absent control. The Daybreak II
and Horizon fixtures check `FieldTerrain`, the different-case `fieldTerrain` and the
empty stored string in slot 2. Independent Actor reads bracket the counts.

The protected Daybreak I, Daybreak II and Horizon field profiles wait for
their own recorded inventory size and Terrain count before attachment. They
check the combined records by class and stored name against separate memory
reads. Daybreak I and Horizon preserve both matching `FieldTerrain` rows.
Earlier Daybreak II class-only receipts remain auditable.

With a pinned Nordics, Proud Nordics, Daybreak I, Daybreak II or Horizon
fixture, select `--with-native-scene-history` as the sole native probe.
Use an unminimized window, the read-only station and audio evidence.
The probe attaches early and waits for a successful completion at the
exact fixture path. The stored name can appear before the loader returns.
The wait lasts at most ten seconds within the existing trial budget.

The receipt links the candidate module used during clock, Present and
audio sampling. Independent reads bracket the history query. They check
the Adamas path on Nordics, `c0000` on Daybreak and `d6010` on Horizon.
For those stored names, the loader must still report the full path
(`scene/c0000.json` or `scene/d6010.json`). The audit verifies that the
Lua subscriber delivered each retained completion once, that cancellation
stopped delivery and that both original hook bodies were restored before
the owned process exited.
Daybreak and Horizon require a version 2 history receipt with callback
evidence. The report reader still accepts older version 1 snapshots for
the two Nordics games. Only the read-only readiness query retries a
temporary console timeout or busy pipe within the startup window.

If the field audio sampler fails, the runner saves the partial observation,
reports the cause and proceeds to cleanup.
The saved report checks the staged binary hashes, copied-value comparison and
linked restoration evidence. Keep the entire output directory for replay.
The Sky trial uses each pinned build's own saved-field contract.
Without the native options, the runner performs the external-only test.

With a pinned Nordics candidate and the unminimized Adamas condition, the
native stage exports the combined Actor details through the loaded mod. It
compares the declared Terrain class and its float bits to bracketing
independent memory copies, records the full export and verifies the original
Framework and Scene loader bytes after detach. The Release acceptance command
selects this check for Nordics when `--read-only-station --with-audio-sessions`
are supplied with the complete game selection.

Use `--with-native-character-pose --with-startup-audio --read-only-station`
with the unminimized Horizon or Nordics field fixture and the staged audio
probe to check the selected character. Each trial brackets the Lua status
query with independent reads of the selector, Scene membership, stored name
and pose. Three matching comparisons across advancing owner updates are
required. The saved Actor details receipt retains interrupted samples and
the original function fingerprints.

Add `--with-native-character-health --with-startup-audio --read-only-station`
to either runner with an unminimized Nordics Adamas fixture and a pinned
Release stage. The direct runner also requires `--audio-probe`. After field
readiness, the probe compares Lua's current and effective maximum HP with
independent reads before and after each call. It checks an initial health
callback and cancellation across continued owner updates without changing HP.
The saved report audits the exact original fingerprints, the copied float
bits and the callback timeline in the linked Actor details receipt.

Add `--with-native-actor-methods` with the pinned native options to check the
[Actor method declarations](engine-api.md#actor-method-declarations) and four
read-only getters. The test compares the scalar values with original code
and the 16 transform values with independent copies from the same known
player before and after the Lua call. It checks the setter declarations
without calling them. The report requires the selected check and its linked
observations before accepting the trial.

Add `--with-native-time-scale` with either pinned Sky native selection to
check a [conditional Framework edit](engine-api.md#conditional-sky-time-scale-edit).
The probe independently reads the exact Framework field before the mismatch,
after the mismatch, after writing `0.75`, and after detach restores `1.0`.
The copied fixture must start at `1.0`. Saved report replay checks the same
receiver and the exact field bytes for each observation.

Add `--with-native-placement` with a pinned Sky2 native selection to test
the guarded coordinate API in the protected copied field. The probe
verifies the original placement body and hook tail, checks that a stale
comparison leaves X unchanged, applies a 0.01-unit adjustment and restores
X with `fdk.set_player_coordinate_if_current`. It records Lua results and
independent position, quaternion and transform bytes after owner updates.
Y and Z are checked around each edit, and the independent observations
allow bounded vertical simulation drift. The saved report requires both
motions and a normal protected cleanup.

Add `--with-native-resource-edit` with the pinned Sky2 native selection
to check a one-point CP edit through
`fdk.set_player_resource_if_current`. The protected probe verifies that a
stale comparison leaves CP unchanged, then checks the edit and explicit
restoration after advancing owner updates. It compares the complete
status values, current player and Framework identity, the pinned getter
and setter, and the saved original-code restoration.

Add `--with-authored-script` with the pinned native options to compile the
installed `wait-and-scale.fdk-asm.json` example. The trial rejects a truncated
program, then runs the compiled `WaitAndScale` function as a private VM job.
It checks that the job starts queued, advances through a private wait, yields
integer 47 to one completion callback and releases active job storage. Saved
replay recompiles the archived source and verifies the stored program bytes
and result. The same option is available in the Release acceptance command.
The Release workflow checks the installed compiler input with
`fdkss_vm_instrument --check-job` before it starts the game. The staged
checker, source, compiled bytes and structured result are linked to the
Release receipt. A structural refusal stops during staging. The native
trial uses the same archived program bytes after launch.
When the candidate provides `fdk.preview_compiled_job`, the same trial also
checks the three preview modes and verifies rejected programs leave the
owned queue empty. It compares the wait preview with the actual job result.

The report audits saved identity, known-field evidence, child receipt hashes,
window samples, counter progress and cleanup. Foreground samples show which
desktop and process were observed. They cannot reconstruct events between
samples. The Present value measures a selected CPU-side return path.

## Observe owned Windows audio sessions

Add `--audio-probe <path to fdkss_audio_session_probe.exe>` to a protected
run to sample audio during the known field. The executable is available in
the Release build and in the installed tools directory. The runner pins and
archives its bytes, and the probe checks the owner's PID and creation time
before and after each read. It records counts, existing mute state and
normalized peaks from attributable shared render sessions.

Audio observations are read-only. Unknown or cross-process sessions appear
as incomplete attribution, and an unavailable meter appears as missing.
The five samples describe their observation window. Exclusive streams,
physical audibility and audio between samples are outside that scope.
With startup audio enabled, the field receipt uses the first five bounded
samples from its owned startup stream during the field observation interval.
That stream has a 2.5-second field window and at least 200 ms between each
helper's exit and the next sample. The audit checks the five rows against
the linked startup receipt.
[Windows audio sessions](https://learn.microsoft.com/en-us/windows/win32/coreaudio/audio-sessions)

Add `--with-startup-audio` to sample the owned process from shortly after
resume until before teardown. The direct runner also takes `--audio-probe`.
The Release runner stages the probe automatically. Both require
`--read-only-station`. The separate startup receipt brackets launch, the
known field and any native phase. It checks the original process creation
time throughout, including when the authorized candidate DLL is attached.

The worker spaces samples at least 200 ms apart, bounds the number of
samples and checks the recorded coverage gaps. Missing attribution or
nonzero peak without verified mute for every active session interrupts
the owned run. Completed samples remain in the failure receipt. The
probe reads mute state and meter values without changing audio settings.

The protected Horizon run recorded 36 samples across startup, the field
and native work. Windows reported all active sessions muted at each
active sample. Some of those samples had a nonzero meter value.

On a power-managed machine, `--keep-awake` requests that Windows keep the
system awake while the test runs. The runner restores the thread's previous
state on exit. The display can idle, and an explicit sleep command still
takes precedence. An overnight controller can hold the same temporary
request for its own lifetime. Configure that only when the controller can
release it when work ends. [Windows execution state](https://learn.microsoft.com/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate)

## Execution-mode coverage

To observe Sky 1's ordinary title menu, run the protected command with
`--with-sky1-title` and the same `--executable`, `--fixture`,
`--field-contract` and `--output` inputs used for a copied-save field run.
This option opens an unminimized window on the separate desktop, starts the
game without the resume argument, and samples the title controller without
input or a native attachment. The runner requires three samples from the
same title record with advancing frame counts and verifies normal process
exit and original saves and settings. Replay the result with `report`.
[Title diagnostic fields](title-phase.md#sky-1-title-diagnostic)

Run `python tools/run_isolated_game_test.py matrix` to check the eight pinned
Present plans and see which game profiles support separate-desktop launch.
Supply up to 32 `result.json` paths after `matrix` to audit selected trials and
list accepted and failed receipts by game and window condition. A profile
without a selected passing receipt shows no live evidence in that report.

| Game | Offline Present profile and original-code replay | Prior minimized owned phases after foreground setup | Separate-desktop copied-save workflow |
| --- | --- | --- | --- |
| Sky 1st Chapter | Verified | Verified with protected background preference | Verified, including minimized window |
| Sky 2nd Chapter | Verified | No separate claim | Verified, including minimized window |
| Ys X: Nordics | Verified | Scoped owned passive checks after foreground preparation | Verified unminimized in Adamas. Both counters were flat when minimized. |
| Ys X: Proud Nordics | Verified | Scoped owned passive checks after foreground preparation | Verified unminimized in Adamas. Both counters were flat when minimized. |
| Trails through Daybreak | Verified | Scoped attached minimized clock batches | Verified unminimized in Montmart Bistro. The clock advanced while minimized and Present stayed flat. |
| Trails through Daybreak II | Verified | Scoped attached minimized clock batches | Verified unminimized in Montmart Bistro. The clock advanced while minimized and Present stayed flat. |
| Trails beyond the Horizon | Verified | Scoped attached minimized clock/resource observations | Verified unminimized in VAR-halla Sector. The clock advanced while minimized and Present stayed flat. |
| Kyoto Xanadu | Verified | Scoped attached minimized clock batches | Open |

The verified separate-desktop workflow covers both Sky, Nordics and Daybreak
builds, plus Horizon.
The existing
[game-test runner](game-tests.md) still owns the individual eight-game live
core lifecycle scopes. [Passive tests](passive-game-tests.md) remain
available for already-running sessions. Startup on the normal input desktop
without any game activation remains unverified.

Kyoto has verified separate-desktop title startup and core teardown.
Its copied-save field route still needs a separate-desktop navigation method.
A synthetic window on an unswitched desktop received targeted key messages
without switching the input desktop. The game executables also use Raw Input
APIs. Live title preparation through those messages remains unverified.

On Sky 1 and Sky 2, add `--with-resource-startup` to the unminimized native
trial with the read-only station and the audio probe. Sky 2 also requires
`--with-startup-audio`. The runner enables the shipped
ResourceJournal, PlayerResourceJournal and BattleRosterJournal in the temporary
stage. It records the log prefix containing all three starts before a separate
field read. On Sky 1 the prefix must include the unavailable player sample.
The runner compares the settled player resources and empty roster with
independent reads. The standard graphics, clock and resource checks run after
verified native teardown. The stage log can be recorded and replayed with the
[combat observation tools](combat-observations.md).
