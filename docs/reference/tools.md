# Console, inspector, SDK and export tools

Use [passive session tests](passive-game-tests.md) for bounded read-only checks
on existing attachments without foreground activation, input or game lifecycle
changes. Offline planning validates profiles and explicit identities before use.
`prepare_passive_game_tests.py` captures fresh pins from the selected existing
game and creates a new passive manifest; it performs no engine query or window
control. Its `--plan` mode does not enumerate or open processes.

`game_process_resources.py` records [CPU time and memory](game-process-resources.md)
from a pinned existing game process. It can collect game-clock and renderer
accounting endpoints during the same measurement. It has offline planning and
saved-report modes and works with or without a loaded FDKss module.

`framework_window_flags.py` plans and reads [pinned Framework window bytes](passive-game-tests.md#external-framework-window-bytes)
from an existing game process, using exact original code and a repeated stored read.

`inspect_renderer_accounting.py` reads one raw renderer accounting qword on
each of the eight pinned builds. Plan offline, then supply the current PID
and creation FILETIME for an existing process. The read checks the executable
extent, original code spans, typed renderer root and table, and observed FDKss
module identity. Save the capture to a new file and replay it offline.

```powershell
python tools/inspect_renderer_accounting.py plan --game horizon
python tools/inspect_renderer_accounting.py record --game horizon --pid $gamePid `
  --creation-filetime $gameCreationFileTime --output captures/horizon-renderer.json
python tools/inspect_renderer_accounting.py report captures/horizon-renderer.json
```

The receipt stores the exact non-atomic little-endian bytes. The report
decodes them as an unsigned 64-bit value. The quantity's units and relation
to GPU memory or completion remain unassigned. The collector uses read-only
process access and needs no Lua mod.

Add `--samples` and optional `--interval-ms` to plan or record a series on
one read handle. Select 2 to 32 samples, with 25 to 1,000 ms minimum spacing
and up to ten seconds of requested waits. The default spacing is 100 ms.
The collector checks the original spans around each copy and requires the
same renderer root throughout the series. The saved report checks every
sample bracket and shows the raw value range and endpoints. Interrupted,
timed-out and refused series retain their sampled prefix for diagnosis.

Add `--qwords 3` to plan or record the three verified adjacent qwords on any
of the eight builds. The reader checks the original copy body and requires
two matching 24-byte reads per sample. The saved report shows the unsigned
values in field order. For a series it shows each field's range and both
endpoint triples. These copies are non-atomic and use receipt versions 3
and 4. Single-qword mode remains the default and versions 1 and 2 still replay.

```powershell
python tools/inspect_renderer_accounting.py plan --game horizon --qwords 3 --samples 4
python tools/inspect_renderer_accounting.py record --game horizon --pid $gamePid `
  --creation-filetime $gameCreationFileTime --qwords 3 --samples 4 --output captures/horizon-renderer-three.json
```

`inspect_renderer_present.py` records the pinned renderer's wrapping 32-bit
counter on all eight supported builds. Each sample requires two matching
four-byte reads plus the same renderer root and primary table, the pinned
Present slot target, and the original code before and after the copy.
The recorder checks process and module identity around the series.
It uses the same sample limits as renderer accounting and defaults to
four samples spaced at least 100 ms apart.

```powershell
python tools/inspect_renderer_present.py plan --game horizon
python tools/inspect_renderer_present.py record --game horizon --pid $gamePid `
  --creation-filetime $gameCreationFileTime --output captures/horizon-present.json
python tools/inspect_renderer_present.py report captures/horizon-present.json
```

The receipt preserves raw little-endian bytes and monotonic sample brackets.
An increase is evidence that the selected CPU-side return path ran. The
report computes adjacent deltas modulo 2³², so a single wrap is represented
correctly. Resets and any full counter rotations between samples cannot be
resolved from the copied values alone. Successful presentation, GPU
completion, and game simulation require separate evidence. A refused,
timed-out, or interrupted series retains its valid prefix. Its report
preserves that status and exits with code 1.

`live_actor_query_report.py` checks saved live-query projections without opening
a game. Optional original-query and parent-run links verify recorded provenance;
failed parents stay diagnostic-only. See [offline audit limits](live-actor-query.md#offline-receipt-audit).

For saved game-test batches, `game_test_summary.py` runs the receipt auditor and
returns bounded coverage/error/cleanup summaries, with failed rows first.
Use `--max-rows 0` for aggregate totals or0..64 for trial details; omitted counts
are explicit and totals cover the whole audited batch. It omits raw evidence
fields and individual Actor names. Add `--timings` for monotonic runner phase
durations from saved receipts. `game_test_report.py` provides detailed
saved evidence. Both operate on historical files, without launching games or
supplying fresh process identity. See [game tests](game-tests.md).

`actor_export_query.py` applies [bounded saved-value predicates](actor-export-query.md)
to owned Actor record, metadata or spatial exports. It validates their envelopes,
keeps unavailable snapshots distinct from zero matches, and emits counts with
optional bounded copied rows. It opens no game process.

`live_actor_query.py` applies the same predicates to [live owned snapshots](live-actor-query.md),
with independent before/API/after projections and advancing owner evidence.
It returns counts/bounded selections in one request per observation without an
export cache. Profile, source-stability and lifetime boundaries remain explicit.

`sky1_title_state.py` copies the active record and TopMenu presence from an
existing process of the pinned Sky 1 build. [Sky 1 title diagnostic](title-phase.md#sky-1-title-diagnostic)

`title_state_trace.py` provides [passive title/application diagnostics](game-tests.md#passive-title-state-diagnosis)
for four separately pinned title controllers, including before injection. It
records absence and transitions without a Lua mod or navigation input. Its
numeric conditions do not approve a menu action or a save load.

For offline archive/table/authoring work, use the
[peer asset workflows](offline-assets.md): bounded PH3/FPAC access and packaging, seven
explicit table profiles/editing, and external model/motion/shader comparisons. These do not require
a game session and have a separate `OfflinePeerTools` install component.

Most live tools use a fresh game PID and an attached, loaded Lua mod (normally
HelloFDK). They require advancing owner-thread updates. Tool-specific dependencies
are declared in [tools](../../tools); live Windows access and offline parsing
have different requirements.

`verify_framework_restoration.py` records and verifies the complete original
frame body on the six pinned non-Sky core bridges. Supply a fresh JSON identity
with `pid`, `creation_filetime`, executable `path`/`sha256` and `image_base`:

```powershell
python tools/verify_framework_restoration.py identity.json frame-baseline.json
# After detach, with the same process identity:
python tools/verify_framework_restoration.py identity.json frame-baseline.json --verify
```

Record the baseline before attachment. Both operations require the full original
body to match (971 bytes for Proud Nordics, 1,358 for original Nordics); verification also binds the baseline to the process creation,
image base and independently pinned contract. The tool writes a separate
`.verified.json` result and never writes process memory. It verifies the core
frame function only; Actor lifetime, other mod patches and world simulation are
outside its scope. Sky restoration uses its separate inventory tool.

The shared non-Sky runner calls the same verifier in process after the owned
detach. It checks the fresh process and complete original body and records the
same `.verified.json` evidence. Cleanup uses a cooperative read deadline and
rejects late results. Sky keeps its separate restoration path.

```powershell
python tools/console.py <pid> HelloFDK "return fdk.engine.scene.map_id"
python tools/inspector.py <pid>
python tools/export_battle.py <pid> --output battle.json
python tools/export_scene.py <pid> --output scene.json
python tools/export_scripts.py <pid> --output scripts.json
```

Replace PID placeholders. The inspector supports properties, watches, calls
and a manually refreshed Battle tab. Refresh expired references. A failed
battle refresh clears its rows.

## Inspect a saved Actor slot

Use Python 3.13 with Tk on Windows. Make a [direct-slot export](actor-export-query.md#export-and-filter-direct-actor-slots)
from the running game. Keep its mod loaded and the game updating.
For example, if PID 1234 exported record 42, run

```powershell
python tools/inspector.py 1234 --slots captures/slots.json --record 42
```

Omit `--record` to browse. Filter by a fragment of the displayed name
bytes or class, or type `#42` to find just record 42. The table keeps
the original record numbers on every page. Two records can have the
same name and slot in different Scenes. Check the Scene column before
choosing one.

Tab into the table and press Down to select the first visible row.
Press Enter in the table, double-click a row or
choose **Read current slot**. The lower fields show the last checked
copy. Read again to refresh. Changing the selection or filter clears
the copy. A read in progress finishes before the window closes.
The inspector uses the export's mod and leaves game settings alone.
Use only your own trusted exports and mods.

If the slot is empty or no longer matches, the copy stays blank.
If a guard fails or a reply is lost, close the window, check game
state and capture a new export. Always do this after leaving a
Scene, even if you return to the same map. Read about
[the checks and their limits](actor-export-query.md#check-one-record-in-the-windows-inspector).

## Inspect a mod panel

Run the Windows inspector from an installed package with Python 3.13
and Tk. It opens one separate window per provider. To try SceneDisplay,
start in the package root. Enable the example before loading the runtime.

```powershell
New-Item -ItemType File -Path .\bin\Mods\SceneDisplay\enabled.txt
```

[Attach this package](installation.md#attach-and-control) to the
[matching build](installation.md) and wait for the mod to load. Use the
actual process ID and profile. For example, with Sky 1 running as PID 1234,

```powershell
python tools/inspector.py 1234 --panel sky1 --mod SceneDisplay
```

Profiles are `sky1`, `sky2`, `ysx`, `ysxpn`, `daybreak1`, `daybreak2`,
`kyoto` and `horizon`. Use the exact mod folder name. The inspector checks
the process, executable, creation time and loaded module against the
selected profile and the package DLL. Reopen it after a restart.
The panel requires game updates even while its window has focus.
It leaves background-update settings alone.

In a scene with a [stored identifier](current-scene.md), turn on
**Show identifier type**. The example adds `map_id`, `name` or `path`
to the displayed value and saves the preference under the mod's Data
directory. A missing or refused sample disables the setting. After
a storage error the example reads back the preference on a later
sample without repeating the write. It leaves the scene and game
saves alone.

Use the mouse or Tab and Space inside the panel. Scroll longer panels
with the wheel or scrollbar. Tab brings a focused setting into view.
Only a visible, focused button can request a change. There is no global
key or game input hook.
To check another mod, open a second window with its own `--mod` argument.
To check loading without input, add `--smoke-test`. This prints a single
JSON snapshot in a hidden window. Check `snapshot.available` separately.

**Refresh** reads a new view. Auto-refresh requests a copy every 2.5
seconds after the previous request finishes. A changed publication,
successful reload or competing edit expires old controls. The inspector
reads back the current display after a confirmed reply. If the mod
declines a change, check its prerequisites.

If the reply is lost, the inspector pauses auto-refresh and removes the
controls. Check the provider and [console error](#console-transfer-timeouts).
Use **Refresh** when game updates resume. A successful read retires the
previous request's ticket on the owner thread. Changes stay disabled
until the same mod instance shows the setting in an available panel.
Compare the current value and any saved preference before deciding
whether to change it. A read shows the current value, even if another
client has changed it since your request. If the mod has been replaced,
check its saved state and log before reopening the inspector. The
inspector never repeats a change for you.

Closing a window leaves the mod running. To disable the example, remove
its `enabled.txt` marker and use the documented
[reload procedure](installation.md#attach-and-control) or start a new
session. Verify unload in the log. Other mods keep their own settings.
To author a panel, see [Publish status and settings](lua-api.md#publish-status-and-settings).

## Console transfer timeouts

Console `--timeout` uses seconds. The Python
`execute` function takes milliseconds. The limit applies separately to
pipe availability and each pending transfer. For example, to query the
build from a loaded mod with a one-second limit per wait, run

```powershell
python tools/console.py <pid> HelloFDK "return fdk.call('game.build_sha256')" --timeout 1
```

If a transfer wait expires, the console names the step.

- **Request write** — the client was sending Lua to the game.
- **Reply read** — the request was sent. The game may still be processing it.
- **Acknowledgment write** — the client read a reply but could not confirm
  receipt. This alone tells you nothing about whether the Lua succeeded.

Python raises `TimeoutError` for an expired wait. A failed Windows wait
raises `OSError` with the original `winerror`. Both expose `phase`,
`wait_result` and `timeout_ms` on the exception. A connection error
occurs before these phases. The inspector and CLI use the same client.
The timeout message has changed. Python callers should inspect the
exception fields instead of matching the old update-thread warning.

Canceling pending pipe I/O cannot undo a queued game command. Check the
game state or the operation's completion record before repeating a write.
The console never resends it automatically.

## SDK and export tools

`dump_sdk.py` parses a supported original executable and generates metadata,
verified C++ prefixes and Lua annotations. See its `--help` for arguments.
Verified property/signature declarations are distinguished from raw RTTI/vtable
candidates. RTTI describes classes/inheritance, not arbitrary reflected fields;
unknown signatures must not be used as callable contracts.

`dump_sdk.py <original executable> --metadata-only --output <new directory>`
supports all eight pinned profiles. It reuses the existing RTTI recovery and
exports classes/inheritance/vtable candidates with empty verified native
property/signature collections. It emits no C++ layouts or Lua engine declarations.
Full native layout SDK mode remains bounded to the two Sky builds. Existing
exports are preserved; metadata-only requires a new output directory. Neither
mode establishes a current object's lifetime or safe native invocation.

`--copied-api-only` exports a [bundle of shared Lua runtime and copied-value
API declarations](copied-api-sdk.md). It uses the pinned build to select
engine annotations and emits them with the operation catalog, without
running RTTI recovery. Sky profiles receive the shared runtime here and use the
full SDK for engine declarations. The copied-value catalog has empty native
property, method and call collections. It requires a new directory and cannot
be combined with `--metadata-only`.

Use `--value-calls-only` with Horizon, either Nordics or either Daybreak executable to export
the verified quaternion-vector Lua signature. The exporter checks the complete
original routine before writing the declaration and its machine-readable
contract. [Native value-call export](copied-api-sdk.md#export-a-native-call-on-owned-values)

`discover_engine_getters.py` describes exact leaf instruction effects in an RTTI
family without assuming Sky's virtual slots or member offsets. For example:

```powershell
python tools/discover_engine_getters.py '<game directory>/ysx.exe' --output getters.json
python tools/compare_engine.py --build 'sky1=<game directory>/sora_1st.exe' --build 'ysx=<game directory>/ysx.exe' --output comparison
```

The comparison tool writes original hashes, RTTI, per-build getter/thread-predicate
descriptions and class/build matrices. `--base-class` selects another getter RTTI
inheritance family; thread predicates use the Application family.
These offline tools do not establish field types/extents, receiver lifetime or
thread ownership, and do not enable additional runtime adapters.

`trace_engine_references.py` finds selected RIP-relative scalar/vector reads, writes,
comparisons and address calculations referring to supplied mapped-image RVAs:

```powershell
python tools/trace_engine_references.py '<game directory>/ysx.exe' --target 0xa86988 --target 0xd0bb90 --target 0xd0b658 --output references.json
```

Candidates must match a decoded instruction in a complete entry-reachable unwind
family. Output preserves the complete original body, exact instruction bytes,
operand width and read/write/address effect. Targets can describe tables or data;
an instruction's width does not establish the complete stored type or pointee
extent. The selected instruction vocabulary is bounded and does not provide all
reference coverage or runtime profile approval.
Legacy SSE moves include 4/8/16-byte effects; VEX/EVEX forms remain outside the
vocabulary. A vector store can cover multiple pointer members. Exact target
matching alone does not find every overlapping store or receiver alias.
Use `--watch RVA:BYTES` to include selected-form references that overlap a byte
range, including stores starting before it. Targets and ranges may be combined;
neither option traces aliases stored in or loaded from memory.
Selected memory OR/AND immediates and XCHG produce `operation="read_write"`;
`locked` distinguishes an explicit LOCK prefix and `atomic_memory_exchange`
records implicit memory-XCHG atomicity. These describe instruction effects,
without proving any scheduling or lifetime contract.

`trace_engine_members.py` inventories encoded positive disp32 memory members
through complete original function walks. For the pinned PN phase fields:

```powershell
python tools/trace_engine_members.py '<game directory>/ysx_pn.exe' --member 0xfba30 --member 0xfba34 --member 0xfba38 --output member-effects.json
```

It checks actual decoded operands and displacement bytes, rejects matching
immediates/skipped instructions/incomplete walks, and reports vector widths,
read/write/address-taking, LOCK and implicit XCHG separately. It derives access
from the destination operand for common legacy, VEX and EVEX vector copy moves to account
for incorrect Capstone access flags on their stores. A displacement
does not prove a receiver or field schema. Arithmetic aliases and other encoding
forms remain outside coverage. Dependencies are the same pinned PE/Capstone set
used by the other engine evidence tools.

For low offsets, select exact primary entries with `--entry 0xRVA`, or registered
primary starts with `--entry-range 0xSTART:0xEND`. Selection enables decoded
nonnegative memory displacements, including disp8 and implicit zero. It accepts
1..64 entries, a range up to1MiB, bodies up to1MiB each and8MiB total. Complete
chained families are inspected; the range endpoint never truncates a body.
The whole-image mode retains its existing positive disp32-only bounds.

`--watch MEMBER:BYTES` includes decoded operands whose byte ranges overlap the
requested window. In a selected entry, for example, a 16-byte store that
starts at `0x30` overlaps `--watch 0x38:4`. `LEA` matches the computed
displacement itself. Combine `--watch` with `--member` to retain exact matches
in the same report. Each overlapping site lists its matching windows and
keeps its original base, index, width and operation. The command is also
available in the `EngineDiagnostics` install component.

Without an entry selection, a watch discovers encoded positive disp32 starts
that could overlap the window and checks the actual operand widths in each
complete candidate family. The watch must start at offset 128 or higher. This
mode checks decoded widths through 64 bytes and scans up to 256 distinct
displacements across all watches and exact members. The result records the
scan width and displacement count in `watch_discovery`, and preserves rejected
raw candidates. Displacements below 128, shorter encodings, pointer aliases,
and callee or exceptional effects are outside this discovery scope.

```powershell
python tools/trace_engine_members.py '<game directory>/ysx_pn.exe' --watch 0x5120:16 --output context-widths.json
```

For large objects, set `--max-member-offset` to a ceiling from `0x100000`
through `0x1000000`. This applies to exact members and range watches in
selected or whole-image scans. The default ceiling is `0x100000`.
The command retains its original body, width and displacement budgets.
The compact report retains the requested raised ceiling.

```powershell
python tools/trace_engine_members.py '<game directory>/kai.exe' --member 0x2bf3a8 --max-member-offset 0x300000 --output horizon-counter-members.json
```

Use `--rtti-class` with an exact decorated class name to select candidates from
its primary vtable. Repeat `--vtable-slot` to choose particular recovered slots.
The tool checks each pointer word against the original executable, keeps all
selected slots in the report and scans shared bodies once. Up to 64 slots can
be selected. Entries without complete registered function walks remain explicit
rejections. The compact summary retains the recorded slot-to-entry mapping.
The mapping identifies code candidates and leaves receiver flow and table
extent to separate checks.

```powershell
python tools/trace_engine_members.py '<game directory>/kyoto_xanadu.exe' --rtti-class '.?AVRenderDeviceDX11@fdk@@' --vtable-slot 9 --watch 0x90:4 --output renderer-members.json
```

Use `--vtable-rva RVA` with the exact class to select a particular recovered
table, including a secondary table. This selection rechecks the table's
Complete Object Locator pointer, original class identity and selected slot
words. The compact summary preserves the locator bytes, recorded subobject
offset, constructor displacement and slot-to-entry mapping. Trace any receiver
adjustment before interpreting a body member offset. An unregistered adjustor
entry remains a rejected body with its slot still recorded.

```powershell
python tools/trace_engine_members.py '<game directory>/kyoto_xanadu.exe' --rtti-class '.?AVTextureDX11@fdk@@' --vtable-rva 0xa3f398 --vtable-slot 0 --watch 0x8:8 --output texture-secondary.json
```

Add `--follow-fixed-adjustors` to the explicit secondary selection to include
a registered body reached by a matching fixed adjustment. The route requires
an unregistered nine-byte `SUB RCX, imm8` and direct `JMP rel32` sequence,
with the positive immediate equal to the locator offset and zero constructor
displacement. The original slot entry and followed target both remain in the
body accounting. The summary checks the original bytes, adjustment and branch
target. Body walking still determines whether the target can supply candidate
member effects. Use independent receiver and lifetime evidence before exposing
an operation through the runtime.

Selected reports retain rejected/incomplete entries and explicit unmatched
entries. The evidence summarizer carries full source entry accounting through
row filters. Stack/indexed accesses also match: RBP need not be a stack pointer.
Neither a match nor an unmatched entry proves a receiver, all writers, callee
effects, exception behavior or lifetime. Follow the selected full bodies and
callers before turning a displacement into a public layout.

`trace_engine_ownership.py` tracks bounded address alternatives through complete
original function walks, reports watched byte-range reads/writes, and records
addresses passed to callees or stored in memory. It requires the dependencies in
`tools/caller-discovery-requirements.txt`. For the pinned Proud Nordics build:

```powershell
python tools/trace_engine_ownership.py '<game directory>/ysx_pn.exe' --entry 0x21f980 --entry 0x224260 --entry 0x21eff0 --receiver 0x21f980:0xd2a4f0 --receiver 0x224260:0xd2a4f0 --watch 0xd2a970:8 --watch 0xd2a978:8 --output scene-aliases.json
```

`--receiver ENTRY:RVA` is an explicit conditional receiver hypothesis, requiring
independent caller/receiver proof. Register aliases join at branches; volatile
registers are discarded after calls, partial writes invalidate addresses, and
unmodeled index ranges/alternative overflow are reported. Stack reloads, pointer
chasing, exceptional paths and callee effects remain unmodeled. Missing effects
cannot establish absence of writers. Output always refuses lifetime/profile
approval; no game process is accessed and no engine pointers are exposed.

Use `--root-slot RVA` with `--root-watch OFFSET:BYTES` to track values loaded
from one original global qword into selected complete bodies. Supply the exact
executable SHA-256. The slot must be aligned in readable non-executable image
data. Root-relative effects record the original load, member offsets, access
widths and ambiguous paths. Argument, store and return records show where
aliases leave the modeled registers. A regular `--watch` can also show accesses
to the image slot itself.

```powershell
python tools/trace_engine_ownership.py '<game directory>/ysx_pn.exe' --sha256 $knownBuildSha256 `
  --entry 0x21f980 --entry 0x8282d0 --root-slot 0xe26958 --root-watch 0x98:8 --output audio-aliases.json
```

The root is a symbolic origin for exact RIP-relative qword loads. Same-address
reuse, additional pointer dereferences, stack reloads and callee effects need
independent evidence.

Use `--discover-root-readers` in place of `--entry` to select readers from
the original RIP-reference scan. It rechecks a decoded qword load in each
complete selected function and retains the other scoped references and
rejected candidates. Use `--entry-range START:END` to limit the primary
entry addresses, with an exclusive end. Narrow the range when more than
64 complete readers match. The scan reports its supported reference forms
and the count of candidates outside a selected range.

Pair a receiver hypothesis with `--index ENTRY:edx:0,1,2,3` to replay bounded
indexed operands. The supported argument registers are `edx`, `r8d` and `r9d`,
each with up to eight distinct unsigned 32-bit values. An initial value describes
the low word. A modeled 32-bit register move supplies the zero-extended value
used by a 64-bit indexed operand or bounded immediate multiplication. The
report keeps scalar hypotheses separate from pointer addresses. Other dataflow,
unknown branches and alternative overflow remain visible. The tool is packaged
in EngineDiagnostics.

Use `--leaf-call CALL:ENTRY` with a selected caller to project a small original
leaf's memory moves through its exact direct call. The tool validates the
entry-reachable call and bounded straight-line leaf through the first plain
return. Projected memory operands use unindexed, 64-bit RCX-relative addressing
and the caller's recorded receiver alternatives. Supported leaves preserve RCX
and the nonvolatile general-purpose registers. The report records original
operand width, immediate bits where present, and the effective watched offsets.
An unknown receiver remains visible with an empty effect list. Indirect calls,
registered function bodies and other leaf memory forms refuse this selection.

`trace_engine_calls.py` traces direct rel32 calls and tail jumps to selected RVA
candidates using entry-reachable instructions in contiguous x64 unwind families:

```powershell
python tools/trace_engine_calls.py '<game directory>/ysx_pn.exe' --target 0x742f40 --target 0x750350 --output calls.json
```

It records original hashes, caller walk ranges and edges, and rejected raw
matches. Indirect branches, separated unwind families and undecodable walks remain
rejected. Calls are assumed to return; exceptional control flow and indirect
dispatch are outside this trace. A caller edge supplies no receiver type, native
signature or thread/ownership contract.
`--entry RVA` additionally preserves a selected complete function body, decoded
entry-reachable instructions and static edges. It requires the exact primary
entry of a contiguous unwind family; middle entries and separated ranges are
reported as rejected. Incomplete walks remain explicit even for selected bodies.
With exactly one `--entry`, `--barrier BEFORE:AFTER` checks whether static paths
from a decoded instruction cross another instruction before exiting. Bypass exits
and possible cycles remain explicit. This proves instruction ordering under the
static walk's assumptions; it does not prove that a wait call succeeds or that
runtime objects are synchronized.

```powershell
python tools/trace_engine_calls.py '<game directory>/ysx_pn.exe' --entry 0x761520 --barrier 0x76176f:0x761899 --output frame-order.json
```

Use `--import-iat RVA` with `--sha256 SHA256` to trace calls through selected
normal PE import address table slots. The tool requires the exact AMD64
executable hash, resolves each slot to its DLL and symbol or ordinal, and
accepts only unprefixed RIP-relative `FF 15` calls on complete static walks.
The report retains raw candidates and rejected families. Use `--entry` to
include selected bodies and `summarize_engine_evidence.py` to inspect the
recorded slots and call sites. Delay imports, register-indirect calls and
jump thunks are outside this selection. Runtime import targets and outcomes
require separate evidence.

```powershell
python tools/trace_engine_calls.py $exe --sha256 $sha256 --import-iat $slotRva --output import-calls.json
```

Use `--import-thunk RVA` with the same executable hash to inspect an explicit
RIP-relative `FF 25` import jump. The tool accounts for an optional REX prefix,
checks the decoded length and normal IAT slot, and reports incoming rel32 calls
or jumps from complete unwind-family walks. An entry with zero incoming sites
remains visible. The compact reader checks the recorded jump and incoming
displacements and counts. A successful match supplies an original instruction
and its recorded callers. Function boundaries and runtime dispatch require
separate evidence.

```powershell
python tools/trace_engine_calls.py $exe --sha256 $sha256 --import-thunk $jumpRva --output import-thunks.json
```

With one `--entry` and an executable pin, `--switch-case SELECTOR:VALUE`
projects a selected unsigned EDX value through a supported AMD64 switch.
It checks the decoded index normalization, unsigned guard, image-base LEA,
and indirect jump. The supported forms use a LEA with a byte remap or a
`dec edx` with a directly indexed dword table. In-range selections read
the original table cells in readable PE sections. Out-of-range selections
follow the decoded default. The ordinary walk retains unresolved edges.
Each projection fixes the selected block's guard and destination. Other
control flow and preselector input feasibility require separate evidence.

```powershell
python tools/trace_engine_calls.py $exe --sha256 $sha256 --entry 0x6e5ad0 --switch-case 0x6e5b22:5 --output window-size-case.json
```

This example describes the pinned Kyoto window callback. Use original
selector and body evidence for other builds. The compact reader includes
the selected destination, table cells and projected walk status. A direct
dword report identifies its table as `direct_dword`.

Add `--with-switch-table-data` to check up to 4,096 remap bytes and their
referenced dwords, or up to 4,096 directly indexed dwords. The trace retains
those original bytes and checks that each target decodes within the selected
function. The projection records an unresolved path if it reaches the data
or cannot decode an instruction before its boundary. The ordinary walk is
preserved. The compact reader checks the table structure, compares table
bytes that overlap the saved function body and reports the bounds.

Use `--stop-call CALL:ENTRY` with a switch selection when an exact rel32
call reaches a separately registered original wrapper. The wrapper must
follow a bounded straight-line walk through ordinary instructions and calls
to `INT3` or `UD2`. The projected walk stops at the checked call and the
report records its original wrapper bytes. The saved summary checks that
the projected edges do not continue after the call. This model covers
ordinary static paths. Exception, unwind and trap-handler paths require
separate evidence.

`discover_engine_threads.py` discovers exact current-thread ID comparisons through
the Application inheritance family, without fixed virtual slots. It validates
original pointer words, complete bodies, branch targets, dependency sections and
the named `GetCurrentThreadId` import. For example:

```powershell
python tools/discover_engine_threads.py '<game directory>/kuro.exe' --output threads.json
```

The descriptions record a direct global comparison or a global/indirect-member
comparison. They establish no safe Actor owner, scheduling or callable profile.

`discover_actor_types.py` also reports `cleanup_helpers`: complete resource-release
loop bodies with bounded member operands. This recognizes the observed instruction
algorithm across Sky, both Ys builds and both Daybreak builds while preserving
their different layouts. These effect-only matches do not establish receiver
types, function entry boundaries or lifetime coverage. Its existing RTTI-backed
Sky destructor dependency keeps the stricter, exact Sky helper guard.

Consult [asset tools and upstream resources](asset-tools.md) before adding archive,
table, model or compression tooling. Installed P3A tools and external authoring
resources complement the tools below; their presence does not imply FDKss runtime
support for those asset operations.

`freeze_engine_evidence.py` preserves selected complete primary-entry AMD64
function families from an explicitly SHA-256-pinned executable, optional original
pointer words and import names. It cross-checks entry walks against a separate
linear Capstone pass; both use the same decoder library. Interior/unregistered,
incomplete or conflicting decodes are refused. Existing outputs require a backup
and `--replace`. Pointer words remain raw, with no inferred type/table schema or
runtime ownership acceptance. Use `--help` for entry/word/output arguments.

For unregistered straight-line data code, `--leaf-call CALL_RVA:ENTRY_RVA`
requires a direct call in a selected complete entry-reachable family;
`--leaf-word WORD_RVA:ENTRY_RVA` checks an exact original preferred-VA pointer.
These separate leaf sequences stop at the first plain RET within 512 bytes
and 64 instructions. The freezer accepts immediate additions to 32-bit or 64-bit
registers other than the stack pointer. Calls, branches, unsupported data
instructions, stack-pointer changes and overlap with registered code refuse.
The report preserves original
anchor/body bytes and hashes without treating the sequence as a registered
function family, RTTI type, callable ABI or lifetime contract. The summarizer
checks its contiguous instruction decoding and anchor/body consistency; it
never turns that record into complete-family evidence.

Add `--leaf-data` to capture the selected leaves' supported scalar/vector RIP
move-read spans directly from the pinned original image. Up to64 references
retain their exact instruction origin, width, data bytes and hash. Each span
must fit one PE-declared readable, nonwritable, nonexecutable section; writes,
unsupported RIP effects, ambiguous/crossing sections and mismatched source bytes
refuse. LEA/address-only operands and scalar-immediate initialization produce no
data read. Other addressing modes and complete dependency semantics remain
outside this operation. Ordinary `--word` capture is unchanged.

The saved summarizer rederives each recorded RIP target/width and checks complete
read coverage, section claims and byte hashes before filtering. Its `leaf_data`
section gives source/matched/omitted counts and bounded RVA/size/hash records,
without printing data bytes. Entry filters select whole leaf records; instruction
radius controls instruction context. These are saved consistency checks; PE
flags do not prove current runtime protection, constancy, type, ABI or lifetime.

`summarize_engine_evidence.py REPORT.json` produces a compact, game-independent
summary of version1 call/reference/member tracer or frozen-function reports.
It verifies supplied body size/hash and instruction bytes, preserving incomplete
walks, unresolved paths and rejected entries. Caller walks without body bytes
are explicitly marked `walk-only` and supply no computed body pin. Empty search
results remain empty evidence, never proof that an engine capability is absent.

Use `--entry 0xPRIMARY --calls` for selected call instructions, or
`--around 0xSITE --radius 32` for a bounded instruction neighborhood. Optional
`--entry-range 0xSTART:0xEND` selects primary entries in an exclusive range for
large member/reference inventories. Input is bounded to128MiB/4096 rows; at most
64 selected rows are emitted with explicit matched/truncation counts. Selected
member/reference site bytes are checked against their supplied function bodies.
`--site-context --radius 32` includes bounded neighborhoods of those selected sites.
`--disassemble` uses the pinned Capstone dependency; this uses the same decoder
library as the original tracers. `--output NEW_PRIVATE.json` refuses overwriting
an existing file. Source report hashes and explicit truncation/count fields keep
the compact output linked to its full private evidence. The tool checks the
supplied report's consistency; it does not reread the game executable, recover
missing leaf boundaries or approve an ABI, ownership contract or runtime profile.

`validate_scene_names.py '<pinned Horizon executable>' --fixture
'<private frozen scene originals.json>' --output NEW_PRIVATE.json` executes the
831-byte original Horizon name-copy helper in isolated Unicorn memory. Install
the pinned `model-verification-requirements.txt` dependencies. It checks 143
deterministic bounded name cases against the independent Python normalizer;
strnlen/strncpy and the normal security-cookie return are explicitly modeled.
Execution is limited to 20,000 instructions/one second per case, pinned code and
bounded private buffers. It never attaches to a game, executes original CRT code
or establishes scene-loader/receiver acceptance. Original evidence is opt-in and
is not distributed; the report distinguishes this check from fresh live tests.

Optional `--thunk RVA` preserves an explicitly pointer/capture-anchored forwarding
sequence through its first direct tail jump, within 32 executable bytes. It handles
selected leaf callbacks lacking unwind records without inventing a registered
function boundary. Conditional/indirect jumps, calls, returns, interrupts,
non-executable targets and unterminated sequences are refused. The original entry
anchor and receiver/ABI/lifetime proof remain separate requirements.

`inspect_job_manager.py IDENTITY.json --output NEW_REPORT.json` performs a
fingerprinted read-only global-manager diagnostic for the eight pinned builds.
Run `inspect_job_manager.py --plan GAME` to check the exact profile and scalar
members offline. Horizon selects its `+0xd0` worker mask and `0x190` manager
extent. The other seven profiles select a `+0x90` mask and `0x150` extent.
Identity includes PID, creation FILETIME, executable path/hash and image base;
the tool uses the exact pinned complete worker body from disk and checks it in
the process before and after sampling. It copies only scalar manager members,
rechecks root/table identity and reports a non-atomic sample. The plan reports
the body's byte count and hash. Supply `--fixture` with the named original
worker evidence for an optional cross-check. Output requires a new file outside
the game installation. Unreadable or replaced managers, unknown builds and
altered worker code are refused. Actor access and frame synchronization require
their own evidence.

Use `--samples` to record 2 to 32 scalar observations on the same handle.
`--interval-ms` accepts 25 to 1,000 ms and defaults to 100 ms. The requested
spacing across the series can total up to 10 seconds. Each observation retains
its monotonic read bracket and raw values. The recorder checks the original
worker around each sample and rechecks the process and observed attachment at
the end. Changes to the manager, worker or attachment produce a partial receipt.

```powershell
python tools/inspect_job_manager.py --plan horizon --samples 8 --interval-ms 125
python tools/inspect_job_manager.py identity.json --samples 8 --interval-ms 125 --output new-job-series.json
python tools/inspect_job_manager.py --report new-job-series.json
```

The report validates the saved identity, field widths, sample count and timing
and recomputes the observed pending-group range. Samples can change between
reads. A sampled zero group count gives no continuous idle or ownership evidence.

Original-byte research fixtures are local and excluded from this source preview.
The freezing tool can reconstruct selected original bodies for independent
checks. Public tests report original-evidence skips and synthetic checks.

`peer_runtime_preflight.py` runs the pinned external sora2looseload verifier on
the assessed Sky2 original file. It checks the checkout/revision/source hashes,
executes in an isolated workspace and records static results without loading a
proxy or claiming native coexistence. See [runtime peers](runtime-peers.md).

`check_checkpoint.py` performs read-only exact plan/index next-step consistency.
Optional version-1 manifests contain `next_step`, `artifacts` (path/SHA-256) and
`test_runs` (kind `ctest`, log path/SHA-256, passed/total counts). It validates
recorded files, including UTF-8/BOM-marked UTF-16 CTest logs, without rewriting
workflow state or replaying tests. `all_recorded_test_runs_passed` distinguishes
a consistent failed-test log from a passing run. Historical hashes/counts never
prove freshness or live/native acceptance.

`pac.py` handles read-only FPAC extraction. `script_sdk.py` inspects compiled script
metadata; `compile_script.py` assembles the supported JSON bytecode format.
Assets overlays affect new file opens, not necessarily already cached resources.
There is no complete original source-language compiler or engine-owned factory API.

`mdl.py` exports supported MDL v4 geometry; `mdl_animation.py` and related tools
support bounded animation analysis/conversion. Static/skinned transforms, isolated
clips and supported packed colors are distinct from native clocks/blending, GPU
skin deformation or exact shader/material reproduction. Invalid/unsupported
assets are refused. See each tool's `--help` and tests for supported options.

The [save-driven Sky2 integration runner](live-integration.md) is an opt-in known-save workflow with independent state assertions, structured results and verified restoration. Its [optional-tool assessment](integration-research.md) separates checksum evidence from research leads.

## Offline authored VM job check

```powershell
python tools/compile_script.py examples/scripts/wait-and-scale.fdk-asm.json --output captures/wait-and-scale.scp
bin/fdkss_vm_instrument captures/wait-and-scale.scp 0 --check-job
```

Use a zero-based function index from the compiled program's SDK metadata.
`--check-job` applies the authored header bounds and the private-job graph
policy to the selected function and its linked calls. It reports the
structural mode (`pure`, `private-wait` or `private-timer-read`) and the
linked function and instruction counts. It reads the input and emits JSON.
Live argument evaluation, the exact game runtime and job completion each
require the separate [runtime checks](lua-api.md#restricted-script-execution).

## Shared autonomous tests

Use [per-game orchestration](game-tests.md) for accepted Sky2 saved-field and
Ys X core-lifecycle scenarios. The eight-game registry keeps planned adapters
separate from executable scenarios and records startup readiness evidence.

All eight now have accepted core scenarios. `--with-diagnostics` validates the
RuntimeDiagnostics mod and runtime-status CLI before/after reload.
`--native-clock <built NativeClock main.dll>` also validates the existing native/
hybrid example's callback thread, advancing clock and exact start/stop counts
through shadow-copy reload. These examples use no Actor ownership or gameplay
writes. Their current-stage eight-game live matrices are distinct from public
synthetic test success.

`runtime_status.py --game <profile> --pid <fresh PID> --mod RuntimeDiagnostics`
collects copied build/capability/update/mod observations from an already loaded
Lua state. It validates the exact executable profile, process creation/module
identity and response contract. `ready` means advancing accepted core callbacks;
it does not infer save-menu readiness or Actor safety. The tool never attaches,
loads a mod, sends UI input or changes gameplay. `--timeout` bounds the request.
Add `--bindings` to list the names and invocation conventions visible to the
selected mod. An optional literal prefix such as `--bindings engine.` narrows
the result. Each row preserves the original name bytes in hex and includes text
when the name is valid UTF-8. An older runtime reports the catalog unavailable.
If the selection exceeds the console reply limit, use a narrower prefix.
Add `--application-state` for a game-specific copied ID on the six independently
supported non-Sky builds. Sky reports the operation unavailable. The autonomous
diagnostics scenario brackets this additional observation with independent
original-memory reads; IDs do not establish gameplay or save-load readiness.
`--application-viewport` additionally reports Kyoto's copied presentation
rectangle before renderer scaling; other profiles report it unavailable.

The existing `inspector.py PID --mod LOADED_MOD` now selects the accepted view
by build. Sky retains object/property/battle/mod/console views. Non-Sky profiles
show a read-only tree of core capabilities, updates, loaded mods, copied state
and supported presentation rectangle, with no object/property/battle controls.
Those observations require unchanged process/module identity around the queries.
On both Nordics builds and Horizon, select **Include selected character pose**
and refresh to read the primary character. The same option is available from
the command line as `runtime_status.py --controlled-character`. The output
includes the stored name bytes in hex, an optional name hash, the Scene count,
translation and XYZW quaternion. An empty selection on a supported attachment
reports `supported=true` and `available=false`.
The non-Sky view does not modify background-update settings; refresh requires
game updates and reports bounded transport failures. `--smoke-test` hides the
window and produces a structured observation, rather than a screenshot assertion.

The standalone host accepts `tick <seconds>` for deterministic synthetic mod
tests, with finite values in 0..60. Plain `tick` retains wall-clock behavior.
An explicit step advances only the standalone runtime's timer clock; it does
not control a game clock or authorize engine operations.

`game_state_trace.py` records bounded independently checked core/state/viewport
observations from an existing attachment on all eight pinned builds. It produces
a compact summary and full private evidence receipt, with explicit non-atomic
gaps and terminal mismatches. `--state-id` waits for per-build numeric equality;
no menu/gameplay labels are inferred. Use `run_game_tests.py --with-state-trace`
for fresh staged tests with the shared cleanup path. See [state recordings](game-tests.md#bounded-state-recordings).

`known_field.py` supplies strict Sky1/Sky2 copied map, player and available-empty
battle comparisons for the shared runner's `--known-field-contract` option. It
pins one isolated save, rereads each native source, binds API observations to the
independent core owner and checks fixed spawn expectations across reload.
Contracts and save bytes stay private; see [field fixtures](game-tests.md#pinned-sky-field-fixtures).

`runtime_status.py --current-scene` and the non-Sky inspector expose the separately
supported stored scene identifiers in both Nordics builds, Kyoto, Horizon and Daybreak I/II. `current_scene.py` independently
checks copied native storage for the shared runner's `--with-current-scene`
acceptance. See [copy semantics and limits](current-scene.md).

`game_state_trace.py --current-scene` records the same independently checked field
on an existing attachment. `--scene-identifier <exact stored value>` waits for
consecutive progressing matches and can combine with a numeric `--state-id`.
The profile determines path/name representation; no gameplay label is inferred.
Unsupported profiles refuse before queries, and legacy recordings retain their
original receipt shape when this feature is not requested.

`runtime_status.py --application-timing` adds the separately supported Nordics
application counter/step/reported-FPS tuple. `application_timing.py` supplies the
bounded independent sampler used by shared `--with-application-timing` tests.
See [timing semantics and sampling gaps](application-timing.md).

`runtime_status.py --scene-inventory` includes copied Scene class counts on the
six separately supported non-Sky profiles.
`scene_inventory.py` and its pinned data profiles supply independent bounded
reference reads. Shared `--with-scene-inventory` checks six advancing native/API
packets across startup/reload; see [scope and limits](scene-inventory.md).

`export_scene_actors.py` writes one existing Nordics owned Actor-record copy to
JSON through bounded console pages. It preserves the16KiB text limit, validates
the assembled records and confirms cleanup of its temporary key/token. A failed
receipt can be reconciled without taking another native snapshot. See
[owned-record export](scene-actors.md) for its exact profile and lifecycle limits.

`export_scene_actor_metadata.py` exports separately pinned string slots, optional
hashes and raw flags on all six non-Sky profiles. Use
`actor_export_summary.py <artifact> --max-rows 8` to validate and inspect a saved
CLI export without raw stored strings. `--compare <second-artifact>` compares
multisets of copied values with explicit omissions, without pairing instances.
These are historical file checks; see [summary limits](actor-export-summary.md).

`runtime_status.py --scene-actor-spatial` and `export_scene_actor_spatial.py`
provide separately pinned Nordics, Daybreak I/II and Horizon translation/quaternion copies through bounded
pages. The independent reader and shared runner compare float32 bits, including
signed zero; saved matrix summaries omit individual components. See
[spatial copy scope](scene-actor-spatial.md).
The saved-export summarizer also accepts these CLI artifacts, with bounded class
and distinct/duplicate component counts and exact float-bit multiset comparisons.

Use [external stored-state traces](memory-state-trace.md) when no FDKss attachment
is present or owner-thread queries cannot answer. The recorder opens only an
explicit existing PID and performs no input/window/native call; the file-only
report replays its bounded stored observations. Stored success never establishes
owner advancement or native API acceptance.

`runtime_status.py --framework-timing` requests separately pinned Daybreak I/II or Horizon stored
step/scale/history tuple. The inspector adds it only for an advertising current
attachment. `framework_timing.py` supplies bounded independent sampling, and
shared `--with-framework-timing` tests preserve startup/reload packets and
separate owner progress. See [Framework timing](framework-timing.md).

`minidump_summary.py` reads a saved Windows minidump and reports its hash,
exception metadata, fault module offset and recorded FDKss module entries. See
the [saved crash metadata guide](minidump-summary.md) for scope and usage.
