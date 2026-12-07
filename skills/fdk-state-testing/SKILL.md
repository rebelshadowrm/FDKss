---
name: fdk-state-testing
description: Test pinned FDK games through bounded structured API and independent memory observations, record state transitions and diagnose failures without screenshots. Use for core/state regression or waiting on known numeric states; UI navigation and rendering require separate evidence.
---

# Test through game state

For desktop-preserving checks on explicitly identified existing attachments, use
`tools/passive_game_tests.py MANIFEST --plan`, then a new `--output` directory.
Read [passive test limits](../../docs/reference/passive-game-tests.md). The tool
uses the same read-only samplers without focus, input or lifecycle operations.
Pin current PID/creation/module path/hash and a confirmed loaded mod; all8 core
profiles and supported owned-query scopes retain separate acceptance. Never force
background updates after a timeout. Failed/unrun checks remain visible; this
does not establish fresh gameplay, save loading, retained lifetime or cleanup of
an attachment the passive tool did not create. Keep offline/synthetic validation
distinct from a natural background trial on a prepared game.

Read [game tests](../../docs/reference/game-tests.md) and the selected build's
[support boundary](../../docs/reference/supports.md). Reuse the shared runner;
do not create per-game launch/save/cleanup implementations. Native capability
work still needs its independently proved receiver/layout/ABI contract.

For Sky2 before attachment, use `tools/sky2_title_state.py plan --enabled`,
`record --pid PID --enabled --output NEW`, and `report NEW`. The optional
condition uses advancing paired phase-5 storage and a stable typed numeric
selection. Absent controllers and disabled menus remain visible in the
observations. Keep current PID/creation and original-body checks in place.
See [stored title scope](../../docs/reference/memory-state-trace.md#sky2-stored-title-menu).
Add `--confirmation --enabled` to the standalone plan and record to check a
live Continue dialog's typed phase-18 storage, selected index and advancing
counter. Use the same file-only report. This opt-in observation has its own
receipt version and sends no game input. See the
[confirmation scope](../../docs/reference/memory-state-trace.md#sky2-continue-confirmation).
For a fresh owned Sky2 core case, select `with-sky2-title-state` in the matrix.
The shared runner records the same enabled condition before attachment on
natural startup and retains its linked receipt. Use the established save
protection and cleanup workflow.

For any pinned core-lifecycle matrix case, `with-external-startup-trace` adds
the shared stored-state capture between original validation and attachment.
The saved auditor checks the same process and absence of an observed FDKss
module. A pinned Sky field fixture also supplies its map condition.
Add `with-external-startup-timing` to that case for a supported Nordics,
Daybreak, Horizon or Kyoto stored clock. Check the linked version and mode.

For an independent stored clock check in either pinned Nordics game, use
`memory_state_trace.py --application-timing` or the matching batch preparation
option. Confirm the requested mode in the saved version 3 receipt and use
`memory_state_report.py` to replay it. The stored Application values cover
different fields from the owner comparison. See the
[external clock scope](../../docs/reference/application-timing.md#external-stored-observations).

For a fresh owned test, add `--with-state-trace` to `tools/run_game_tests.py`.
Core tests produce separate before/after-reload JSON receipts. Sky2's saved-field
scenario keeps its independent known-save map/player/battle assertions and adds
a core trace. Use isolated copied saves and built-in resume only where documented.
Run affected synthetic checks before live work.

For either Sky build's `core-lifecycle`, use `--known-field-contract` with an
isolated single-slot fixture and its separately proved built-in resume route.
Read the strict schema in the game-test guide. Calibrate the initial map/position
separately, freeze the fixture hashes/expectations, then require fresh repeats.
The shared runner compares two advancing API/native samples before reload and
two after reload, tied to the independently validated core owner. An available
empty battle roster is required; missing roots are not zero records. Transitions
reset readiness, stable differences fail, and non-atomic copies establish no
retained reference lifetime. Keep Sky2's legacy `saved-field` contract unchanged.
Matrix cases use `known_field_contract`; preserve its archived bytes and fixture
inventory for saved-result auditing. Do not update expectations to make a failed
trial pass; record a new calibration with the reason and use fresh output paths.

For repeated or multi-game work, use `tools/run_game_matrix.py` with a private
local manifest rather than writing another launcher script. Read the manifest
schema in the game-test guide. `--plan` preflights all selected cases without
launching; `--repeat` creates fresh trials; each result is audited and failures
remain visible. Incomplete cleanup stops further launches. Use its `STOP` file
between trials rather than killing an active runner/game. A clean failed trial
can be followed by another independent trial; this never authorizes replay of an
uncertain mutation inside the old process.

Add `native_clock` with the built example DLL path to a `core-lifecycle` case
to exercise the hybrid mod across reload. Compare the plan's DLL and Lua hashes
with the intended build and retain the case's frozen inputs. The runner checks
the actual callback thread against the independently verified core owner on
both generations and records stop cleanup.

For copied stored-scene fields on all six non-Sky profiles, add `--with-current-scene` to the
core scenario (matrix option `with-current-scene`). It compares two advancing
observations at startup and on both sides of reload, including the real observer
mod and independent native copies. With a known-scene route it additionally
checks the fixture identifier. Read [stored-field limits](../../docs/reference/current-scene.md):
identifier writes can precede load failure, deletion can precede pointer clearing,
and neither owner execution nor rereads proves receiver lifetime or all-writer
exclusion. Do not substitute a historical loader completion or infer readiness.
Add `--with-scene-trace` with both flags above to require the stored identifier in
before/after reload traces. Known-save cases use their fixture-derived target.
For a passive recorder on an existing attachment, use `--current-scene` and/or
`--scene-identifier <exact path/name>`; a target implies copies. Numeric state and
identifier conditions combine through AND. Unsupported/malformed targets refuse
before process queries. Field transitions reset consecutive progress; stable
mismatches remain terminal. Keep earlier receipts' original scope explicit.

For both Nordics builds, use `--with-application-timing` (matrix option
`with-application-timing`) for independently matched application counter/step/FPS
copies at startup and before/after reload. The status CLI uses `--application-timing`.
Require complete tuples, advancing Framework owner/progress and joined samplers.
Counter wrap is valid; small deltas can leave historical reported FPS. Sampling
gaps reset consecutive matches and preserve bounded native/API diagnostics.
Do not widen numeric equality or call these values wall-clock measurements.
Read [timing semantics](../../docs/reference/application-timing.md).

For both Nordics builds, Daybreak I/II, Horizon and Kyoto, `--with-scene-inventory` (same matrix option) requires
two advancing independent/native/API class-count observations at startup and
before/after reload. Read [inventory scope](../../docs/reference/scene-inventory.md).
Class counts include inactive pools: title already has Player classes. Never use
presence/totals alone as gameplay readiness, party size, liveness or a retained
Actor handle. Pair relevant fixture/path conditions separately. Recursion has
bounded original/synthetic coverage; recorded live tree coverage varies by
profile and does not establish every natural state.

For the six separately verified non-Sky field profiles,
`--with-scene-actor-metadata` checks separately pinned stored string slots,
optional hashes and raw flags through the bounded transfer. Read
[metadata scope](../../docs/reference/scene-actor-metadata.md). Do not infer
semantic string roles or fabricate a hash: the Daybreak word at+0x34 starts a
second string. The older Nordics name/hash API keeps its own independent scope.
Horizon/Kyoto slots instead use+0x10/+0x38; their auxiliary words at+0x34/+0x5c
remain omitted. Kyoto flags use+0x190, and its unregistered base slot0 accessor
must not be relabeled a deleting destructor or an accepted complete body.

Version2 matrix results archive selected tool/contract/Lua/scenario/fixture inputs
and check drift before and after every cleaned trial. Keep that archive beside
`matrix.json`; never edit it to repair a result. Python identity and package
versions are recorded, but this is file provenance rather than isolated execution
or a complete environment guarantee. A changed method needs a new matrix output.
Use the one-file audit in [test results](../fdk-test-results/SKILL.md).

For the pinned Daybreak I Edith scene test, prefer version2
`scene_preparation` with `method: "native-title-phase"`. Match the exact copied
fixture and build. The shared runner independently compares two advancing title
observations at phases 6 and 13 before the two inputs; stale or stalled copies
never trigger keys. The title update thread may differ from the Framework owner.
The final native scene completion, Lua journal and restoration remain separate
assertions. Version1 calibrated waits remain explicitly identified fallback
assumptions. Never generalize those route-specific IDs to another game or save.
Daybreak II's copied Montmart route uses version3 `native-title-memory` instead:
uncached diagnostic title copies bracket the checked application query. It requires
its own application baseline4, not Daybreak I's3. Its public title API remains
unsupported. Require two advancing native records at each known phase, final
scene/journal acceptance and full native restoration. Other successful title
background scene completions are not the requested save.

Horizon's copied VAR-halla route uses version4 `native-title-memory`, its own
phases7/14 and application baseline4. The diagnostic checks original code and
copies its separately recovered title records around the application query.
Require exact `scene/d6010.json`, independent `d6010` and the journal, rather
than title-background `scene/e2000.json`. Builtin resume is refused for this scene
test after a recorded missing-completion experiment. This adds no public title
API; it is not a calibration for another save or generic menu navigation.

Kyoto's version5 route uses its own copied Story autosave, exact
`scene/d0052.json` and App3. Gate Enter on native phase4 with selected main command0;
gate W on phase8 with confirmation index1 (No), then Enter on phase8/index0 (Yes).
Require two advancing records at each gate, original menu/script contracts,
input-enabled flags and the pending slot5 script wait. The reader checks the exact
loaded system script hash; a matching phase alone never authorizes an input.
Use actual `savedata` isolation and preserve parent configuration. Final copied
completion, native full path, Lua journal and restoration remain required. There
is no supported builtin resume switch or public Kyoto title API. Inputs that time
out are not replayed; resolve the owned run and its cleanup first.

Both Nordics scene tests use their separately pinned `--resume-latest` routes,
isolated fixtures and exact expected paths. Proud Nordics has its own direct
Scene root and full-path descriptor; never transfer original Nordics offsets.
Require the native stored path, copied completion, Lua journal and separate
application baseline across reload. A completion remains historical evidence,
not a retained Scene or generic gameplay-ready predicate.

For an existing healthy attachment, discover a fresh PID, creation FILETIME and
loaded mod. Run `tools/game_state_trace.py --game <profile> --pid <pid>
--creation-filetime <fresh filetime> --mod <loaded mod> --output <new private.json>`.
The recorder sends bounded read-only console queries; it never launches, injects,
reloads, sends input, writes memory or exits a game. Do not treat a console timeout
as cancellation of a separately queued mutation.

All eight pinned profiles support core owner/update comparisons. Six non-Sky
profiles additionally compare native copied application IDs; Kyoto includes its
presentation rectangle. Unsupported fields are explicit. `--state-id N` waits for
numeric equality with `--samples` consecutive progressing observations, within
`--timeout`. IDs are per-build values, not generic gameplay/menu/save-safe labels.
Sky gameplay uses its existing scene/player/battle tools and fixture assertions.

Read the receipt's `status`, `error`, `summary`, `transitions` and `gaps` first;
inspect full observations only for the failing contract. A non-atomic transition
resets the consecutive-match count and records a gap. Stable native/API mismatch,
owner regression, process/module replacement or access failure ends the trace.
Never repeatedly sample a mismatch until it happens to pass. After reload or
replacement, establish a fresh trace with current identities.

For a new test: baseline, one bounded authorized action, then a named state
condition. Screenshot evidence remains useful for unknown menus, focus and
rendering; prefer state for already proved engine values. Missing readers are
explicit gaps, never permission to transplant offsets or infer pointer lifetime.
Keep receipts, saves and original dumps private. Record cleanup independently:
a passing passive trace proves neither hook restoration nor a completed detach.

For both Nordics builds, `--with-scene-actors` adds six independent/native/API
comparisons of [stored Actor records](../../docs/reference/scene-actors.md). Names
are raw hex bytes, hash/flags opaque, and traversal order belongs to the copy.
Never infer active/gameplay/party semantics or persistent identity from these
fields. Preserve nil versus empty, source changes and console output refusals.

Daybreak I inventory uses its own dynamic Manager root/self-link and22 Actor
tables. The old name/hash API stays Nordics-only. The separate metadata API
pins Daybreak I's own strings and flag offset1A8; never transfer Nordics18C.

For all six pinned non-Sky builds, `--with-scene-actor-spatial` compares owned
stored translation/raw XYZW quaternion values with independent reads at startup
and before/after reload. Compare float32 bits, including signed zero, through
the bounded exporter. Keep coordinate frame/units unassigned; do not normalize
quaternions, infer active Actors or join separately captured rows by traversal
order. Field changes reset the bounded condition; stable mismatches fail. Read
[spatial copy limits](../../docs/reference/scene-actor-spatial.md).

Initial owner readiness can outlast a single console read. The shared runner
records and retries only its two known initial read-only RPC timeout forms
inside the existing10-second readiness condition. It reacquires genuine focus
and still requires owner progress. This does not authorize reinjection, export
begin replay, writes, arbitrary-error retries or changing later test assertions.
Preserve failed trials and use a fresh output path after a diagnosed repair.

Kyoto uses its own Manager+0x198 Scene link, primary descriptor+0x158 and child
pointer/count+0x170/+0x178, rather than the other inventory profiles' primary+0x30.
Retain the independent reader's exact profile guard and every per-object vtable
reread. RTTI names may be reused only within a query; the metadata observation
is still reread and no metadata cache survives into the next query.

When optimizing a reader, preserve its accepted baseline and compare both readers
before the API query, then in reverse order afterward. Alternate the first reader
across advancing samples, require all copied values to agree, and reset on source
transitions. Count actual ReadProcessMemory calls (including RTTI internals) and
report query times separately from process opening/build hashing. Use bounded
fresh selected-save trials through the shared runner, retain input identities and
cleanup, and exercise installed tools. Synthetic speedups and fewer read calls
do not prove game FPS improvement, atomic snapshots or retained-object safety.

For large existing Nordics Actor copies, use
[`export_scene_actors.py`](../../tools/export_scene_actors.py) through a confirmed
loaded mod. It captures once and transfers owned data through bounded pages;
retain independent before/after reads and compare its `snapshot` field exactly.
Keep synthetic enlarged-payload transport checks separate from natural native
Actor acceptance. Confirm task-cache cleanup. On a lost begin reply, never
repeat the snapshot automatically: reconcile the recorded key/token in the same
process/build/mod. A failed cleanup receipt is unresolved work, not a pass.

After a successful CLI export, use
[`actor_export_summary.py`](../../tools/actor_export_summary.py) for bounded
historical statistics rather than loading all stored strings into context.
Use its `--compare` only for multisets of copied values; traversal order, names
and hashes never pair instances. Keep fresh independent comparisons, advancing
owner evidence and transfer cleanup in the live acceptance receipt.

For startup failures, inspect the recorded phase before retrying. The shared
runner's `startup_window_wait` distinguishes pre-attachment window/focus gaps
from initial read-only console gaps (`initial_read_gaps`). Neither is a native
sample or menu predicate. Preserve failed receipts, resolve cleanup and use a
fresh process/output for the diagnosed retry; never replay an uncertain mutation.


For title-startup rejection, use
[`title_state_trace.py`](../../tools/title_state_trace.py) before writing a custom
probe. It reads Daybreak I/II, Horizon or Kyoto through their existing independent
readers, with fresh process/build/module identity and no injection, Lua mod or
input. Record-only mode retains missing/inactive records; optional phase and
application numeric conditions require consecutive advancing title frames.
Keep private receipts and bounded console summaries. A condition match is not a
menu permission, cached title-API freshness check, selected-menu check or save
acceptance. Do not replace the shared runner's navigation gates with this tool.
On a timeout, preserve the trace and compare the accepted native or vanilla
baseline as appropriate before repeating the same setup. Unknown startup UI may
still need a diagnostic capture. See [bounds and statuses](../../docs/reference/game-tests.md#passive-title-state-diagnosis).

When a passive experiment needs a task-owned launch, reuse the shared Runner's
readiness and cleanup flow. In particular, bind_ready already bounds early
loader gaps (missing main image and Windows24/299); a direct Backend.bind call
can fail before process modules settle. Preserve launch ownership before binding
and resolve the owned process before restoring isolated saves. A diagnostic
receipt alone does not establish complete game-test cleanup.

Use [owned-export predicates](../../docs/reference/actor-export-query.md) for
repeatable conditions on existing copied values before writing ad-hoc JSON scans.
The query tool validates the complete successful export, exact profile and
cleanup receipt, then applies only supported raw class/byte/hash/flag/component
predicates. It preserves duplicates, whole-byte alignment and float32 bit
comparisons, and keeps unavailable distinct from an available zero count.
Default output omits individual values; optional rows are bounded and copy-local.
Keep artifact/query hashes and distinguish historical condition matches from
fresh independent live acceptance or persistent Actor identity.

For count/selection conditions on accepted owned Actor APIs, prefer the
[live projection client](../../docs/reference/live-actor-query.md) over paging
complete exports. It validates a single owned Lua snapshot and compares the
declared projection against independent memory reads, preserving raw byte/flag
semantics and float32 bits. Keep two advancing owner samples, identity guards
and explicit transition/deadline receipts. Counts-only checks do not establish
full-snapshot stability or gameplay. Use the shared task Runner for launches and
cleanup; its input catalog includes Lua tool templates. Exercise generated Lua
through the existing real-runtime export-test fixture before live acceptance.
The independent live reader now follows the declared projection: complete tree
and type guards, predicate fields after class filtering, and complete values only
for bounded selected rows. Count-only reads need no Actor value bytes. Do not
replace this with full memory captures when unrelated transforms are moving, or
claim that unconsumed fields were independently checked. Native/Lua validation
still covers every snapshot row; preserve ordinary producer refusals.

Keep helper commands headless on Windows. For an accepted built-in resume route,
observe the pinned scene completion/journal/application baseline before Actor
inspection; a reachable but initializing collection can correctly refuse its
copy. Preserve that refusal and fix ordering instead of retrying arbitrary native
errors. Startup/menu, projection agreement and lifetime are separate claims.

For repeated passive conditions, prepare with `--reuse-batch <saved-batch>` rather
than copying its old process/module pins. The tool audits the complete saved batch,
requires one session for the selected exact game/build, copies only its checks and
budget, and captures fresh identities with the requested current mod. Preserve
the returned batch/manifest hashes. Reuse refuses partial/failed or ambiguous
sources and conflicting check overrides. Its offline `--plan` reads saved files
only; a passed historical expectation does not establish today's state/readiness.

Natural passive acceptance currently covers original and Proud Nordics minimized
saved fixtures before/after reload, including filtered owned copies. For a
separate explicitly owned test-window preparation, use an asynchronous OS show
request and verify actual IsIconic/foreground state; a queued request is not its
completion. Restore only that task-owned window for normal lifecycle cleanup.
The passive client itself performs none of these operations. Do not change engine
activation flags or infer that other games progress in the background. See
[Microsoft's asynchronous window contract](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-showwindowasync).
The projected-query consumer also has separate Daybreak I count-only and bounded
Terrain spatial acceptance before/after reload, with source/full/component clients
while the task-owned window remained minimized. This does not promote the whole
passive manifest runner or other Daybreak I query combinations.

Use `--with-background-trace --with-state-trace` for the maintained shared
`core-lifecycle` owned-window phase, or the same matrix option names. Read the
[owned background protocol](../../docs/reference/game-tests.md#background-traces-in-an-owned-test).
Do not reproduce private launch/minimize/reload code. Queued OS requests remain
pending until observed complete; resolve them before any inverse/replay or native
cleanup. Preserve an unresolved process/protected save tree and its exact request
receipt. Background monitor/restore failure cannot be relabelled as a clean pass.
Normal startup/other assertions can still use foreground; daytime existing-session
work should use the no-UI passive client instead.

Use `prepare_passive_game_tests.py --game <id> --mod <loaded-mod> --output <new-plan>`
to capture and reread exact process/sole-module pins without manual transcription.
Omit `--pid` only when exactly one matching game is running. `--with-owned-counts`
adds supported zero-selection checks; inspect the reported omitted kinds. `--plan`
is entirely offline. Add `--owned-query KIND:FILE` for a saved custom count
condition. The plan shows each query file's hash and preserves declared order.
Preparation reads identity only, without engine RPC, window
control or readiness/capability acceptance; the passive runner must verify those
at execution. Preserve ambiguity/race/unknown-build refusals and existing files.
The sole-match prepare-and-run workflow has separate minimized Horizon fixture
acceptance before/after reload with source/full/component clients: core progress
and zero-selection metadata/spatial counts. Other filter/kind/game combinations
retain their own acceptance boundaries; OS preparation belongs to the owned
test harness, not either passive command.

When a completed owned export crosses unselected moving values, retain its full
schema and token-cleanup validation but declare any independent comparison as a
count/selected-row projection. Use the established independent projection reader
and compare it with the same projection of the saved export. Never relabel a
failed full-snapshot bracket as a full match or replay an unresolved export begin.

Saved-check reuse has fresh minimized Kyoto/Daybreak II acceptance on new process
identities, before/after reload through source/full/component clients: core/scene
conditions, metadata counts and bounded GodRay/Terrain spatial values. Preserve
the distinction between the14 passive batches (including two foreground seeds),
385 sampled OS states and separate normal owned lifecycle/save cleanup. This does
not establish rendering headless, performance savings or all-game background use.

For an owned regression, use `--with-passive-checks --with-background-trace
--with-state-trace` instead of another private Runner subclass. Defaults check
core and supported counts; optional `--passive-batch-source` preserves audited
conditions with fresh pins. Matrix keys are `with-passive-checks` and optional
`passive_batch_source`. Preserve both prepared batches and the frozen declared
source files. The normal saved auditor checks their parent identity, hashes,
definitions and monitored background phases. Startup/reload/cleanup can still
need foreground; use the passive client directly for an existing user session.

For protected Sky1 only, add `--with-sky1-background-updates --isolate-saves`
to the state and background trace options. The owned runner verifies the
original preference, applies its journaled in-session setter once if disabled,
checks both phases against the typed Framework, and verifies original preference
restoration at detach. Use the matrix option `with-sky1-background-updates` and
keep any unassisted timeout as a separate result.

The maintained owned option has fresh Daybreak I/Kyoto/Sky2 acceptance, with
default counts, reused Kyoto conditions and Sky2 core respectively. Preserve the
Sky1 minimized console timeout as failed; its window/cleanup restored normally.
The first Daybreak I full spatial mismatch is also unresolved, not a transition
or a passed test. Its old triplet was lost; future comparison failures now record
a bounded private before/API/after packet and compact classification. Do not
accept record-order differences as Actor identity or retry a mismatch blindly.

For stored values when owner-thread queries cannot answer, use the separate
[memory-state recorder](../../docs/reference/memory-state-trace.md). It needs no
loaded FDKss/mod and performs no UI or engine call. Keep its stored-recorded /
stored-condition-met results separate from native/core progress: identical paused
values may satisfy stored observations. Use map-id only for Sky, state/scene
conditions for the six non-Sky builds, and retain exact identity/source guards.
The file-only memory_state_report validates these receipts without promoting
native API, readiness, lifetime or lifecycle acceptance.

External stored traces have fresh Sky1/Kyoto source/full/component acceptance,
including no-FDKss and minimized cases with separate normal native lifecycle
checks. Both Sky profiles and six non-Sky dispatches have synthetic coverage;
other natural game/state scopes remain separate. The recorder itself never
focuses/minimizes a window. For an owned before-injection trial, use the shared
runner's existing bounded window/original baseline wait before any window action.
Do not turn Sky1 stored success into minimized native-console acceptance.

For several repeatable external checks on an existing session, use
`memory_state_batch.py prepare/run/report` from the same guide. Preparation reads
two fresh identities and can copy only complete exact-game stored definitions
with `--checks-from`; it never opens saved PIDs. Both preparation and execution
have offline `--plan`. Reprepare after process/observed-module changes. Keep the
exclusive output directory, frozen manifest, ordered child traces and final result
together. This client performs no window or lifecycle operation; failed/partial
batches stop and remain failed rather than counting completed subsets.

For independent Framework window bytes on an existing pinned process, use
`framework_window_flags.py --game GAME --plan`, then `--game GAME --pid PID`
for a scoped read. Preserve the original-body and root/table checks and both
process/module snapshots. The returned raw bytes are non-atomic. Record OS
minimize/foreground state and actual progress through the separate checks.
Use `game_process_resources.py plan/record --with-framework-window-flags` when
the resource receipt needs those raw endpoints. Keep the counter interval
separate from either read and use the saved audit to verify the brackets.
Add `--window-hwnd` with the current game's explicit window handle for
independent OS samples inside the counter interval. Check the observed
conditions and longest gap in the saved report. Resource samples do not
establish continuous window state or game progress.
Use `compare --baseline-window foreground --candidate-window minimized-background`
to check both sampled conditions, shared HWND/thread and configured sample
spacing. Keep the field or progress evidence alongside the resource comparison.
Add `--with-game-timing` for two stored clock snapshots inside the counter
interval on any of the eight pinned builds. Both Sky readers use external
Framework memory and their own ring layouts. Plan before opening the process.
Audit the version 4 receipt for compatible profile,
clock brackets and raw change. A repeated history cursor can include a full
ring rotation. Preserve separate evidence for field identity and core progress.
Use `compare --baseline-clock-change` or `--candidate-clock-change` when every
receipt in that group must show a counter or history cursor change. Keep
unchanged and missing observations as failed qualification evidence.
Use `inspect_renderer_accounting.py plan --game GAME` for a pinned renderer
accounting qword. Record from an explicitly selected PID and creation FILETIME,
then check the new file with `report`. Keep the raw copied value separate from
GPU memory, resource lifetime and progress evidence.
Add `--samples` and `--interval-ms` for timed samples on one read handle.
Preserve partial series when the body, root, deadline or process pin changes.
Add `--qwords 3` when the test needs the verified adjacent renderer values.
Check the version 3 snapshot or version 4 series report for unsigned values
in field order. Keep the copied values with the raw receipt.
Use `game_process_resources.py plan/record --with-renderer-accounting` for two
raw copies within the same CPU counter interval. It can include `--with-game-timing`
and both window options. Audit the version 5 receipt and the two read brackets.
Add `--renderer-qwords 3` for both 24-byte endpoints in a version 6 receipt.
Check the reported field order and per-field changes alongside the raw copies.
For global JobManager scalars, use `inspect_job_manager.py --plan GAME` on a
pinned build. Use a fresh identity for a live sample. The tool compares the
full original worker bytes before and after the sample and accepts a saved
fixture as an optional cross-check. Apply the planned mask offset for that build.
Use `--samples` and `--interval-ms` for a bounded series on the same handle.
Audit a complete saved series with `--report` and preserve partial captures.
The scalar snapshot does not establish phase synchronization or Actor lifetime.

Saved conditions must suit the current preparation phase: a saved-field scene
condition need not hold at vanilla startup. The first Kyoto batch correctly timed
out on that mismatch and remains failed; a fresh phase-specific trial passed.
Sky1/Kyoto batches now have natural source/full/component no-FDKss/minimized
acceptance. Three stale no-module manifests refused after injection, then fresh
preparation passed. These are scoped stored checks, never owner/API advancement.

For supported Framework timing use the [separate contract](../../docs/reference/framework-timing.md)
and `--with-framework-timing`. Require complete float-bit/integer matching plus
independent owner advancement; ring index/population are not counters. For exact
float-copy promises, exercise conversion and real runtime transport under relevant
own-process FP modes. Do not alter the game's mode. Declare package consumers
before live use: graphical inspector source/full differs from status clients in
LiveIntegrationTools; a component is not automatically source-free or GUI-complete.

For external stored Daybreak I/II or Horizon clocks, use `memory_state_trace.py --framework-timing`
or `memory_state_batch.py prepare --framework-timing`. These use the separately
pinned independent reader without FDKss, a console request or owner progress.
Keep the version2 child receipt, selected definition and all float-bit/history
packets together; mixed batches must read the fields declared by each check.
Unchanged stored values can pass while the owner is paused. Use the native
startup/reload route above when accepting the API or owner boundary itself.

External Daybreak I/II clock acceptance covers no-FDKss foreground reads/batches
and attached saved-field minimized batches. Keep the failed vanilla-startup
minimize/crash diagnostic separate; clock/root availability is not OS window
readiness. The original request was not replayed or inverted; crash-process exit
resolved it and protected originals were restored. Repeated image setup also
caused a failed clock-only sampling window. The corrected single-handle pair
keeps exact matching, body/constant guards and fresh identity brackets; never
relax float equality to turn a gap into acceptance.

For Horizon, apply the exact 30-slot Framework history bounds and distinguish
its median from the Daybreak mean. The natural external scope includes
no-FDKss foreground traces and attached minimized saved-field batches. Use
the pinned reader and separate owner checks when testing the native API itself.

Use the [Kyoto original-frame reader](../../docs/reference/memory-state-trace.md#kyoto-original-frame-timing)
for external clocks on the pinned unmodified frame. A populated ring supplies
the latest raw step. Missing population is a gap and a modified frame refuses.
Keep fresh no-module evidence separate from the attached refusal and normal
runner cleanup. The separate owned-frame timing copy is available on the native path.

For existing Daybreak I, Daybreak II, Horizon or Kyoto attachments, use
`game_state_trace.py --framework-timing` or prepare
`--with-framework-timing` [passive core checks](../../docs/reference/passive-game-tests.md#optional-framework-timing).
Require both a matching clock packet and core owner advancement. Reuse the
passive batch with fresh pins and the same declared limits. Version 2 core
traces preserve float bits, ring words and bounded timing gaps. Keep separately
observed minimized-window and cleanup receipts with an owned trial.

For existing pinned original or Proud Nordics attachments, select
`game_state_trace.py --application-timing` or prepare a batch with
`--with-application-timing`. Require version 3, exact float32 rate words and
unsigned counter, plus independent owner advancement. Reuse definitions with
fresh attachment pins. See [passive Application timing](../../docs/reference/passive-game-tests.md#optional-nordics-application-timing).

Use the [process resource sampler](../../docs/reference/game-process-resources.md)
to record CPU time, working set and private commit while a pinned game runs.
Use a fresh PID and creation FILETIME, equal requested intervals for paired
tests and new receipt files. Pair resource evidence with independently checked
field and window states. Keep the sampler free of game input and window control.

For [Kyoto native timing](../../docs/reference/framework-timing.md#kyoto-post-frame-timing),
require the complete owned-frame comparison and a populated ring. Preserve
the original-frame external startup result and attached refusal as separate
controls. Record independent core owner progress and minimized-window evidence
with each applicable owned trial.
