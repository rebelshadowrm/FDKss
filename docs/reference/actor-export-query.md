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
