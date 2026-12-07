# Summarize saved Actor exports

`tools/actor_export_summary.py` reads successful CLI artifacts from
[owned Nordics record export](scene-actors.md),
[six-profile string-slot metadata export](scene-actor-metadata.md) or
[three-profile stored spatial export](scene-actor-spatial.md). It validates
the exact format/version, field build, copied schema, recorded process identity,
wire byte/page counts and confirmed owned-cache deletion before summarizing.
It opens no game process and sends no console request.

Use [saved-value queries](actor-export-query.md) for bounded exact-class,
raw-byte/hash/flag or stored component predicates and explicit count expectations.
They retain the same artifact validation and historical evidence boundary.

```powershell
python tools/actor_export_summary.py captures/metadata.json --max-rows 8
python tools/actor_export_summary.py captures/before.json --compare captures/after.json
```

Output contains stored-reference and Scene counts, bounded class/opaque-flag
histograms and per-slot byte lengths, nonempty/distinct/duplicate value counts
and hash availability. Raw stored strings, individual hashes, addresses, mod
names and executable paths are omitted. Class text is the already-validated
RTTI class name. `--max-rows 0..32` controls class/flag display; omitted distinct
rows and their reference counts remain explicit. Each slot has at most32 byte
length bins. Input is bounded to8 MiB; the reconstructed wire copy retains its
existing2 MiB limit. Output includes the exact input file's SHA256.

Spatial exports report class/count histograms and counts of distinct translation,
rotation and combined component values, plus duplicate component references.
All seven float32 bit patterns, including signed zero, participate in these
counts and comparisons. Individual components are omitted. Zero and nonunit
quaternions remain unchanged; coordinate frame and units remain unassigned.

An absent snapshot remains distinct from an available empty Scene. Failed
exports, cleanup-only receipts, missing identity, unresolved/foreign cache
cleanup, unknown builds, duplicate JSON keys and inconsistent wire counts are
rejected with a nonzero exit code. Keep rejected artifacts for diagnosis; this
tool does not reconcile caches or retry a native snapshot.

`--compare` requires the same export kind, game and executable build. It compares
multisets of complete copied values, preserving duplicate counts and ignoring
traversal order. It reports added, removed and unchanged value-reference counts
and bounded class counts. A changed field can appear as one removed value and
one added value; these are not identified instances. Names, hashes, class text
and traversal order do not establish persistent identity. Different recorded
processes may be compared, with that difference explicit.

A `consistent` result concerns a saved artifact's structure and recorded claims.
It does not authenticate those claims, prove a fresh identity, repeat independent
before/API/after comparisons or accept a new native capability. Counts include
pools, flags remain opaque, and string roles/encoding remain unassigned. Use
[game tests](game-tests.md) for fresh independent observations and restoration
checks; use `game_test_summary.py` for saved matrix coverage and cleanup audits.
