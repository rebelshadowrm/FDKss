# Query saved owned Actor values

`actor_export_query.py` applies bounded predicates to successful
[owned Actor export artifacts](actor-export-summary.md). It reuses their exact
build/schema, recorded process identity, wire-size and cache-cleanup validation.
It reads no game memory and performs no console, native or navigation operation.

Create a UTF-8 query file:

```json
{
  "format": "fdkss.actor-export-query",
  "version": 1,
  "where": {
    "flags": {"mask": 3, "value": 1},
    "stored_string": {"slot": 1, "hex_contains": "4142"}
  },
  "expect_count": {"min": 1, "max": 4096}
}
```

```powershell
python tools/actor_export_query.py captures/metadata.json --query predicates.json
python tools/actor_export_query.py captures/metadata.json --query predicates.json --max-records 4 --output new-result.json
```

All `where` predicates must match the same copied row. An empty `where` selects
all stored references. Supported predicates are:

| Predicate | Meaning and bounds |
| --- | --- |
| `class_name` | Exact decorated class present in the pinned inventory; unknown classes refuse |
| `flags` | `(raw_flags & mask) == value`; both uint32, and value must fit mask; record/metadata exports only |
| `stored_string` | One-based stored slot, with `hex_equals` or nonempty `hex_contains`, and/or `hash_equals`; record/metadata only |
| `translation` | One-based component1..3 with finite inclusive `min`/`max`, or exact `bits_le`; spatial exports only |
| `rotation_xyzw` | The same component predicate with indices1..4; spatial exports only |

String predicates use at most31 bytes of lowercase whole-byte hex. Containment
compares decoded bytes, including byte alignment; it never searches half a hex
byte or assumes text encoding. Hash predicates require that the selected profile
actually stores a hash for that slot. Hashes/flags remain opaque values, not
instance identity or active/gameplay labels.

`bits_le` is eight lowercase hex digits for one finite little-endian float32.
For example, `{"component":2,"bits_le":"00000080"}` distinguishes negative
zero from positive zero. A numeric range covering zero matches both. Bit and
range predicates are mutually exclusive. Stored quaternions are not normalized;
coordinate frame, units and attachment effects remain unassigned.

`expect_count` is optional, with integer `min` and/or `max` in0..4096. Without it,
status is `queried`; with it, status is `condition-met` or `condition-not-met`.
An absent snapshot is always `unavailable`, with null match counts. It never
satisfies a zero-count expectation. An available empty Scene can satisfy zero.
Unsupported predicates refuse even on absent/empty snapshots, before producing
a count. Duplicate references remain duplicates.

Default output contains counts and criteria without individual Actor values.
`--max-records 0..32` permits a bounded number of copied rows and reports omitted
matches. Each `source_ordinal` is one-based within this saved copy only. It cannot
identify an Actor across queries or join separately captured metadata/spatial
records. Results own their values and preserve signed zero. CLI output includes
SHA-256 identities for the exact artifact/query bytes. `--output` refuses an
existing file. Query files are bounded to8KiB, exports to8MiB and reconstructed
wire data to2MiB; duplicate JSON keys/nonfinite inputs refuse.

Exit status is zero for `queried`/`condition-met`, otherwise nonzero. This is saved
consistency and value selection, without authenticating the artifact or proving
current liveness, independent source agreement or fresh native acceptance. Use
the existing independent live comparisons when testing the runtime adapter.

The [live projection client](live-actor-query.md) uses the same predicates with
independent memory comparisons while returning counts/bounded rows instead of
paging the complete owned API snapshot.

## Export and filter direct Actor slots

The Windows install includes `export_scene_actor_slots.py` for all eight
pinned builds. Use an existing attachment with a loaded mod. The exporter
reads the Scene hierarchy and follows `next_slot` through pages of 64 direct
slots, including pages with zero locators. Two traversals must agree before
the export succeeds. The stored Scene identifier is checked before, between,
and after the traversals. Each traversal examines up to 4,096 slots per Scene
within the export format's total physical bound of 16,384 slots. The six
copied adapters also enforce a limit of 8,192 direct references across the
tree. The Sky adapters keep their own traversal limits. `slot_count` records the true
per-Scene size and `skipped_slots` counts examined slots without a locator.
The result preserves Scene order, direct slot order, and duplicate names.

```powershell
python tools/export_scene_actor_slots.py --game kyoto --pid 1234 --mod HelloFDK --timeout 45 --output captures/slots.json
python tools/actor_export_summary.py captures/slots.json
python tools/actor_export_query.py captures/slots.json --query slot-filter.json --all-records --output captures/matching-slots.json
python tools/inspect_exported_actor_slot.py captures/slots.json --record 42
```

Direct-slot filters accept `class_name`, stored slot 1 with `hex_equals` or
`hex_contains`, and `scene_path` as the exact path from the export. The
optional `expect_count` compares matched locators. A valid class or path with
no matches gives a count of zero in an available export. Locator strings are
copied lowercase hex bytes. Hash, flag, and pose predicates require their
respective export formats.

Each matching row carries its one-based `scene_index` and `direct_slot`.
`--record` uses the export's one-based ordinal. From a filtered result, pass
the selected row's `source_ordinal` with the original export. The inspection
checks the saved process and module, then checks the stored Scene identifier
before and after resolving the path, slot, exact class, and stored name.
`unique` returns the copied class, Scene class and XYZ. The inspector
preserves negative zero in the position components. A changed Scene
returns `scene-changed` with no values. An unavailable identifier returns
`scene-unavailable` with no values. A missing or empty slot gives the
[guarded query's missing or absent result](scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot).

To compare several current occupants, repeat `--record` with distinct
ordinals from the **same export**. For example, if a filter returned
ordinals 42, 19 and 43, inspect them in that order with

```powershell
python tools/inspect_exported_actor_slot.py captures/slots.json --record 42 --record 19 --record 43
```

One ordinal keeps the original `fdkss.actor-slot-inspection` response.
For 2–64 ordinals the tool returns `fdkss.actor-slot-inspections`, version 1.
Each row in `records` includes `source_ordinal`, `scene_index`, `direct_slot`,
`status`, `values` and `atomic: false`. An export ordinal can differ from
the slot number because each Scene starts at slot 1 and some slots have
no locator. Rows are read sequentially in request order. They can describe
different moments even if all checks pass.

| Group status | Records and exit code |
| --- | --- |
| `complete` | Every row matched. Exit 0. |
| `incomplete` | At least one row was `missing` or `absent`. Those rows have null values. Other results remain available. Exit 1. |
| `scene-changed` or `scene-unavailable` | The tool stops at the first failed Scene check and discards all rows. Exit 1. |
| `slot-count-changed` | With `--check-slot-count`, an observed count differs from the export. No rows. Exit 1. |
| `rejected` | No records. Inspect `reason` for a selection, artifact, identity, timeout or response error. Exit 1. |

The tool validates the full selection before opening the process and
checks the process and module around every query. The group shares a
20-second deadline. Use a fresh export if the Scene has changed.

`--all-records` writes every match and prints only a summary. Keep the saved
files private. Direct-slot exports with a typed Scene loader use version 3 and
include its latest observed completion sequence. A sequence of zero means the
observer has yet to record a completion. The export checks the sequence around
both traversals. If it changes, inspection returns `scene-changed` even when
the path is the same. If the observer becomes unavailable, inspection returns
`scene-unavailable`.

Version 2 uses the stored Scene identifier as its guard. On Sky 1 and
Sky 2, returning to the same map can make the old export match again.
If you know you left the map, export again before resuming inspections.
Version 1 artifacts remain readable for summaries and offline filtering.
The sequence covers only completions observed by the pinned loader.

Run the exporter again after `scene-changed` or a game restart. Apply
your filter to the new file to obtain current ordinals. On a
[Kyoto dungeon return](../parity/milestones/M04-ownership.md#kyoto-return-to-identical-dungeon-slots),
the load sequence distinguished two visits with matching positions
and slot data. After [restarting from the same save](../parity/milestones/M04-ownership.md#continuing-from-the-cleared-door),
the entire export snapshot matched even though two characters had
changed slots. The inspector rejected the old process identity.

Treat `unique` as a match for the **current occupant**. In a
[Kyoto replay](../parity/milestones/M04-ownership.md#kyoto-slot-reuse-within-one-load),
two different Actors matched the same path, slot, class and stored name
during one load. Each inspection copied the current position. A matching
sequence cannot establish that two samples describe the same Actor.
Another [Kyoto check](../parity/milestones/M04-ownership.md#kyoto-shifts-in-direct-slot-order)
found the same selector at an earlier slot after other entries cleared.

When tracking movement, leave a gap on `missing` or `absent`. Start a new
track if the locator matches again. In a [Kyoto room exit and return](../parity/milestones/M04-ownership.md#kyoto-room-exit-and-re-entry),
five matching locators all resolved to different addresses. A separate
[Kyoto battle](../parity/milestones/M04-ownership.md#kyoto-repeated-actor-address-in-one-battle)
repeated an Actor address, selector and slot with a different linked
combat unit. Even consecutive successful reads can miss a replacement
between samples.

### Check one record in the Windows inspector

Open the [saved slot window](tools.md#inspect-a-saved-actor-slot)
with the **original** export and the recorded PID. Filtering and
paging preserve `source_ordinal`. For example, if record 42 is
Scene 2, slot 3, use `--record 42`. A different Scene may also have a
slot 3. The window keeps the loaded rows even if the file changes.
Open a new window to use a new export.

To compare the window with the command, use the same record and
enable the slot count check. The two reads can see different moments.

```powershell
python tools/inspector.py 1234 --slots captures/slots.json --record 42 --smoke-test
python tools/inspect_exported_actor_slot.py captures/slots.json --record 42 --check-slot-count
```

The hidden window checks one explicit record. A match returns the
single-record JSON and exit code 0. Other outcomes exit with an error.
Keep the output private because it contains process and module paths.

Each read checks the recorded process, build and module, Scene
identifier, owning Scene's [slot count](#check-the-owning-scenes-slot-count),
path, slot, class and stored name. Both Nordics games, both Daybreak
games, Kyoto and Horizon require a version 3 export with the observed
load sequence. The Sky games use version 2 and cannot distinguish
every return to the same map. A match describes the current occupant
only. The window holds no Actor reference and never edits the game.

### Check the owning Scene's slot count

Use `--check-slot-count` when a change to the list of direct slots would
invalidate your comparison. It works with one record or a group.

```powershell
python tools/inspect_exported_actor_slot.py captures/slots.json --record 42 --record 19 --check-slot-count
```

For each record, the inspector reads the full slot count at that record's
Scene path before and after copying the properties. It compares both
counts with the exported Scene's `slot_count`. The count includes empty slots
and slots beyond the 4,096-slot page range. Each check applies only to
the record's own Scene, even when a group spans several Scenes.

With the option active, single and group responses include
`slot_count_guard: true` unless the request is rejected.
A different count returns `slot-count-changed` and exit code 1.
A single record has null `values`.
A group has an empty `records` list, including when an earlier record
matched. An unavailable page returns `scene-unavailable`. Capture a new
export before choosing the next ordinals.

For example, [crossing the lower passage in Kyoto](../parity/milestones/M04-ownership.md#kyoto-lower-passage)
changed the root count while the load sequence, class and name at two
slots stayed the same. The check can detect that size change. A different
Actor can still occupy a slot when the count matches, and changes between
samples can go unseen. Omitting the option keeps the current-occupant
lookup and its original response format.
