# Passive tests on existing game sessions

`passive_game_tests.py` runs a bounded list of read-only checks on explicitly
identified existing attachments. It never takes foreground focus, activates or
minimizes windows, sends keys, launches a game, injects/reloads a mod, or detaches
or closes a session. It writes only a new evidence directory. Core traces and
status queries use the in-process pipe client without spawning console helpers.

```powershell
python tools/prepare_passive_game_tests.py --game daybreak1 --mod HelloFDK --with-owned-counts --output private-plan.json
python tools/passive_game_tests.py private-plan.json --plan
python tools/passive_game_tests.py private-plan.json --output new-private-receipts
```

The preparation command captures fresh process creation/build/image and the sole
loaded FDKss module path/hash, rereads them, then exclusively creates the manifest.
It requires exactly one running process with the selected executable name; `--pid`
can select explicitly. Missing, ambiguous, changing or unknown-build attachments
refuse. Default checks cover core state; `--with-owned-counts` adds only supported
metadata/records/spatial counts with zero selected rows and reports omitted kinds.
Preparation performs no engine query, confirms neither readiness nor active
capabilities, and preserves the existing mod name for later verification. It
makes no launch, window or attachment change. The passive runner rechecks the
pins and advertised capabilities during execution; a prepared plan is not a lease
on a process or proof that a paused game can answer queries.

To include a custom count condition, supply a saved
[Actor query](actor-export-query.md) with `--owned-query KIND:FILE`.
Choose `metadata`, `records` or `spatial` for the pinned field profile.

```powershell
python tools/prepare_passive_game_tests.py --game kyoto --mod HelloFDK --owned-query 'metadata:captures/flags-query.json' --plan
```

Repeat the option to append conditions in order after the core and optional
supported-count checks. It embeds the validated criteria in the ordinary
manifest and keeps a source hash for each query in the preparation output.
The passive results contain counts with zero selected rows. All criteria go
through profile preflight before process discovery or identity capture.
Use the same options with `--output FILE` to capture fresh pins when the chosen
game already has a suitable attachment. Saved batch reuse supplies its own checks.

`prepare_passive_game_tests.py --game daybreak1 --mod HelloFDK --plan` validates
check selection entirely offline, without enumerating processes, capturing pins
or writing a manifest. Preparation and passive execution refuse existing destinations.
The preparation output must use a regular new Windows filename; device names and
alternate data streams refuse.

To repeat checks from a saved successful batch with fresh attachment pins:

```powershell
python tools/prepare_passive_game_tests.py --game daybreak1 --mod HelloFDK --reuse-batch captures/previous-batch --output today-plan.json
```

The source may be a batch directory or its result file. Preparation first runs
the file-only batch audit, requires exactly one session for the selected pinned
game/build, and copies only that session's ordered checks and budget. Conditions,
predicates, sample counts, selected-row limits and per-check deadlines are preserved.
The source batch and manifest hashes are returned as provenance. Failed, partial,
changed or ambiguous evidence refuses before current process access. Check/budget
overrides, including `--with-owned-counts`, cannot be combined with reuse.

Historical PIDs, creation times, module paths/hashes and mod names are not reused.
Current pins are captured twice as usual, using the explicitly requested loaded
mod. `--plan --reuse-batch ...` performs only saved-file validation and reports
the inherited check selection/budget; it never enumerates or opens processes.
Reusing a passed expectation does not establish that today's game still satisfies
it. Passive execution independently checks the new attachment and actual values.

`--plan` is entirely offline. Passive execution requires current PID, creation time and
the exact sole FDKss module path/hash for each session. Obtain these through the
existing [live validation workflow](game-tests.md), and use an already loaded mod.
Stale identities, unknown builds, multiple attachments and unsupported
check/profile combinations refuse. This tool does not prepare a game.

Manifest schema (identities below are placeholders):

```json
{
  "format": "fdkss.passive-game-tests",
  "version": 1,
  "budget_seconds": 15,
  "sessions": [{
    "id": "nordics", "game": "ysx", "pid": 1234,
    "creation_filetime": 123456789, "mod": "HelloFDK",
    "module_path": "E:\\stage\\fdkss.dll",
    "module_sha256": "0000000000000000000000000000000000000000000000000000000000000000"
  }],
  "checks": [{
    "id": "core-progress", "session": "nordics", "kind": "core",
    "samples": 2, "timeout": 5, "interval": 0.5
  }, {
    "id": "stored-count", "session": "nordics", "kind": "metadata",
    "samples": 2, "timeout": 5, "interval": 0.5, "max_records": 0,
    "criteria": {
      "format": "fdkss.actor-export-query", "version": 1,
      "where": {}, "expect_count": {"min": 1}
    }
  }]
}
```

Use1..8 sessions and1..32 checks, with unique IDs and PIDs; every session must be
used. IDs are lowercase letters/digits/hyphens, begin with a letter and have at
most48 characters. Check IDs `manifest` and `result` are reserved. Manifests are
limited to64KiB, unknown fields refuse, and no arbitrary Lua source is accepted.
Every check requires `samples`, `timeout` and `interval` within the underlying
recorder's limits. The total budget is .1..60 seconds.

`core` uses independently checked [state traces](game-tests.md) on all eight
pinned builds; optional `state_id`, `current_scene` and `scene_identifier` retain
their existing profile scopes and AND semantics. Other kinds are `metadata`,
`records` and `spatial`, using the existing
[owned-copy query scopes and predicates](live-actor-query.md). They require inline
`criteria` and `max_records`0..16. Missing data never satisfies a zero-count query.

Execution is sequential and checks process/module identities around each sampler.
It reserves remaining budget before the next read. The deadline is cooperative:
an in-flight OS read/pipe transfer may finish later; a late result cannot pass.
No later sampler runs after a timeout, unmet condition, absence or refusal.
A transport timeout does not cancel a queued engine read. The tool never tries
to recover progress by stealing focus or changing a game setting. A `STOP` file
inside its output directory stops between checks, without cancelling an in-flight
request. Existing sessions, saves and unrelated mods remain in place.

`result.json` links each per-check receipt by hash and reports unrun checks.
The directory retains exact manifest bytes and canonical query files. Owned
query receipts can be checked with [the offline auditor](live-actor-query.md#offline-receipt-audit)
and their `.query.json` file; they do not have an owned-launch parent requiring
game exit. The passive result does not claim launch/save/reload/cleanup acceptance.
Core/state checks and owned values remain non-atomic, with no retained identity
or receiver-lifetime proof.

```powershell
python tools/passive_game_report.py captures/first-batch captures/second-batch/result.json
```

This offline report checks up to64 saved batches, exact manifest/query bytes,
per-check hashes and order, process/sole-module pins, requested mods and conditions,
independent core/state/scene copies, and the existing query projection codec.
It replays advancing streaks and transition gaps, including rounded sequential
time allocations and the total budget. Failed/partial batches stay failed;
duplicate paths or byte-identical copied captures cannot inflate coverage.
Output includes counts and hashes, omitting Actor values. Batch files are bounded
to2MiB, manifests64KiB, and each core/query receipt8MiB. Only declared regular
files are read; paths inside a batch cannot redirect the auditor elsewhere.

Legacy core traces do not record their own deadline/interval limits. The report
labels that gap explicitly while checking their linked batch allocation. Version1
queries likewise lack limits; version2 queries retain them. Four-decimal elapsed
times do not prove sub-resolution deadlines or original polling cadence; ambiguous
legacy event ordering refuses. Consistency neither authenticates a capture nor
observes a present process. Passive success establishes no owned-launch exit,
save restoration, gameplay readiness or new native capability.

These tools run without visible helper windows; games may still render, consume
CPU/GPU resources or stop owner updates in the background. A timeout records that
boundary. Background progress, minimized-window behavior, game performance and
each native capability require separate natural-state acceptance. Offline plans
and generated-session passes do not establish them.

For an explicitly owned launch regression, the shared runner offers a separate
[`--with-background-trace` preparation phase](game-tests.md#background-traces-in-an-owned-test).
It controls only the test-owned window and verifies asynchronous completion and
restoration. It is not part of this passive client and does not make startup,
reload or cleanup desktop-free.

Natural client acceptance currently covers the original and Proud Nordics pinned
saved fixtures, minimized before and after reload, using source, full-install
and tools-only clients. Both passed core progress plus raw filtered metadata,
record and spatial queries while foreground samples stayed on another window.
Fixture preparation and asynchronous OS minimize/restore were separate from
the passive client. Existing sessions can be tested in the state the user left
them; the client never minimizes or reactivates them.

Horizon additionally passed the sole-match prepare-and-run path on its own
minimized saved fixture, before/after reload with source/full/component clients.
The generated manifests checked core progress and zero-selection metadata/spatial
counts. Asynchronous window preparation and restoration belonged to the owned
test harness. This does not establish filtered Horizon values, other-game
background behavior, engine headless rendering or resource/performance savings.

Kyoto and Daybreak II additionally passed saved-check reuse on fresh processes,
minimized before and after reload through source/full/component clients. Checks
covered independent core/scene conditions, metadata counts and bounded GodRay
(Kyoto) or Terrain (Daybreak II) spatial values in their404/2730-reference fields.
Two foreground seed batches and12 minimized reused batches contained42 checks
and84 observations; all385 sampled OS states stayed minimized with non-game
foreground. Window preparation/restoration and normal native/save cleanup belonged
to the separate owned harness. Rendering without a window, resource/FPS savings
and other game/filter combinations remain separate acceptance.

The maintained owned-runner integration additionally passed Daybreak I default
core/metadata/spatial counts and Sky2 core checks while minimized, with separate
normal cleanup. Together with the earlier scoped runs, passive client coverage
now spans all six non-Sky builds and Sky2 core; filter/capability combinations
retain their individual boundaries. Sky1's console timed out while minimized
with its background preference disabled. The [owned runner](game-tests.md#background-traces-in-an-owned-test)
has a separate protected Sky1 preference option for isolated tests. The passive
client itself performs read-only checks on the existing attachment.

## Optional Framework timing

On pinned Daybreak I, Daybreak II, Horizon and Kyoto attachments, add
`--with-framework-timing` when preparing new checks. The flag adds
`"framework_timing": true` to the `core` check. Omit the field for the standard
core check. Other profiles and other check kinds refuse this selection during
offline planning. Saved-definition reuse preserves it with the rest of the
check and refuses overrides.

The timing check uses the existing pipe client to request the
[copied timing tuple](framework-timing.md) and brackets it with independent
bounded reads, including a final read at query completion. It matches four
exact float32 bit patterns and two ring words.
The core owner must still advance. The child trace uses version 2 and records
the selected mode, timeout, interval, complete comparison and any bounded
sampling gaps. The saved audit replays the same constraints. The outer batch
schema and ordinary version 1 core checks retain their formats.

Three owned copied-save field trials passed with source, full and tools-only
clients. The 9 foreground batches and
9 minimized reused batches recorded
36 independently matched packets. All
131 sampled window states during the reused checks stayed
minimized with no game foreground sample. The owned harness prepared and
restored the windows, and verified save preservation and normal exit. The
passive tool performed the reads on the existing attachments.

The protected Kyoto field trial also passed three foreground and three minimized
reused timing batches. Its separate [native guard](framework-timing.md#kyoto-post-frame-timing)
requires the owned frame bridge and a populated ring. Keep standalone
original-frame reads and attached refusals in their external receipts.

## Optional Nordics Application timing

On a pinned original or Proud Nordics attachment, prepare passive core checks
with `--with-application-timing`. The manifest records `"application_timing": true`
on the core check. The standalone `game_state_trace.py` option is
`--application-timing`. The selection can accompany an independently checked
state or scene condition. On a single core check, select the clock supported by
its build. Saved-batch reuse preserves the selected clock and limits.

Each comparison brackets the copied tuple with independent Application reads,
matching the unsigned counter and the exact float32 delta and reported FPS
words, including signed zero. The core owner must advance separately. A bounded
miss restarts the streak. Version 3 traces contain each matched pair, the limits,
and any bounded gap diagnostics. The file-only report replays these checks for
the declared Nordics build. The counter can wrap and the reported FPS can lag.

## External Framework window bytes

`framework_window_flags.py` copies selected raw bytes from an existing pinned
game process. The plan lists the fields and exact body checks for each build.
Sky1, Sky2 and Kyoto include the cached WM_SIZE byte `wm_size_cache_0b`.
The six non-Sky builds include `frame_gate_09` and `frame_gate_0c`.

```powershell
python tools/framework_window_flags.py --game kyoto --plan
python tools/framework_window_flags.py --game kyoto --pid 1234 --output framework-window-flags.json
```

Planning is file-only. The process read checks the launch and observed FDKss
module identity, the exact callback or frame bodies, and the Framework root and
table around two copies. A changed byte, receiver or identity aborts the sample.
A patch to a required body also causes refusal. The result is non-atomic.
Take OS minimize and foreground observations and frame-progress measurements
through their existing independent checks.
