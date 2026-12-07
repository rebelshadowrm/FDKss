---
name: fdk-test-results
description: Process saved FDKss game-test receipts into checked coverage and cleanup summaries. Use after a game matrix or at handoff; this audits historical evidence and does not replace live tests.
---

# Process game test results

Start with `tools/game_test_summary.py <matrix-output>/matrix.json --require-traces`
for bounded output. It runs the same auditor, shows failed rows first and keeps
totals for all trials. `--max-rows 0` shows aggregate coverage;0..64 rows may be
selected and omitted counts are explicit. Raw evidence fields and individual
Actor names stay in the saved receipts; diagnostic messages are bounded.
No summary pass supplies fresh process identity or new capability acceptance.

For coverage across games, use `tools/game_test_coverage.py --owned MATRIX
--passive BATCH --stored TRACE`. Each input is optional and repeatable with at
least one saved file selected. `--require owned-core` or another named view
shows the games missing that evidence. Preserve the reported audit failures.
Add `--timing-coverage` to see the pinned clock kind and audited evidence
methods. Use `--require-timing VIEW` for those six clock profiles. The external
views describe stored reads, while runtime views require independent copies.
Save a repeatable selection with `--save-manifest FILE` and rerun it with
`--manifest FILE`. Keep the private manifest with the root and linked receipts.
Add `--job-manager FILE` for each saved scalar series you want to audit.
Require `job-manager-series` only for a selected eight-game sampling matrix.
Keep those sample counts separate from owned, passive and stored-state evidence.
Add `--resources FILE` for a saved resource capture. Require
`process-resources`, `process-resources-window`, `process-resources-clock`
or `process-resources-renderer`
for the corresponding all-eight scope. The resource audit checks the raw
counter, window, clock and renderer brackets. Use the original comparison tool
to evaluate window conditions or review a pair's clock and renderer values.
Add `--renderer-accounting FILE` for a snapshot or a complete timed series.
Use the corresponding all-eight requirement, `renderer-accounting-snapshot`
or `renderer-accounting-series`. Preserve failed and partial renderer receipts
as diagnostics. Coverage lists counts and keeps the raw values in the receipts.
See [saved coverage](../../docs/reference/game-tests.md#review-saved-coverage-across-games).

For a standalone Sky2 stored-title receipt, run `tools/sky2_title_state.py report FILE`.
Keep the archived parent and launch/cleanup evidence when it came from an owned
trial. An enabled-condition pass requires the exact numeric phase, flags,
selection and advancing third word. Command meanings, input and save-route
validation require separate evidence.
The same report audits version 2 with explicit Continue confirmation selection.
It verifies the typed dialog's recorded numeric condition and phase-18 history.
For an owned case declaring `with-sky2-title-state`, the matrix report also
checks the archived option, linked receipt hash, ordering before core attachment
and exact startup process identity.

Add `--timings --max-rows 0` to measure runner overhead from saved phase
durations. Match comparable games, scenarios and options when choosing an
optimization. Use sample counts and the recorded min/median/max before
proposing a new deadline. Failed runner phases and audit failures stay visible
in distinct groups. Missing legacy timings are unavailable. The total spans
runner preflight through cleanup and excludes matrix-level work.

When a failed trial leaves a saved Windows minidump, run
`tools/minidump_summary.py <dump>` and retain its hash, recorded exception and
module offset with the failed receipt. A missing module list differs from zero
recorded FDKss entries. Use the separate recovery record for cleanup status and
keep the dump private. See [saved crash metadata](../../docs/reference/minidump-summary.md).

For a saved successful `export_scene_actors.py` or
`export_scene_actor_metadata.py` or `export_scene_actor_spatial.py` CLI artifact, use
`tools/actor_export_summary.py FILE --max-rows 8` before reading its raw JSON.
It checks the exact field profile, copied schema, recorded identity, transfer
counts and deleted-cache receipt, then emits bounded class/flag/slot statistics.
Spatial summaries emit class counts and distinct/duplicate component counts,
with float32 bits and signed zero preserved; no individual components are printed.
`--max-rows 0..32` keeps omitted counts explicit; raw strings and individual
hashes stay private. `--compare SECOND` compares duplicate-preserving multisets
of values on the same game/build/export kind, not Actor instances or identity.
An absent source differs from an available empty Scene. Failure/cleanup-only,
unresolved, malformed and oversized exports refuse. Saved consistency does not
authenticate a receipt or replace fresh independent before/API/after evidence.
See [export summary limits](../../docs/reference/actor-export-summary.md).

Prefer `tools/game_test_report.py <matrix-output>/matrix.json --require-traces`
when detailed saved evidence is needed. It follows recorded trials, checks native stage hashes,
and audits version2 selected-input archives, case links, staged mod bytes and
expected scene/journal evidence. Legacy matrices explicitly lack selected-input
provenance; do not infer it from their native hashes. Keep the whole private
output tree, including `input-snapshot`, stages and generation probe sources.

To compare the recorded inputs of two matrices, run
`tools/game_test_inputs.py BEFORE/matrix.json AFTER/matrix.json --max-rows 12`.
It verifies the archives and identifies changed, added and removed copied files
by logical name. Read native and Python pin changes alongside the file totals.
Use the original trial audits for coverage, cleanup and failure conclusions.

Declared `native_clock` cases require the archived example DLL and Lua script,
matching staged copies, positive frame/elapsed samples tied to each of the two
core owner generations, and confirmed NativeClock stops. Older standalone
NativeClock runs preserve their original evidence scope.

Declared Sky known-field cases require the copied contract, matching fixture
inventory and four independently recomputed comparisons across reload. Owner
and progress must follow the separately checked core samples, with available
empty battle evidence. Missing packets, swapped contracts and incomplete save
restoration fail. Archived contract bytes may use different JSON formatting
from the canonical run copy; both hashes and parsed semantic equality matter.

Declared `with-current-scene` cases require two independent copies at startup
and before/after reload, advancing owner updates, matching observer output and
observer cleanup. Known-save scene cases also require the fixture identifier.
Missing or inconsistent packets fail; a stored identifier never proves load
success or retained-object lifetime.

Declared `with-scene-inventory`, `with-scene-actors` and
`with-scene-actor-metadata` cases require six paired
independent/API copies with advancing owner progress across reload. Stored
references include pools. Actor names, hashes and traversal order are not
persistent identity; flags remain opaque. Summary duplicate-name counts describe
copied data and establish no object-matching or gameplay predicate.
Metadata packets also require profile-specific hash availability, exact wire
byte/page counts and confirmed task-cache deletion. String slots have no assigned
semantic role. A failed or missing cleanup receipt is not an accepted packet.

Declared `with-scene-actor-spatial` cases require the same six independent/API
packets on their exact two Nordics and Daybreak II field profiles. Preserve float32 bits and
signed zero in source/API/status comparisons. Transfer bytes/pages, token cleanup,
owner progress and archived case declaration remain required. Summaries omit
individual components; coordinate basis, active state and persistent identity
are unassigned. Initial read-only readiness gaps are diagnostic history, not
accepted spatial samples or permission to replay a timed-out export begin.

Cases declaring `with-scene-trace` additionally require linked trace conditions
and independent stored-field copies. The auditor replays owner progress, target
matches and gaps, checks the runner/archived-case target and rejects a missing or
forged streak. Legacy receipts without that declaration retain their original
trace shape; a capability bit alone never proves a scene field was recorded.

Use `tools/game_test_report.py <run-directory> ... --require-traces
--require-games sky1 sky2 ysx ysxpn daybreak1 daybreak2 kyoto horizon` after an
eight-game state-trace matrix. For narrower work, name only the games actually
required. Omit `--require-traces` for older runs that did not request recordings.

The report checks pinned build identity, phase results, hook/save/process cleanup,
generation stops and any linked trace's process/module identity and summary.
It includes receipt hashes. It reads saved files only: consistency is not new
runtime acceptance, and matching logs do not prove pointer lifetime.
Declared native title gates additionally need two fresh advancing observations
at each accepted route phase, matching independent records and exactly two known
inputs. Complete title/scene body-restoration receipts must match the same
process and pre-attachment baseline. Missing additional restoration is a failure;
a restored Framework frame alone does not cover these hooks.

Inspect failed rows first. Missing receipts, incomplete cleanup, failed attempts
and unsupported evidence schemas stay failed; do not silently omit them from a
matrix or overwrite their output directory to make a rerun look successful.
A deliberate fresh retry has its own receipt and explicit disposition of the
earlier failure. Use [state testing](../fdk-state-testing/SKILL.md) for the next
bounded live check. Preserve all original failure evidence privately.

Cases declaring `with-background-trace` need two linked core generations and
complete owned-window minimize/readiness/monitor/restore receipts. Queued status
alone is not completion. Reject pending requests, missing restoration, reused
request IDs, unjoined monitors or samples showing a non-minimized/game-foreground
window. These are recorded50ms OS observations, not continuous desktop history,
freshness, performance or generic background support. Unresolved cleanup must
preserve its process/save protection and stay failed.

Checkpoint accepted capabilities and their per-game limits separately from test
coverage. A core trace does not approve loaded gameplay, menu/save readiness,
Actor/VM support or a new native ABI. Record the exact next uncompleted operation
and rediscover fresh processes when resuming; old receipt identities are history.

`with-passive-checks` additionally requires both executed passive batches and
their preparation/manifest receipts inside those monitored phases. Let the normal
parent/matrix auditor replay the linked batches, compare fresh identity/module/mod,
check definitions/budgets and hashes, and verify any reused source against its
declared archive. A passing subset or missing phase cannot satisfy the case.

Use [owned-export predicates](../../docs/reference/actor-export-query.md) for
repeatable conditions on existing copied values before writing ad-hoc JSON scans.
The query tool validates the complete successful export, exact profile and
cleanup receipt, then applies only supported raw class/byte/hash/flag/component
predicates. It preserves duplicates, whole-byte alignment and float32 bit
comparisons, and keeps unavailable distinct from an available zero count.
Default output omits individual values; optional rows are bounded and copy-local.
Keep artifact/query hashes and distinguish historical condition matches from
fresh independent live acceptance or persistent Actor identity.

For existing `live_actor_query.py` receipts, use
`tools/live_actor_query_report.py FILE --query ORIGINAL_QUERY --parent result.json
--require-clean-parent`. The bounded offline report checks projection bits,
supported predicates, owner/progress, source/query hashes and replayed conditions.
Keep a failed parent diagnostic-only; consistency of one query never repairs its
cleanup. Without explicit query/parent links, report that provenance is unlinked.
Version1 receipts explicitly lack deadline limits; version2 stores limits and
event ordering for replay at recorded timing precision. No report opens a game,
authenticates a capture, reconstructs omitted values or proves fresh acceptance.
See [live query audit limits](../../docs/reference/live-actor-query.md#offline-receipt-audit).

Use `tools/passive_game_report.py BATCH_DIRECTORY [OTHER/result.json ...]` for
saved passive batches. It links exact manifests, canonical query files, per-check
hashes and process/sole-module identities, then replays independent core/state/scene
and query evidence, order, streaks and recorded time allocations. Preserve failed
and partial batches; duplicates are not new captures. Core version1 and query
version1 lack their own limits and must remain labelled accordingly. No game or
original executable is opened, and no owned-launch cleanup follows from passive
success. Keep fresh runtime acceptance separate from this historical consistency.

Keep minimized native-console refusals separate from successful passive cohorts.
The maintained option passed Daybreak I/Kyoto/Sky2, while Sky1 timed out and cleaned.
For a copied Actor mismatch, retain copied_actor_failures and its packet hash;
absence/schema/value/order classification is diagnostic and never promotes the
failed parent. A later clean run does not reconstruct or erase a missing triplet.

External memory-state receipts have a separate format and file-only
`memory_state_report.py`. Their identical stored observations can be valid in a
paused game; never count them as owner advancement or native/API acceptance.
Keep failed/partial and duplicate captures failed, and preserve each game's
map/path/name and state-slot scopes.

Count all external stored observations, including checked startup absence before
a requested map appears; report final condition matches separately. Preserve
no-module and attached cohorts and the OS phase receipts when present. Current
natural scope is Sky1/Kyoto, not all eight builds. A failed preparation attempt
remains failed even when a separately corrected fresh harness passes.

Audit external stored batches with `memory_state_batch.py report`. This is a
separate stored-only format from native passive batches. Complete ordered checks,
freshly prepared recorded pins, child definitions/hashes and recorded aggregate
budgets must replay; the report rereads linked files. Preserve failed/partial
batch directories. Count child stored observations separately from successful
conditions and from native owner progress, which this scope never tests.

Keep expected stale-manifest refusals separate from successful external batches.
Sky1/Kyoto natural batch acceptance contains14 batches/28 checks/100 stored
observations; the first Kyoto startup/field-condition mismatch remains failed.
Rebinding saved definitions to a fresh process cannot make an inappropriate
phase condition valid. Native cleanup belongs to the separate owned parent.

Framework timing receipts require all three maintained phases and separately
advancing owner observations; complete stored tuples cannot establish progress.
Preserve candidate acceptance boundaries: normal-value live passes did not promote
the first DLL once an isolated DAZ conversion counterexample was found. The
corrected integer-widening/Lua-bit-validation candidate has its own fresh evidence.
Keep prior failed consumer/package assumptions diagnostic, with exact cleanup.

Optional external Framework clocks use version2 memory-state child traces and
an explicit true selection in their limits. Replay must reject missing, extra or
wrong-version clock packets. Legacy version1 defaults stay strict. A batch can
mix both modes, but every child must match its complete declared definition;
stored timing does not supply native owner advancement or clock accuracy.

Retain both external clock diagnostics: Daybreak I vanilla startup minimize
crashed without FDKss and required separate protected-save recovery; the first
field attempt timed out with37 clock-only gaps and cleaned normally. Their
receipts remain failed after the revised pair sampler passes fresh trials.
No-FDKss foreground success does not imply no-FDKss minimized acceptance.

For [passive native timing](../../docs/reference/passive-game-tests.md#optional-framework-timing),
require `framework_timing: true` in the core definition and version 2 in its
linked trace. Replay the declared interval and allocation, packet bits,
sampling gaps and advancing owner streak. The outer batch remains version 1.
Report independent timing comparisons, verified minimized-window samples and
owned cleanup from their respective receipts.

Replay process measurements with
[`game_process_resources.py report`](../../docs/reference/game-process-resources.md).
Keep the recorded interval and endpoint pins with each CPU/memory result.
Use `game_process_resources.py compare --baseline <files> --candidate <files>`
for two groups from one process and attachment with the same requested duration.
Retain per-capture hashes and endpoints with the interval-weighted CPU result.
Pair foreground and minimized claims with the separate sampled window
receipts. Preserve failed captures and distinguish process counters from game
state, GPU and desktop responsiveness measurements.

Kyoto's native clock results require the [owned frame contract](../../docs/reference/framework-timing.md#kyoto-post-frame-timing).
Keep the independently matched native status, inspector and passive records
with their own stage pins. The original-frame external refusal is a separate
expected outcome. Historical Kyoto core batches without timing remain usable.

The non-Sky shared runner checks [exact frame restoration](../../docs/reference/game-tests.md#in-process-non-sky-restoration-verification)
in process after detach. In saved results, require its fresh verified body,
matching process identity and the owned exit and save preservation records.
A timed-out parent stays failed even when a verifier wrote a matching file.
