# Shared autonomous game tests

For a protected copied-save launch and cleanup without activating the game's
desktop, use the [separate-desktop test](isolated-game-tests.md). Both pinned Sky
builds support unminimized and minimized window conditions.
Kyoto also supports a [separate-desktop title lifecycle](isolated-game-tests.md#verify-kyoto-at-the-title)
with independent owner and restoration checks.

For read-only tests on existing sessions without focus/input/launch, use
[passive session tests](passive-game-tests.md). These preserve the game's lifecycle
and stop on stalled progress; they do not replace owned-launch acceptance below.
For stored fields without owner-thread RPC or a loaded mod, use the separate
[external stored-state recorder](memory-state-trace.md). Its successes do not
assert native progress or API acceptance.

When a failed trial leaves a Windows minidump, use the
[offline crash summary](minidump-summary.md) before investigating a retry. Keep
the failed receipt and any separate recovery evidence alongside the summary.

## Background traces in an owned test

`--with-state-trace --with-background-trace` opts a `core-lifecycle` test into
asynchronous OS minimize/observe/restore around its two state traces. Matrix
cases use `with-background-trace` alongside `with-state-trace`. The default
workflow is unchanged. Startup, save preparation, other assertions, reload and
cleanup can still use foreground; use the passive client for existing sessions
that must keep their window state.

The shared runner pins its owned process/window, issues each OS show request
once and verifies actual minimization separately from non-game foreground
readiness. It records50ms OS samples during the read-only trace, then restores
the original minimized state. This is sampled desktop evidence, not atomic
history, performance measurement or all-game background support. The independent
core/state/scene checks and advancing owner requirement remain unchanged.

An asynchronous request acknowledgment is not completion. A timed-out queued
request remains pending and blocks a repeat/inverse until explicitly observed
complete. Failed phases retain their window/monitor/restoration receipt. Before
native cleanup, an outstanding request must settle and the owned window state
must restore; otherwise the runner preserves the process/protected originals
and reports incomplete cleanup. It never forces activation messages or updates.
Here a completed receipt means the target OS window state was observed; it does
not authenticate a particular event's execution or prove a drained message queue.
Keep these test-owned window operations separate from competing UI control.
The saved-result auditor requires both generations' completed requests, joined
monitor, background samples, linked state traces and restoration. Matrix input
archives include the helper and the new option declaration.

For a protected Sky1 core trial, `--with-sky1-background-updates` adds the
game's journaled in-session preference to the state and background trace
options. It also requires `--isolate-saves`. Matrix cases use
`with-sky1-background-updates`. The runner reads the original preference before
attachment, confirms the staged module and typed Framework, and enables the
preference once when the original is disabled. An enabled original requires
zero writes. The same Framework must remain enabled across both monitored
phases, and detach verification must find the original preference before exit.
The receipt auditor binds those observations to the state traces and exact
restoration evidence. An unassisted Sky1 trial with background updates disabled
can still stall while minimized.

Add `--with-passive-checks` to run a prepared passive batch inside each monitored
background phase, after its state trace. It requires `core-lifecycle`,
`--with-background-trace` and `--with-state-trace`; the matching matrix option is
`with-passive-checks`. Defaults check core progress and supported zero-selection
owned counts. Collections must be available; absence remains a failed check.

Optional `--passive-batch-source <saved-batch>` reuses an audited exact-game
batch's checks and budget. Matrix cases use `passive_batch_source` for that path.
The runner validates it before launch, copies only declared evidence files into
its output, and prepares fresh pins for its current `IntegrationProbe` attachment.
It preserves the copied source across both phases. Original source changes still
fail the matrix input-drift checks. No historical process is opened.

The saved auditor requires both manifests/preparation receipts/batches, exact
parent identity/module/mod, preserved check definitions and budgets, linked hashes,
and the existing background monitor/restoration evidence. Matrix audits also
compare reused source bytes with the declared input archive. Failed, missing or
changed evidence cannot promote a partial pass. This owned workflow still has
foreground startup/reload/cleanup; the [passive client](passive-game-tests.md)
itself never controls a window. An implemented option or synthetic pass supplies
no new game-specific minimized, rendering or performance acceptance.

An owned Actor comparison failure also records a bounded private before/API/after
packet and producer context, plus a compact absence/schema/value/order
classification. Packet creation is limited to16MiB and never overwrites an older
capture. Failure remains failure; matching record multisets do not establish
Actor identity or justify accepting a reordered copy. Keep the packet hash with
the parent receipt when diagnosing a mismatch without screenshots.

See [Microsoft's asynchronous window contract](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-showwindowasync).

[run_game_tests.py](../../tools/run_game_tests.py) extends the existing Sky2
runner rather than replacing it. Shared staging, identity checks, console,
deadlines, save preservation and cleanup remain in
[run_sky2_integration.py](../../tools/run_sky2_integration.py). A profile-bound
backend reuses its window/input/normal-exit controls. The original Sky-only
process helper's build guard remains intact.

## Accepted scenarios

The latest continuous-development milestone adds **Kyoto and Horizon**, so all
eight now have `core-lifecycle` scenarios. Sky2 retains `saved-field` separately.
Kyoto/Horizon/Daybreak I/II use independent root/main-owner/frame contracts and respective
delta offsets `+0x38` / `+0x40`; complete restored bodies are 1,075 / 765 bytes.
New adapters reuse the same Framework bridge and retain broader API refusal.
Each newly added game passed two independent fresh-process runs before promotion.

`--with-diagnostics` additionally stages the portable
[RuntimeDiagnostics mod](../../examples/Mods/RuntimeDiagnostics/Scripts/main.lua),
observes its timer samples and engine delta, checks its build/owner against
independent memory, reloads it and verifies start/stop for both generations.
The full source checkout supplies this optional example. It changes no gameplay
state and retains no engine references. See [release gates](release-definition.md).

Kyoto's first boot created a new profile `state.json` and briefly replaced its
window. That attempt was recorded as failed before attachment and exited safely;
no original save was changed. Accepted repeats use the discovered profile's
scene directory and restore its pre-run `state.json`. Foreground availability
is now polled within a deadline, never established by a fixed wait.
Kyoto's actual save inventory is its `savedata` directory; `scene` is a separate
directory and is insufficient for save-preservation evidence. Use the actual
save root and isolated copies for further tests. Historical core receipts that
inventoried only `scene` do not cover the system save in `savedata`.

Later October 12 continuous-development acceptance extends the same core
lifecycle scenario to **Sky1, Proud Nordics and Daybreak I/II**, each repeated
in two fresh processes. No navigation keys, screenshots or startup sleeps are
used in these core scenarios. Sky1 captures/restores its observed background
preference rather than assuming a default. Daybreak I/II use the existing bridge
with independent complete frame bodies (1,346 / 1,477 bytes), original startup
main-thread publication and main-loop receiver/delta evidence. Both retain
Actor/property/VM capability refusal. This earlier milestone preceded the
Kyoto/Horizon/Daybreak I/II acceptance above.

Core profiles use `--game sky1`, `--game ysxpn`, `--game daybreak1` or
`--game daybreak2` with `--scenario core-lifecycle` and their exact executable
and existing save root. No save is required to load; that directory is inventoried
and preserved. The public build regression suite passed 96/96 groups after the
Daybreak adapter addition; private original-code tests are separately opt-in.
Core acceptance does not establish loaded gameplay, transitions or Actor safety.

October 12 fresh-process acceptance covers **Sky2 and Ys X: Nordics**. Sky2
loads the pinned local Krone Trail fixture and compares map/player coordinates
and identities independently; its [fixture requirements](live-integration.md)
are unchanged. Ys X tests the verified Framework core without loading a save,
sending menu keys or invoking Actor/VM APIs. It independently reads Framework
root, vtable and owner-thread identity, checks the patched frame body, compares
the callback thread, observes progressing updates, start and an owned timer,
reloads once into a new generation, and checks one stop per generation.

Both require exact executable validation, fresh PID/creation/image/module
identities, restored original hooks, normal owned-process exit and unchanged
save hashes. Ys X restoration checks all **1,358** frame bytes against the pinned
original executable and independently recorded body hash. This proves the
inventoried core hook restoration, not arbitrary patches or Actor ownership.

```powershell
python tools/run_game_tests.py --list
python tools/run_game_tests.py --game ysx --scenario core-lifecycle `
  --executable '<game directory>/ysx.exe' `
  --save-root '<existing YsX save directory>' `
  --bin-dir build/Release --output .cache/ysx-test-01
python tools/run_game_tests.py --game sky2 --scenario saved-field `
  --scenario-file '<private known-save scenario.json>' `
  --executable '<game directory>/sora_2nd.exe' `
  --save-root '<Sky2 savedata directory>' `
  --bin-dir build/Release --output .cache/sky2-test-01
```

Use an unelevated Windows session, pinned Python dependencies, a complete source
checkout and a Release native build from its unchanged native sources. Outputs
must be new private directories; `--repo-root` selects the source checkout for
installed tools. Unsupported profiles/scenarios refuse before launch. Existing
target sessions are preserved. Each run copies the DLL into a new stage; loaded
DLLs and unrelated mods are never overwritten. No saves are distributed or
modified. All receipts, logs, backups and original-code manifests remain private.
Public tests are synthetic and never launch games.

## Built-in resume launch

`--resume-latest --isolate-saves` opts into a game's built-in startup request.
The default launch is unchanged. Sky2's pinned `-resume_latest` path passed two
fresh known-save runs with no navigation inputs or title delay: map/player
identities and coordinates matched independent memory, the field roster was
empty, and original hooks, configuration and saves were restored. Continue using
its exact private `saved-field` fixture contract. Receipt timestamps characterize
observations; no measured duration becomes a readiness threshold.

Both Nordics builds, Daybreak I/II, Kyoto and Horizon additionally accept their copied known-save native scene paths
through `--with-scene-loads`; see [scene-load observations](scene-loads.md).

Seven pinned executables contain the reported argument (`-resume_latest` on
Sky1/2; `-latest` on Ys X/Proud, Daybreak I/II and Horizon). This is discovery
rather than general loaded-gameplay acceptance. The protected built-in resume
fixtures have separate loaded-state checks for both Sky, Nordics and Daybreak
builds, plus Horizon. Kyoto's pinned executable has neither reported string
and this option refuses there pending parser evidence.
The registry records these distinctions. A core scenario using resume still
asserts only core functionality; it never claims a loaded field from a state ID.

For isolated core experiments, `--save-fixture '<private directory>'` selects an
explicit complete copied save directory instead of copying the original inventory.
The runner records its file hashes, protects the original directory by rename,
archives test writes and restores originals after owned-process exit. Keep only
the intended gameplay fixture and necessary system data in that directory;
selection of the latest save remains game-specific. No save repair is performed.

Original Nordics provides an existing `UserInterface.skip_intro` configuration option
and `Coop.coop_enable`; investigate the former separately from resume and keep
the latter false for baseline tests. Neither option approves a custom hook or a
native load ABI. A direct native load operation remains unsupported.

## Pinned Sky field fixtures

For either Sky build, `core-lifecycle` accepts `--known-field-contract <private.json>`
with `--save-fixture`, `--isolate-saves` and `--resume-latest`. The contract pins
one copied save directory (`save000` through `save179`) and optional `sdmem000`;
extra slots, linked paths, malformed JSON and mismatched hashes refuse before
launch. Sky1 selects `saveNNN/user.dat`; Sky2 selects `saveNNN/savedata`.
The existing Sky2 `saved-field` scenario retains its separate inventory contract.
Sky1's isolated Perzel Farm save and Sky2's isolated Krone Trail save each passed
two fresh fixed-contract runs, including reload and independent empty-roster
checks. Both Sky builds have opt-in original-code tests for their own
`-resume_latest` paths. The Sky2 tests verify the argument, one-shot startup
request, saved-slot guards and Win32 receiver scheduling with 36 generated
cases. Those cases exercise the request before file access. The owned field
fixtures supply the separate game-time load and cleanup evidence.

The private JSON has exactly `format: "fdkss.known-field"`, `version: 1`, `game`,
`build_sha256`, `fixture_tree_sha256`, `save_file`, `save_sha256`, `map_id`,
`position` (three finite numbers) and `empty_battle: true`. The tree hash is SHA256
of the relative-path/file-hash dictionary serialized with sorted keys and compact
JSON separators. Establish map and initial position through a separate observed
calibration, then freeze the contract for fresh repeats. Do not derive expected
values from the same observation being accepted or treat save metadata as a
memory-layout proof. Saves and calibration receipts remain private.

`known_field.py` checks each build's own roots, tables, class identities, map,
player coordinates and battle header, rereading copied sources. It brackets the
public API observations with independent memory copies. Two advancing observations
must match before reload and two after reload, on the independently validated core
owner. API/native positions must agree within0.002 world units and remain within
0.05 of the calibrated spawn. The battle manager must be available with zero
records; an absent manager is not an empty roster. Source changes reset readiness;
stable mismatches fail. These copies are non-atomic and prove no retained lifetime.

Use `known_field_contract` in matrix cases with the same required options. The
matrix archives the contract and selected fixture bytes. Saved-result auditing
recomputes all four comparisons, binds their owner/progress to core evidence,
checks archived input consistency and requires original saves restored. A saved
audit establishes receipt consistency, not a new live observation.

## Startup evidence and independent capabilities

Installed live tools include the selected read-only native source contracts needed
by the runner under `src/windows`. An installed-only run uses the install prefix
as `--repo-root`; its input archive records the files present in that bundle.
A source-checkout archive also includes the broader Windows source set. Neither
archive alone proves which sources produced the separately hashed native DLL.

`--with-scene-inventory` checks both Nordics profiles' [stored class/count
inventories](scene-inventory.md) at startup and before/after reload. Each phase
requires two advancing comparisons with independent memory and the status CLI.
Matrix option `with-scene-inventory` requires a supported core profile. Counts
include pools, and classes already exist at title; keep fixture/path conditions
separate from class presence. No Actor handle or native call is enabled.

`--with-application-timing` checks both Nordics profiles' [copied application
counter/step/reported FPS](application-timing.md) at startup and before/after
reload. Each phase requires two advancing Framework observations with complete
API/native tuple matches. Matrix cases use `with-application-timing`; other games
and scenarios refuse before launch. Sampling gaps reset matches and preserve
bounded diagnostics. Counter wrap and historical reported FPS remain explicit.

`--with-current-scene` compares all six non-Sky builds' [stored scene identifiers](current-scene.md)
at startup, before reload and after reload. Each phase needs two advancing
independently checked observations and matching CurrentSceneObserver output.
An [interruption](current-scene.md#resume-after-a-refused-read), a new
delivery or a changed gap count restarts the pair. An empty identifier
counts only after the observer has delivered a verified absence. The
report reader accepts earlier packets with just `observations` and
`snapshot` when all six rows use that format. They carry no gap history.
Known-save scene cases also require the fixture's stored path/name. The flag is
core-only and refuses other profiles before launch; matrices use option
`with-current-scene`. The observer, status CLI and inspector share the public
copy semantics. Saved-result auditing verifies all six comparison packets and
observer cleanup; a historical receipt audit never supplies fresh acceptance.

Add `--with-scene-trace` alongside `--with-current-scene --with-state-trace`
to include stored identifiers in both linked trace receipts. A known-save scene
case supplies its exact expected identifier as a trace condition. Matrices use
option `with-scene-trace` and require the same dependencies. The auditor checks
the declared target against the archived fixture case, replays progressing
matches and gaps, and refuses missing copy/condition evidence. Earlier matrices
without this explicit option retain their original trace scope.

### Repeatable local matrices

`tools/run_game_matrix.py` reads a private version1 `fdkss.game-test-matrix`
manifest. Each entry in `cases` has a unique lowercase `id`, `game`, `scenario`,
`executable`, `save_root` and optional `options` list using shared-runner flag
names without `--`. Paths resolve relative to the manifest. Optional
`scenario_file`, `save_fixture`, `known_field_contract`, `expected_scene_path` and `timeout` preserve the
shared runner's exact fixture/feature requirements. Keep local paths and saves
outside public source.

```json
{
  "format": "fdkss.game-test-matrix",
  "version": 1,
  "cases": [{
    "id": "daybreak-core",
    "game": "daybreak1",
    "scenario": "core-lifecycle",
    "executable": "<local game directory>/kuro.exe",
    "save_root": "<local existing save directory>",
    "options": ["with-diagnostics", "with-state-trace"]
  }]
}
```

Run with `--bin-dir <Release binaries> --output <new private directory>`.
`--plan` validates all selected cases without launching or writing;
`--case <id>` selects a case and `--repeat N` requests 1..20 distinct fresh
processes per case. All selected executables, scenarios, feature dependencies,
save directories and Python dependencies are checked before the first launch.
Trials run sequentially because foreground input/focus is shared. Each uses the
existing runner, new stage, deadlines and cleanup; no uncertain mutation is
replayed and no process is forcibly terminated by the matrix controller.

`matrix.json` is atomically replaced after each trial and retains failures.
A clean failed trial may be followed by another selected trial; incomplete
cleanup or an unexpected runner exception stops all further launches. Create an
empty `STOP` file inside the matrix output to stop between cleaned trials.
Existing output directories are refused. Receipt audits validate linked traces
where requested. Matrix coverage is per scenario and does not promote core tests
to gameplay, Actor/VM or native-function acceptance.
The matrix records native input hashes and stops if a rebuild changes them
between trials; one matrix cannot silently combine different binaries.

New runs emit version2 matrix results and preserve selected method inputs under
`input-snapshot/`: both imported and source Python tool sets, source validation
contracts, selected Lua mods, scenario/preparation files, the matrix manifest
and copied fixture bytes. The manifest records file hashes, sizes and paths plus
Python identity and dependency versions. Bounds limit file count and byte sizes.
`--plan` reports the selected input count/size without creating an archive.
Inputs are checked before and after every trial, including the final one.
Detected drift stops further launches and retains the completed cleanup evidence.
Copied mod bytes in each actual stage must match the archive. Generated core
probe sources for both reload generations are also retained and hashed.

Add `"native_clock": "<built DLL path>"` to a `core-lifecycle` case to include
the [NativeClock hybrid example](native-mods.md). The plan reports the DLL and
`examples/Mods/NativeClock/Scripts/main.lua` hashes for each selected case that
declares the fixture. Execution freezes both inputs and checks the bytes copied
into each fresh stage. Saved audits require matching callback-owner evidence and
positive clock progress in both reload generations, plus confirmed mod stops.
This verifies the selected example under the core lifecycle scenario.

Add `with-sky2-title-state` to a Sky2 core case to observe the advancing stored
title menu before attachment. The standalone runner flag is
`--with-sky2-title-state`. Use it on natural startup. Built-in resume and the
saved-field scenario have separate routes. The recorder takes three matching
phase-5 observations within the remaining test deadline and a 45-second cap.
It saves a hashed `sky2-title-before-attach.json` receipt. A timeout stops this
trial before attachment and preserves the recorded observations for review.
See [stored title scope](memory-state-trace.md#sky2-stored-title-menu).

Run `python tools/game_test_report.py <matrix-output>/matrix.json --require-traces`
to check the whole saved matrix with one command. It verifies archived copies,
case links, actual staged native/mod bytes, expected scene paths and journals,
in addition to linked runner/trace/restoration evidence. Legacy version1 matrices
remain auditable with input provenance explicitly unavailable. These are selected
file checks, not isolated Python execution or a complete OS/game environment
guarantee; already imported modules and unrecorded external libraries are outside
that claim. Saved audits remain historical consistency checks.

Compare the captured inputs of two saved version2 matrices before rerunning a
regression.

```powershell
python tools/game_test_inputs.py before/matrix.json after/matrix.json --max-rows 12
```

The command verifies both archives, compares file sizes and hashes by logical
name, and lists changes to the recorded native pins and Python environment.
Original source paths are excluded from copied-file equality. Failed and stopped
matrices retain their recorded status. Changed files appear first.
`--max-rows 0` shows totals only. Add
`--require-identical` to make a valid comparison return exit code 1 on a
difference. The comparison reads saved files and can run with games closed.

For Daybreak I scene tests, `scene_preparation` names a private version2
`fdkss.scene-preparation` JSON object with `game`, `build_sha256`,
`fixture_tree_sha256`, `expected_scene_path` (`scene/c0000.json`),
and `method: "native-title-phase"`.
The CLI equivalent is `--scene-preparation <file>` alongside `--with-scene-loads`,
`--with-application-state`, `--isolate-saves`, `--save-fixture` and the expected
path, without `--resume-latest`. Only the observed copied Edith fixture route is
supported. The preparation record must match the complete fixture inventory; its
validated contents and hash are retained in each output.

Preparation sends at most two focus/identity-checked Enter presses (Continue and
confirmation). Each requires two advancing, independently compared
[title-phase observations](title-phase.md), with age at most 250 milliseconds,
stable current/requested phases (6 then 13), and a counter beyond entry.
Application state 3 is also required. Polling has a bounded deadline and sends
no input on a stale, stalled or unexpected phase. There is no fixed title or
inter-input sleep in this method. The phase thread is recorded independently
of the Framework owner. These are gates for this exact copied-save route;
they do not establish generic menu readiness. Actual success
requires the native completion, independent normalized stored scene name, Lua
journal, lifecycle and cleanup checks. Startup-resume can load the field before
the observer attaches and is refused for this particular scene test.

Version1 remains an explicit calibration fallback. It replaces `method` with
`title_wait_assumption_seconds` (20..60) and `inter_input_seconds` (0.7..3).
Those delays are assumptions, not native readiness evidence. Receipts distinguish
both methods and retain each native gate's independent before/API/after values.
The saved-receipt auditor checks declared title observations against those
independent records, rejects stale/stalled gates or missing inputs, and links
complete extra native-body restoration to the same process baseline. These
consistency checks remain historical evidence, not new live observations.

Daybreak II uses version3 with the same common fields, `game: "daybreak2"` and
`method: "native-title-memory"`. Its exact copied Montmart fixture has a separately
recovered title controller owned by the field manager. The runner reads uncached
scalar records twice around an independently compared application-state query,
requiring two advancing stable observations at phases 6 and 13 before the inputs.
Its application baseline is **4**, including at title; Daybreak I's **3** must not
be transferred. Application state alone never triggers input. A stalled counter,
source replacement, wrong phase/build/fixture or changed baseline prevents keys.
This read-only non-atomic diagnostic route exposes no second public title API,
retained receiver or native save-load call. Its receipts preserve both native
copies and the independently checked application evidence. There is no fixed
title/inter-input sleep, and final scene/journal/cleanup assertions remain required.

Horizon uses version4 with `game: "horizon"`, `method: "native-title-memory"`
and expected path `scene/d6010.json`. It requires its own exact copied VAR-halla
fixture inventory. The pinned Manager title member, 45 callbacks, four inline
records and dispatcher were recovered separately. Its Continue/confirmation
phases are **7 and 14**, both with independently checked application state **4**.
Two advancing stable records gate each of the two Enter inputs. The diagnostic
also checks complete original code bodies before reading; it retains no receiver
and supplies no public title API. The generic static walk of its main handler
retains an unresolved computed switch; selected Continue and confirmation edges
have separate pinned bytes/table evidence and observed natural UI correlation.
Use this preparation without builtin resume: title-background `scene/e2000.json`
does not satisfy the exact gameplay completion. Other saves/menu routes remain
outside this fixture-specific procedure.

Kyoto uses version5 with `game: "kyoto"`, `method: "native-title-memory"`
and exact path `scene/d0052.json`. Its copied Story autosave179 fixture is separate
from user saves. Use the actual `savedata` tree, preserving parent `state.json`.
Three independently gated inputs load it: Enter on title phase4/Continue command0,
W on confirmation phase8/No index1, then Enter on phase8/Yes index0. Each gate
requires two advancing native records around an independently compared App3 query.
The main selection, confirmation choice, menu input flags and pending script
`menu_wait` command are checked separately. The exact loaded system script is
hashed; modified scripts, inactive/setup menus, wrong selections and stale records
do not trigger keys. No calibrated delay or screenshot assertion is used.

These diagnostic copies retain no engine object and expose no public title API.
They are non-atomic and do not prove lifetime or same-address reuse safety. Final
scene completion, independent full path, Lua journal and cleanup remain required.
The builtin resume switch remains refused: inspected startup argument handling
provides no supported save-load option. Other fixtures/menu routes are unaccepted.

### Review saved coverage across games

Use `game_test_coverage.py` to compare saved owned runs, existing-session
passive batches, external stored-state traces and diagnostic receipts in one report. Each supplied
receipt goes through its original auditor first. The report lists the selected
evidence for every pinned game, including games with no selected evidence.

```powershell
python tools/game_test_coverage.py --owned run/matrix.json --passive passive-run --stored prior-state.json --require owned-core
```

Repeat each input option for additional receipts. `--require` checks one view
for every pinned game. The supported views are `owned-core`,
`owned-state-trace`, `passive-core` and `external-no-module`. The last view
requires a successful stored trace with no FDKss module observed. The report
distinguishes incomplete coverage from failed audits, and bounds the failure
rows with `--max-failures`. It reads files only. Existing-session observations
and owned process restoration retain their original scopes.

Add `--job-manager PATH` for a saved JobManager scalar series. The original
series auditor checks the saved profile, sample count, timing, field widths and
attachment pins. Coverage lists the validated receipt and sample counts for
each game. `--require job-manager-series` requires a complete series for each
of the eight pinned games. Owned lifecycle, passive checks and stored-state
coverage still need their corresponding receipts. See [JobManager series](tools.md).

```powershell
python tools/game_test_coverage.py --job-manager captures/horizon-job-series.json --save-manifest captures/job-coverage.json
```

Add `--resources PATH` for a saved process resource receipt. The original
auditor checks the counter reads, scope and any OS window, clock or renderer brackets.
Coverage counts validated receipts, receipts with sampled OS window state, and
receipts with paired game timing or renderer accounting endpoints. To require
these views across all eight games, use `--require process-resources`,
`--require process-resources-window`, `--require process-resources-clock` or
`--require process-resources-renderer`. Duplicate receipt bytes fail the audit.
Use the [resource comparison](game-process-resources.md) to check specific
window conditions and review the recorded clock and renderer values.

```powershell
python tools/game_test_coverage.py --resources captures/horizon-window-clock-resources.json --require process-resources-clock
python tools/game_test_coverage.py --resources captures/horizon-clock-renderer-resources.json --require process-resources-renderer
```

Add `--renderer-accounting PATH` for a [raw renderer snapshot or series](tools.md).
The renderer auditor checks the exact receipt and process pins. Coverage
keeps snapshot counts, series counts and total series samples per game.
Use `--require renderer-accounting-snapshot` or
`--require renderer-accounting-series` for the corresponding eight-game
view. Duplicate or incomplete receipts fail the audit.

Add `--timing-coverage` to report clock evidence in the same audit.
The two Nordics profiles use Application timing. Daybreak I, Daybreak II,
Horizon and Kyoto use Framework timing. Sky1 and Sky2 retain their state views.
The clock views distinguish `owned-runtime`, `passive-runtime`,
`external-no-module` and `external-attached`. The no-module view records
the audit paths used for the clock evidence, through an owned startup receipt
or through a directly supplied stored trace.
External views describe stored reads and runtime views use independently
checked copies. Repeat `--require-timing VIEW` to make any of these methods
required for the six clock profiles. This option includes the timing section
and leaves the generic eight-game requirements available.

Use `--save-manifest` to keep the chosen receipt paths, SHA-256 hashes and
coverage options in a new private file. Replay the same selection without
retyping the paths or requirements. Manifest version 5 stores the paired
renderer resource requirement. Prior manifest versions continue to replay.

```powershell
python tools/game_test_coverage.py --owned run/matrix.json --passive passive-run --timing-coverage --save-manifest captures/coverage.json
python tools/game_test_coverage.py --manifest captures/coverage.json
```

The manifest uses absolute paths to the selected root receipts. Replay checks
their hashes before and after the audit, and runs the receipt auditors again
on linked evidence. Renderer accounting selections use version 4. Resource
selections use version 3. JobManager selections without resources use
version 2. Existing versions 1–3 still replay.
A moved or edited root receipt requires a new selection.
Use an existing directory for the new file. `--manifest` supplies all inputs
and options, including any requirements. The report remains a file-only audit.

For an owned `core-lifecycle` run, add `--with-external-startup-trace` or the
matrix option `with-external-startup-trace`. After the original engine baseline
and before attachment, the runner saves two matching external stored-state pairs
from the same owned process. The reader refuses an observed FDKss module. A
declared Sky known-field fixture also supplies its exact map condition. Other
startup observations retain explicit absent state or scene values when present.
The saved report verifies the receipt hash, phase ordering, original identity
and declared condition. A linked pass supplies the `external-no-module` view.
This optional operation leaves the existing owner and cleanup assertions in place.

Add `--with-external-startup-timing` with this trace to select the build's stored
clock. The matrix option is `with-external-startup-timing`. Both Nordics use
Application timing. Daybreak I/II, Horizon and Kyoto use Framework timing.
The saved audit binds the option and the selected timing receipt version.
See [external timing reads](memory-state-trace.md).

### Bounded state recordings

Fresh-process acceptance covers all eight pinned core profiles before and after
reload. Installed-tool regressions additionally exercised Sky2's known-save field
scenario and original Nordics' known scene/journal with a numeric state condition.
All retained the runner's independent restoration, original-save and normal-exit
checks. Core trace acceptance does not broaden a game's engine API support.

Add `--with-state-trace` to a shared runner invocation to record independently
checked state before and after core reload. Sky2 `saved-field` instead records
one core trace after its existing known-save assertions. Receipts include process
creation/executable/module identities, native/API comparisons, update progress,
transitions and non-atomic gaps. A passing trace requires three consecutive
progressing observations; a mismatch fails the scenario and uses normal cleanup.

For an already attached game with a loaded Lua mod:

```powershell
python tools/game_state_trace.py --game daybreak1 --pid <fresh-pid> `
  --creation-filetime <fresh-creation-filetime> --mod <loaded-mod> `
  --samples 3 --timeout 10 --output <new-private-receipt.json>
```

The recorder performs read-only console and native memory observations. It never
launches, injects, sends input, reloads, detaches or closes a game. All eight pinned
builds compare core owner identity and progressing callbacks; the six non-Sky
builds compare copied application IDs and Kyoto also compares its presentation
rectangle. Unsupported values are reported explicitly. Full source checkout is
required for the original core body contracts (`--repo-root` for installed tools).

`--state-id N` waits for the numeric state with consecutive progressing samples;
it accepts only that profile's verified slot range. A transition gap resets the
consecutive count. Stable native/API disagreement, changed process/module identity,
owner/count regression or inaccessible memory terminates the recording. Time and
observation budgets bound failures; receipts are never overwritten. A numeric ID
does not establish loaded gameplay, menu readiness or receiver lifetime. No
screenshots or calibrated startup delays contribute to these assertions.

The portable [state-testing skill](../../skills/fdk-state-testing/SKILL.md) explains
baseline/action/condition workflows and how to read compact receipt summaries.

`game_test_report.py <run-directory> ... --require-traces --require-games <ids...>`
processes saved runner results and linked trace files. It checks phase/cleanup
evidence, pinned builds, generation coverage, matching process/stage identities
and summary consistency, and includes receipt hashes. Missing or failed runs stay
failed. This is a read-only audit of historical files, not new live acceptance.
See the portable [results skill](../../skills/fdk-test-results/SKILL.md).

Each phase records UTC start/end and duration. `startup_transitions` records UTC,
elapsed time and evidence for process readability, original-contract readiness,
owner/update readiness, scenario state and cleanup. These are observations at
bounded polling resolution, not exact internal initialization timestamps.

Two local fresh-process measurements (elapsed seconds from runner start, including
preflight) characterize the accepted sequence; they are not timing thresholds:

| Observation | Ys X runs | Sky2 runs |
| --- | --- | --- |
| Original contract ready | 2.55 / 2.70 | 4.55 / 4.89 |
| Independently checked core owner/update ready | 2.94 / 3.09 | 5.00 / 5.31 |
| Known saved world verified | Not exercised | 31.96 / 32.41 |
| Restored and normally exited | 6.62 / 6.73 | 33.03 / 33.62 |

An additional installed-tool Ys X run passed with owner readiness observed at
3.16 seconds. None of these measurements establishes when a save menu is safe.

Ys X startup readiness requires the pinned original frame body, a typed
Framework root and a nonzero owner thread. Core readiness additionally requires
the registered callback thread to match the separately read native owner, and
the probe's start/update/timer to execute. No calibrated startup delay is used.
Sky2 engine readiness requires advancing accepted update callbacks and an
independently read typed Framework owner. This is **not save-menu readiness**:
the current scene/player exports can be unavailable during both logos and title.

Sky2 therefore retains the bounded 20-second/five-input fallback documented in
its guide. The delay is an explicit assumption, never a verified readiness
transition or success assertion. Every input is focus/identity checked and the
loaded map/player must still pass within its failure budget. Slow startup or
different menus fail rather than receiving unlimited keys. Screenshots/OCR are
absent from test assertions; any future screenshots are diagnostic artifacts.

The main `--timeout` is a maximum failure budget (90 seconds by default); each
query/mutation has a smaller wall-clock bound. Cleanup has a separate 30-second
budget. Attach/reload/detach are sent once; a timeout never authorizes replay.
Cleanup still verifies restoration and closes only the test-owned process.

| Optimization | Acceptance now | Evidence required before promotion |
| --- | --- | --- |
| Save loading safe | Unverified for both games | Pin title/menu-state producer and transitions from original callers; compare independent live state through logos/title/load and show required subsystems initialized |
| Logo skipping | Unimplemented, unverified | Prove presentation-only branch and initialization dependencies; compare natural/skipped startup and cleanup on fresh processes |
| Direct native save load | Unimplemented, unverified | Prove exact ABI, receiver lifetime, slot/path meaning, initialization prerequisites and failure/cancellation behavior; validate copied fixture and natural loaded-state equivalence |

These are separate capabilities. A safe menu predicate does not approve a logo
bypass or a native load call. Existing build/owner evidence and checksum tooling
do not establish the loader's ABI. This phase calls none of those unverified
operations and does not jump past initialization.

## Eight-game extension structure

[game_test_profiles.json](../../tools/game_test_profiles.json) records pinned
executable identities, accepted adapters, eligible scenarios and five test layers.
Entries are plans, not all-game support claims; per-run receipts own acceptance.

| Games | Adapter scope | Next scenario work |
| --- | --- | --- |
| Sky2 | Bounded Sky engine APIs | Accepted saved-field; verify menu predicate and add lifecycle/transition cases |
| Ys X | Framework core and copied application state | Core checks and save-load/Main-menu copies accepted; state 4 is not gameplay-ready |
| Sky1 | Bounded Sky adapter; core lifecycle accepted | Add independent fixture/navigation/game-state scenario |
| Proud Nordics | Framework core, copied application state and scoped controller scene completions | Isolated Adamas fixture with independent full path and Lua journal; broader gameplay meaning remains unverified |
| Daybreak I/II | Framework core, copied tracked state and scoped field-manager completions | Exact copied-save scene/journal tests; separate per-game title gates; broader Actor/gameplay meaning remains unverified |
| Kyoto, Horizon | Framework core, copied tracked state and scoped field-manager completions | Separate isolated fixtures and native title gates; Kyoto also checks script/menu selection and input readiness |

`--with-inspector` validates the hidden read-only runtime inspector on the six
non-Sky core profiles, alongside `--with-diagnostics`. It checks owner and copied
state against independent memory before and after reload. Sky's existing
object/battle inspector smoke workflows remain separate. Kyoto may additionally
use `--with-application-viewport` (with `--with-application-state`) to validate
the copied [presentation rectangle](application-viewport.md) and observer example.
These startup tests do not accept dynamic resizing, device loss or gameplay labels.

Keep layers distinct: **startup** identifies a fresh process and independently
observed readiness; **core runtime** covers attachment, owner updates, timers,
mod reload/stop and restoration; **game-state** validates a known loaded fixture;
**native functionality** proves each accepted operation with separate originals
and independent comparisons; **lifetime stress** covers transitions, concurrent
writers, destruction, cancellation, exceptional paths and address reuse only
when an applicable ownership contract exists. Passing core cannot promote the
other layers. Extend strategies and scenarios through the shared runner instead
of creating eight independent launch/cleanup implementations.

## Ownership remains a separate bottleneck

The Framework callback contract proves a core execution thread, not completion
of all scene producers or ownership of arbitrary receivers. Shared RTTI, pointer
readability and idle pending-group samples do not supply a borrow window.
Worker callbacks may precede group decrement/signal; cancellation, exceptional
paths and reused receiver addresses remain relevant.

For Ys, this blocks Actor/scene collection exposure, property/native receiver
calls, retained models/transforms/resources, Actor-context VM jobs and
create/remove/lifetime hooks. A copied read-only snapshot needs a pinned typed
collection plus a demonstrated stable borrow window against every relevant
writer and destruction path. Retention/invocation additionally needs matching
acquire/release and cancellation contracts. The narrow evidence is original
producer/receiver callers correlated with frame phases and natural live
transitions; another broad RTTI inventory will not suffice.

Core mod lifecycle, scheduling/timers, console, native plugin reload, exact-build
guards, offline RTTI/schema/SDK tooling and bounded archive/table/model tools can
advance independently. Existing accepted Sky APIs and original research remain
preserved. No general Actor ownership or combat-consumer integration is attempted
by these scenarios.

Both Nordics core cases can add `--with-scene-actors` (matrix option
`with-scene-actors`) for six independently bracketed copies of stored name bytes,
hash and opaque flags across reload. See [record semantics and bounds](scene-actors.md).
Copy order, names and hashes are not persistent identities or gameplay predicates.

`game_test_summary.py <matrix-output>/matrix.json --require-traces` runs the same
saved-receipt auditor and returns bounded aggregate coverage and failed-first
trial details. `--max-rows 0` gives totals only; omitted row counts stay explicit.
Add `--timings` to summarize the recorded monotonic runner and phase durations.
Each group reports the sample count, minimum, median and maximum by game,
scenario and outcome. Failed and interrupted phases stay visible in their own
groups. Receipts without timing fields count as unavailable, and inconsistent
timing fields fail the requested breakdown. The durations cover work inside the
runner, starting with preflight. Matrix input freezing and saved auditing occur
outside that interval.
The [portable results skill](../../skills/fdk-test-results/SKILL.md) describes
when to inspect the detailed report instead. This never replaces fresh tests.

Daybreak I core cases also support `--with-scene-inventory` with an independent
dynamic Manager/self-link reader, own22 Actor class tables and six comparisons
across reload. The older name/hash record API remains Nordics-only; the separate
metadata API has its own per-game strings/flags. Stored counts and class presence
are not gameplay/party predicates.

Daybreak II also supports independently proved copied inventory via its own
dynamic Manager/table/self-link and23 Actor/two Scene types. The native update
uses different virtual slots from Daybreak I; no original method is invoked by
the copier, and stored name/raw-flag records remain Nordics-only.

Horizon core cases can add `--with-scene-inventory` for independently compared
class-count copies from its own Manager and23 Actor/two Scene type tables. Its
registration/append/lifecycle bodies are separately pinned; incomplete source
paths remain rejected. Inventory does not copy string/flag fields; use the
separate metadata API where supported. Actor handles remain unavailable.

Kyoto core cases also support `--with-scene-inventory`. Its independent reader
uses the own Manager+0x198 Scene link, primary descriptor+0x158 and child
pointer/count+0x170/+0x178, with25 Actor/two Scene tables. Original receiver,
append/reserve, update and teardown evidence is checked separately from live
copies. The shared runner retains six paired comparisons and cleanup receipts;
stored names/raw flags and retained/callable Actor APIs remain separately scoped.

The public `fdk_scene_actor_export` test group exercises the paginated owned-copy
transfer through the actual Lua runtime/C ABI using synthetic records. It covers
4096 records beyond the ordinary console text limit, one snapshot call, nil versus
empty, malformed metadata/pages/records, lost begin/cleanup replies, reload,
deadline/interruption and token-specific cleanup. A large synthetic transfer is
transport evidence; native extraction still requires its own private and fresh
independent comparisons.

All six non-Sky pinned core cases additionally accept `--with-scene-actor-spatial`
(matrix option `with-scene-actor-spatial`). Two independent/API pairs at startup
and before/after reload must match stored translation/quaternion float32 bits,
including signed zero. Paged transfer cleanup, wire counts, owner/progress and
case declaration are audited. Coordinate basis and units are unassigned; raw
quaternions are not normalized. See [spatial copy limits](scene-actor-spatial.md).

At initial attachment only, the shared runner can repeat its read-only core
state query within the existing 10-second readiness window. It accepts the
known pipe availability timeout, the previous console timeout message and
the three [transfer timeouts](tools.md#console-transfer-timeouts) for the request, reply and
acknowledgment. A failed Windows wait stops the check. `initial_read_gaps`
records each allowed gap. The runner reacquires genuine foreground focus
and still requires owner progress. It never repeats injection, writes or
export begin operations to recover from these timeouts.
Later comparisons retain their own failure conditions. An earlier failed trial
stays failed; a diagnosed repair is tested in a fresh output directory.

Before attachment, Kyoto has a 30-second window/focus condition. Other shared
core cases retain 10 seconds. This polls for the genuine visible game window,
with no fixed delay or menu-readiness assumption. `startup_window_wait` records
the budget, known gap counts and successful wait duration. Unexpected guard
errors fail immediately. Attachment still follows the independent original-body
baseline; no injection or input is replayed by this window wait.

## Passive title-state diagnosis

`title_state_trace.py` reads the pinned Daybreak I/II, Horizon and Kyoto title
controllers plus their application IDs. It needs a running game and process-read
access, and works before injection without a Lua mod. It sends no input, launches
nothing, and does not attach, reload or call game methods.

```powershell
python tools/title_state_trace.py --game horizon --pid 1234 --phase-id 7 --application-state-id 4 --samples 2 --timeout 30 --output captures/title.json
```

Obtain a fresh PID/creation identity first; `--creation-filetime` can require the
known creation value. Exact build and existing reader checks remain. Process,
module and build identities bracket each observation. Application and title
reads also bracket each other; source transitions reset consecutive matches.
The receipt retains missing/inactive title records, transition gaps and the last
numeric values. Absence does not distinguish a missing controller from an
inactive record, nor explain a startup stall.

With no `--phase-id`, the tool records the requested number of observations,
including absent title records, and reports `recorded`. With a phase condition,
state and requested-state must equal that numeric ID, frames must advance in the
same indexed context, and an optional application ID must match. It reports
`condition-met`, `timed-out`, `refused` or `interrupted`; a late final read cannot
meet the deadline. Limits are120 requested samples,240 observations/gaps,60
seconds and a .05..5 second polling interval. Existing output files are refused.
Console output contains bounded counts and final scalars; detailed receipts stay
private.

These are independent non-atomic diagnostics, not the owner-thread cached title
API, its freshness checks, Kyoto's selected-menu checks or a save-load acceptance.
A numeric match authorizes no navigation. Keep the shared runner's established
predicates and final scene-load/cleanup checks. Use visual diagnosis when the
unrecognized startup UI matters; do not infer a skip key or relax a predicate.

Automation helper subprocesses use Windows CREATE_NO_WINDOW so console tools
do not introduce visible helper windows during foreground game tests. Genuine
focus checks remain required. Built-in resume cases with scene-load observation
now wait for the existing independently checked completion, journal and pinned
application-state baseline before their initial Actor/tree inspection. This
avoids inspecting collections during initialization; it does not retry native
copy refusals or establish receiver lifetime. Title-route startup ordering and
all final load/cleanup assertions retain their separate checks. Tool Lua assets
are included in the selected-input archive and drift checks.

The maintained passive-batch option passed fresh source/full/component owned
trials on Daybreak I and Kyoto, and a full-installed Sky2 known-field trial.
Their four successful parents passed8 batches/20 checks/40 observations and328
sampled background OS states, with normal native restoration/exit and unchanged
protected saves. Kyoto reused its scene/GodRay conditions; Daybreak I used default
core/metadata/spatial counts, and Sky2 core only. These scopes remain separate.
Sky1's console stalled during an unassisted minimized trace with its background
preference disabled. Window restoration and normal cleanup passed. One earlier
Daybreak I full spatial comparison also failed after reload; its cause is unknown.
A fresh instrumented run passed. Failed-triplet capture is now available, but the
missing original triplet was not reconstructed or relabeled.

`--with-framework-timing` (matrix `with-framework-timing`) requests the separate
separately pinned Daybreak I/II, Horizon and Kyoto Framework timing comparisons. It records two independently
matched copies at startup and on both sides of reload, with separate advancing
owner observations. Other profiles/scenarios refuse during preflight. The saved
auditor requires the declared complete packet; see [the copied contract](framework-timing.md).

### Optional Framework timing on existing attachments

For pinned Daybreak I, Daybreak II, Horizon and Kyoto, add `--framework-timing` to
the standalone `game_state_trace.py` command above. It records version 2 with
exact independent timing comparisons and separate owner progress. Unsupported
profiles refuse the selection. To prepare a reusable batch for an already
loaded mod, use [passive timing checks](passive-game-tests.md#optional-framework-timing).
The maintained owned startup/reload timing option uses its separate phase
receipts.

On an existing pinned Nordics attachment, `game_state_trace.py --application-timing`
records independently matched Application clocks and separate owner advancement.
The batch preparation option is `--with-application-timing`. See the
[version 3 receipt and reuse workflow](passive-game-tests.md#optional-nordics-application-timing).

### In-process non-Sky restoration verification

After the owned detach, the shared runner reads the complete original
Framework frame with the [existing verifier](tools.md). It records the same
identity, byte and hash evidence as the diagnostic CLI. It retries the read
only while the complete original body has yet to match. Process exit and save
preservation remain separate checks. The verifier's read deadline is
cooperative and a late return fails the parent.
The verifier parses the headers and section table of the hash-pinned executable
to map the original frame body. This avoids parsing unused PE directories.

Fresh original Nordics and Kyoto trials passed this route with the source and
tools-only runners. Each observed one detach request, complete frame
restoration, protected saves and normal exit.
