# External stored-state observations

`memory_state_trace.py` reads existing game memory without injection, a loaded
FDKss/mod, Lua, console requests, window control, input or lifecycle actions.
It is useful when owner-thread requests cannot answer, including a paused game.
It never substitutes stored values for native progress or API acceptance.

```powershell
python tools/memory_state_trace.py --game sky1 --pid 1234 --map-id mp0000 --samples 2 --output new-stored.json
python tools/memory_state_report.py new-stored.json
```

Both pinned Sky builds reuse their independent known-field reader: map identifier,
finite float32 player position and bounded battle count. The six non-Sky builds
reuse their independently verified application-state and current-scene readers.
Their path/name representations and state-slot limits remain game-specific.
No engine function or native console command is called.

## Nordics Application timing

On pinned original and Proud Nordics builds, `--application-timing` adds the
stored Application counter, update step and reported FPS. It checks the exact
original constructor, publisher, constants and typed root. Two copies on one
process handle compare the whole packet, including the float32 bits. The
counter can wrap. A retained reported FPS value is still copied history.

```powershell
python tools/memory_state_trace.py --game ysx --pid 1234 --application-timing --output new-clock.json
python tools/memory_state_report.py new-clock.json
```

Use the same option with `memory_state_batch.py prepare`, or reuse a successful
trace with `--checks-from`. These traces use version 3 with explicit
`application_timing: true`. The Framework option keeps its existing profiles and
version 2. Version 1 continues to record only the base state fields. See
[Application timing scope](application-timing.md#external-stored-observations).

## Sky2 stored title menu

On the pinned Sky2 build, `sky2_title_state.py` reads an existing process before
an FDKss attachment. It verifies the executable, selected original code ranges
and command table, checks the field-map manager and title/menu sources, then
compares two immediate copies. The receipt records absent sources, unavailable
selections and changed or unreadable pairs. It contains numeric phase words,
the menu bytes at `0xbc`, `0xbd`, `0xbf` and `0xc1`, and the selected index and
command when available. Object addresses are omitted from the copies.

```powershell
python tools/sky2_title_state.py plan --enabled
python tools/sky2_title_state.py record --pid 1234 --enabled --timeout 30 --output new-title.json
python tools/sky2_title_state.py report new-title.json
```

`--enabled` waits for consecutive pairs in stack position 0 with phase words
5 and 5, six items, menu bytes `[0,0,0,1]`, and a strictly advancing third
phase word. The source, selected index and command must agree across the
streak. Without `--enabled`, the recorder can also record matching absent or
disabled states. Supply `--creation-filetime` when reusing a known identity.
The command opens no windows and sends no inputs. It observes a specific stored
condition. Save navigation, command meanings and retained lifetime require
separate evidence.

### Sky2 Continue confirmation

Use `--confirmation` for the Continue dialog. The reader checks the original
dialog routines, callback words and enable threshold, then copies the typed UI
manager's slot-zero menu during phases 17 and 18. It records bounded numeric
selection, five menu bytes and two activation bytes. Missing sources and
changed or unreadable pairs are explicit. `--enabled` requires matching phase-18
pairs with two choices and the enabled bytes, then checks that the source,
phase row and selected index remain stable as the third phase word advances.

```powershell
python tools/sky2_title_state.py plan --confirmation --enabled
python tools/sky2_title_state.py record --pid 1234 --confirmation --enabled --output new-confirmation.json
python tools/sky2_title_state.py report new-confirmation.json
```

Confirmation receipts use version 2 and explicitly record this selection.
The default title-menu mode and the owned matrix's phase-5 check use version 1.
The reader supplies stored observations without focus or input. Save loading
requires its own field and save assertions.

On separately pinned Daybreak I/II and Horizon builds, `--framework-timing` additionally reads
the [stored Framework step/scale/history words](framework-timing.md). It verifies
each own complete constructor/producer and reciprocal constant before and after
the root/table/field copy. No FDKss module or owner callback is needed. Values must
be available and finite with valid history bounds; source transitions become
gaps, while invalid bodies/layouts refuse. Ring changes between accepted pairs
are allowed and supply no owner-progress, FPS or clock-accuracy proof.

This opt-in mode writes version2 stored traces with `framework_timing: true` in
the limits and a complete timing copy in every recorded non-null packet. The
auditor requires the matching version, selection and fields. Default version1
traces retain their exact schema and behavior; unsupported builds refuse before
process access. For example:

```powershell
python tools/memory_state_trace.py --game daybreak1 --pid 1234 --framework-timing --output new-clock.json
python tools/memory_state_report.py new-clock.json
```

Use `--map-id` only for Sky. Other builds accept `--state-id` and/or exact
`--scene-identifier`, with AND semantics. Without conditions, checked absence can
be recorded explicitly. Absence never satisfies a requested map/state/scene value.
Success is `stored-recorded` or `stored-condition-met`; two identical observations
can satisfy a stored condition in a paused game. Neither status asserts an owner
update, native call, mod readiness, gameplay, loading completion or receiver lifetime.

`--plan --game sky1` validates selection and limits without opening a process or
writing output. Execution needs an explicit existing PID; `--creation-filetime`
can require a known creation identity. Unknown builds, stale/replaced processes,
changed image/observed FDKss modules, invalid field schemas and unreadable sources
refuse. FDKss modules may be absent; existing native/query tools retain their
separate attachment requirement.

Each attempt brackets two independent stored reads with fresh process identities.
Clock mode uses one newly verified process handle for the immediate pair, with
constructor/producer/constant checks around both complete copies. This avoids
spanning live frames while repeatedly opening and hashing the image. Exact
source-pair equality remains required; neither a shared handle nor matching
copies supplies atomicity or receiver lifetime.
Changing source pairs and the existing readers' transitions become bounded gaps.
Ordinary invalid layouts/read failures remain refused. Limits are2..120 requested
observations,240 total attempts/gaps, .1..60 seconds and .05..5-second intervals.
Deadlines are cooperative; a late final observation cannot pass.
Output must be a new regular file, and receipts are bounded to8MiB.

The file-only report replays schemas, identities, raw float32 distinctions,
conditions/streaks, transition gaps and recorded budgets. Failed/partial receipts
stay failed, and duplicate paths or byte-identical copies cannot inflate coverage.
It emits compact stored identifiers/counts, omitting position components and
diagnostic addresses. Rounded timestamps supply no sub-resolution timing or
polling-cadence proof. Saved consistency is neither authentication nor a fresh read.

Values are owned, non-atomic copies. A source address in a private Sky receipt is
diagnostic, never a retained handle or persistent identity. Rereads/readability
do not prove lifetime, writer exclusion or same-address reuse safety. These tools
do not alter rendering or establish resource/FPS savings.

Fresh Sky1 and Kyoto source/full/component trials passed14 traces containing76
stored observations. Eight traces ran without FDKss loaded. Four separately
owned minimize/restore phases passed94 sampled OS states. Sky1 waited through
startup absence for its expected map and empty battle roster; Kyoto preserved
its own application ID/path representation. Native foreground lifecycle,
restoration, owned exit and protected saves passed separately. These are two
natural build/state scopes; synthetic dispatch tests cover all eight profiles.
Sky1's minimized native-console timeout remains unresolved. Rendering headless
operation and CPU/GPU/FPS savings have not been established.

## Repeatable batches on existing sessions

`memory_state_batch.py` prepares fresh process pins, executes ordered stored checks
and audits the saved batch. It performs no launch, window/input, injection, console
or lifecycle operation. Preparation requires an explicit existing PID and compares
two fresh identities; a changed process/image/observed FDKss module refuses.

```powershell
python tools/memory_state_batch.py prepare --game sky1 --pid 1234 --map-id mp0000 --output fresh-plan.json
python tools/memory_state_batch.py run fresh-plan.json --output new-batch
python tools/memory_state_batch.py report new-batch
```

`prepare --checks-from saved-trace-1.json saved-trace-2.json` reuses only complete
exact-game stored check definitions and their hashes. Old process identities,
addresses and observations are never opened or carried forward as current pins.
Conditions/limits cannot be overridden in this mode. Reprepare for a new process
or changed attachment. `prepare --plan` validates definitions without process
access; `run manifest.json --plan` validates a complete manifest without process
access or output creation. Existing output files/directories refuse, even empty.

A manifest can declare1..8 explicit sessions,1..16 ordered checks each and64
checks total. Each session carries its own exact game/identity and check limits;
the same PID cannot appear twice. `--budget` selects a .1..600-second aggregate
execution budget (default30). A check's timeout is clipped to the remaining
budget. Deadlines are cooperative; slow OS reads/writes may finish after a limit
and cannot promote the completed batch to success.

`prepare --framework-timing` includes the independently proved Daybreak I/II and Horizon
stored clock fields. Reuse with `--checks-from` preserves this selection from
version2 traces and refuses overrides. A session may mix legacy and clock checks;
execution selects the declared fields separately for each check. The batch plan
and result formats remain version1; their child traces retain their own versions.

Execution freezes the validated manifest and writes exclusive linked child traces
plus a final result. It stops on the first failed/interrupted check. The file-only
report requires the complete ordered set, child hashes, exact pinned identities,
conditions/limits, individual stored-trace replay and aggregate recorded budgets;
it rereads child and parent hashes. Partial/failed batches stay failed. Saved
consistency supplies no authentication or fresh process observation, and even a
successful batch cannot establish native progress, API readiness or cleanup.

Fresh Sky1/Kyoto source/full/component batch trials passed14 batches/28 checks/100
stored observations, including8 batches without FDKss loaded. Four owned
minimize/restore phases passed160 sampled OS states. All three clients refused
stale no-module manifests after injection; newly prepared manifests passed.
Normal native foreground lifecycle/restoration, owned exit and protected saves
passed separately. A first Kyoto trial incorrectly requested a saved-field scene
before the harness loaded it; that timed-out batch remains failed. The corrected
fresh trial used startup definitions before injection and field definitions after
normal loading. Saved success never proves that a condition suits another phase.

Optional external clocks now have fresh Daybreak I/II source/full/component
acceptance:14 standalone traces and12 mixed batches/24 checks produced77 stored
observations across38 traces;24 clock traces contain49 clock observations.
Twenty stored traces andsix batches ran without FDKss loaded. Six stale module
plans refused after injection. Two attached saved-field minimized phases passed
87 sampled OS states. Normal native restoration/owned exit
and protected saves passed separately. The native DLL remains unchanged.

The first Daybreak I vanilla-startup minimize attempt ended in a game crash with
no FDKss module loaded. Its cause is unproved; the owned crash process exited and
protected originals/settings were restored. No-FDKss minimized support remains
unaccepted. A later field clock trace timed out on37 exact clock-only pair gaps
when repeated process/image setup spanned live frames; it cleaned normally. The
single-handle pair implementation has separate fresh acceptance. Both failed
receipts remain failed. The tools themselves never issue a window request.

Horizon has fresh acceptance for three no-FDKss foreground traces and three
attached minimized saved-field batches using the separately pinned median and
30-slot history layout. Source, full and tools-component clients each ran a
trace and a batch. Together they recorded 12 stored observations.
The monitored minimized phase passed 25 sampled OS states.
Foreground native comparisons and normal restoration passed separately.

## Kyoto original-frame timing

Kyoto also supports the external `--framework-timing` option on its pinned
build. Its producer lives inside the frame function. The reader verifies the
complete original frame, constructor, main caller and native constants.
It reads the clamped step from the most recently written slot in the 16-entry
ring. Empty or inconsistent populations produce a bounded observation gap.
The other words are the stored scaled step, scaled sequential mean, scale and
history position and population. The current reader requires the original frame
body and refuses a patched frame, including the regular FDKss detour.

Use the same version2 traces and `memory_state_batch.py prepare --checks-from`
workflow. Fresh source, full and tools-component clients passed three standalone
traces and three reused batches with no FDKss module loaded, for
12 stored observations. After attachment, all three
readers refused the patched frame before recording a sample. Normal owned
test cleanup verified native restoration and preserved the save. The external
acceptance covers foreground original-frame reads. An attached runtime can use
the separate [native Kyoto clock copy](framework-timing.md#kyoto-post-frame-timing).
