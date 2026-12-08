# Independent live Actor query projections

`live_actor_query.py` queries existing owned snapshot APIs with the
[saved-value predicate format](actor-export-query.md). It returns counts and an
optional bounded selection in one read-only Lua request per observation. It does
not page full snapshots, create an export cache, inject, reload, launch a game or
send input. Use a confirmed active attachment and an already loaded mod.

For a direct-slot workflow with full paginated output on all eight pinned
builds, use the [direct-slot export and saved query](actor-export-query.md#export-and-filter-direct-actor-slots).

```powershell
python tools/live_actor_query.py --game ysx --pid 1234 --mod HelloFDK --kind metadata --query predicates.json --samples 2 --max-records 2 --output new-query.json
```

Kinds retain their existing exact profile scopes: `metadata` on six non-Sky
builds, `records` on both Nordics builds, and `spatial` on all six non-Sky
profiles. Unknown builds/kinds and unsupported predicates
refuse before querying. The Lua request checks the game build and advertised
capability, takes one owned snapshot and validates its complete schema before
filtering, including unselected rows. It registers no timers or subscriptions.

Independent native-memory projections are read before and after the API
request. The declared projection includes availability, total reference/Scene
counts, match count, and any selected rows with copy-local ordinals. Changing
projections reset the bounded condition; a stable API mismatch refuses. Framework
owner/context reads bracket the operation, and owner/update progress must advance
across accepted observations. Process creation/build/image/FDKss-module identities
are checked around attempts and RPCs; `--creation-filetime` can require a known
fresh creation value. Ordinary independent reader refusal remains a refusal.

These checks concern only the declared projection. With `--max-records 0`,
unselected values can change without changing the projection. This establishes
neither whole-snapshot stability nor an atomic view, persistent identity,
all-writer exclusion or receiver lifetime. Source ordinals cannot join separate
captures. The independent reader traverses and rereads the complete bounded
tree, including every Actor table. It reads declared predicate fields after the
class filter and complete fields only for selected rows, up to `--max-records`.
A count-only query without value predicates reads no Actor value bytes. A spatial
component predicate reads its declared float32 component; a stored-string predicate
reads its declared bounded string slot, including its length and optional hash.
Every consumed source retains the inventory's reread and refusal checks. Fields
outside this independent projection are unchecked and can be unreadable or changing;
this does not hide a native refusal. The native API and Lua producer still copy and
validate their complete bounded snapshot, including unselected rows. This reduces
independent reads, transport and receipt size, without promising fewer native
reads or a game FPS improvement.

`--samples 2..120` and optional `expect_count` require consecutive advancing
observations. A valid available result reports `observed`, or `condition-met`
when a count condition is supplied. Without a count condition, confirmed absence
reports `unavailable`; absence never satisfies a zero-count condition. An
available empty Scene can satisfy zero. Other results are `timed-out`, `refused`
or `interrupted`. Only `observed`/`condition-met` exit with status zero.

Timeout is .1..60 seconds; interval .05..5 seconds; attempts/gaps are capped at240.
The last observation must finish within the deadline. A bounded in-flight read
can finish after it and cannot then meet the condition. Live output permits at
most16 selected rows and replies are capped at12KiB, below the ordinary console
limit. Spatial rows use float32 hex encoding to preserve signed zero. Numeric
integer thresholds preserve inclusive comparisons on stored float32 values,
including thresholds adjacent to large exactly represented float32 values.

The private receipt retains both independent projections, API result, owner
evidence, update counters, generated Lua source hash, query-file hash, reply sizes
and transition reasons. Existing output files are refused. No game-state change
or exported cache needs reconciliation, but a transport timeout does not cancel
a queued read. Reuse the shared runner for task-owned process/save preparation
and cleanup. A numeric query match does not authorize navigation or establish
save-load/gameplay acceptance.

Kyoto passed normal count-only and bounded GodRay-class spatial queries in its
404-reference saved field before/after reload through source/full/component clients.
This establishes the declared projection; full native comparisons are separate.

The projection codec has synthetic real-Lua/model checks across all fourteen
supported kind/build combinations. Fresh consumer acceptance includes original
Nordics unfiltered projections and both Nordics filtered minimized-session checks.
Daybreak I additionally passed count-only and bounded Terrain spatial queries in
a 1,970-reference scene before and after reload, using source, full-install and
tools-component clients, both normally and while the owned window stayed minimized.
Separate owned-window preparation and monitoring used the maintained asynchronous
window helper; the query client performs no window control. This proves neither
game FPS nor other-game background support. Other query/build and live-filter
combinations still need their own natural-state acceptance.

Horizon also passed normal count-only and bounded Terrain spatial queries in a
3,721-reference fixture before/after reload with all three clients. Standalone
Daybreak I/Horizon exports passed full schema/cache-cleanup validation and
independent count/selected-Terrain comparisons. Unselected standalone-export
values were outside those independent projections; complete native snapshot
comparisons remain separately recorded.

In two fresh private-desktop Horizon trials, the `v0.8.0-rc.1` installed client
matched a count of 3,721 references and two selected spatial rows from the protected
field before and after NativeClock reload. The saved queries verified against
their same-process lifecycle receipts. Both owned jobs closed normally, with
the original profile and preferences restored. These trials used an unfiltered
projection with a positive count condition.

## Offline receipt audit

```powershell
python tools/live_actor_query_report.py saved-query.json --query predicates.json --parent result.json --require-clean-parent
```

This reads saved files only and prints aggregate counts, hashes and verdicts;
individual copied rows stay in the input. It checks the exact kind/build schema,
selected-row predicates, float32-bit equality of recorded before/API/after
projections, Framework context, advancing owner counts, source hash, condition
streak and summary. Matching copied files cannot authenticate the original reads
or recover omitted rows. A changed Lua template requires the matching archived
tool version to audit its original source hash.

`--query` verifies the original query file's exact bytes and hash. Without it,
only the embedded criteria and recorded hash shape are checked. `--parent` links
the same-directory runner declaration, saved process creation/image and module
identity, then runs the existing parent cleanup auditor. A failed parent keeps
the query `diagnostic-only`, even if its own projections are consistent.
`--require-clean-parent` refuses unlinked or diagnostic-only results. Parent
linking does not independently establish the declared reload phase or freshness.

Only complete `observed`, `condition-met` and `unavailable` receipts are auditable
as consistent evidence. Failed, timed-out or partial query files remain failed;
the report does not silently discard them. Absence remains distinct from zero.
Each query input is limited to8MiB and240 observations/gaps; a linked parent has
a separate64MiB limit because it can contain many full snapshot comparisons.
Output never expands the Actor rows or transition reasons.

New version2 recordings retain timeout/interval/attempt limits and explicit event
sequence numbers. The auditor replays their successful deadline against the
stored four-decimal times (which may round to the deadline). It does not claim
sub-resolution timing precision or verify the original polling cadence.
Version1 receipts lack these limits and show `deadline_limits_recorded:false`;
ambiguous tied event times refuse. Old files are never rewritten to fill gaps.
