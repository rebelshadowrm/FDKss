# Offline peer asset workflows

For copied Sky2 encounter receipts, map expectations, manual visual observations,
input delivery and battle transitions, use the separate
[offline encounter evidence report](sky2-encounter-evidence.md).

These tools prepare and inspect copied assets without launching a game. Pins,
licenses and integration decisions are in `tools/peer_resources.json` and the
[resource register](asset-tools.md). Commands require new output paths/workspaces.
External tools are explicit dependencies; the install component includes no game
assets, external executable, GPL source or native attachment.

```powershell
python -m pip install -r tools/peer-tool-requirements.txt
python -m pip install -r tools/external-model-requirements.txt
cmake --install build --config Release --prefix dist/offline-tools --component OfflinePeerTools
```

## P3A access and packaging

```powershell
python tools/p3a_access.py COPIED_SCRIPT.p3a --tool 'C:/Games/FDK/Ys X - Nordics/p3a_tool.exe' --workspace .cache/new-script-access
python tools/p3a_access.py MODEL.p3a --entry 'exact/indexed/model.mdl' --output .cache/new-model/model.mdl --manifest .cache/new-model/identity.json
python tools/archive_workflow.py COPIED_ASSET_TREE --kind p3a --tool EXTERNAL_p3a_tool.exe --compression zstd --workspace .cache/new-package --benchmark-accesses 1000
```

Full access checks v1200 header/index hashes, names, ranges, budgets and original
identity, invokes PH3 verify/extract on a copy, then independently checks every
output size/XXH64. Defaults: source/total expansion 512 MiB, each file 128 MiB,
100,000 entries; `--max-expanded-mib` can raise full expansion to 4096 MiB.
Selected-entry access permits a directory-only archive/expansion inventory up to
64 GiB; the selected packed/expanded file remains at most 128 MiB. Raw, LZ4 and
Zstandard (including bounded dictionaries) are supported. Full source SHA-256,
entry hashes, commands, tool hashes and logs retain provenance.

Packaging copies an explicit asset tree, refuses links/path conflicts, limits it
to 10,000 files/256 MiB total/128 MiB each, and verifies exact names/content after
external packing. Raw, LZ4 and Zstandard packages passed copied roundtrips.
Each of the four installed PH3 tool versions also packed and verified a game-specific
table candidate. The original Ys candidate contains an edited item table.
Script extraction verified all outputs: original Ys 1,617; Proud 3,118;
Daybreak I 814; Daybreak II 1,485. Original Ys misc verified another 753.

Tool benchmarks record commands/timings and repeated copied-package extraction.
OS cache is uncontrolled. These establish an extraction baseline; game hot/cold
loading, overlay selection and contention still require runtime measurements.

## Seven explicit table profiles and authoring

```powershell
python tools/table_inspect.py COPY/t_item.tbl --game daybreak1 --output .cache/new-items.json
python tools/table_inspect.py COPY/t_arena.tbl --game ysxpn --arena-stage --strict-schema --output .cache/new-arena.json
python tools/table_coverage.py COPIED_TABLE_TREE --game kyoto --section-index --workspace .cache/new-coverage
python tools/table_coverage.py COPIED_PROUD_TABLE_TREE --game ysxpn --arena-stage --workspace .cache/new-arena-coverage
python tools/table_edit.py COPY/t_item.tbl --game ysx --edits edits.json --output .cache/edited/t_item.tbl --manifest .cache/edited/identity.json
```

Authoring profiles are `ysx`, `ysxpn`, `daybreak1`, `daybreak2`, `sky1`, `sky2`,
and `kyoto`. The read-only `horizon` profile covers `ShardSkillParam`.
The package preserves 228 unchanged MIT FalcomSchema files and 287 unchanged MIT
KuroTools header files with per-file identities/notices. Only the explicit game's
definitions are eligible; there is no foreign-game same-width fallback.
FalcomSchema is preferred when compatible. Same-game KuroTools definitions fill
missing/size-mismatched coverage. A validated FDKss overlay corrects Daybreak II
NPCParam; neutral names preserve unknown semantics. Its 49 tables/9,190 records
passed bounded pointer/array inspection. Daybreak I's 248-byte item layout uses
the pinned Kuro1 definition. Both corrections are preserved in a reconstructible
local maintained FalcomSchema fork patch under `tools/schemas/overrides`, with
base, commit, SHA-256 and notices. No hosted fork was created.

The Proud Nordics `--arena-stage` view copies the signed stage key, three text
fields, monster ID array, placement components and a parallel value array from
184-byte records. Both copied stock locale tables have 69 stages. Each stock
monster entry has four finite float32 placement components and one parallel
value. Other stage fields retain their raw bytes. The original-code-backed
view is read-only. `ArenaStageTab` and `ArenaWaveEnemy` use their pinned
KuroTools schemas. Game loading of modified stage tables remains unverified.
Collection coverage accepts the same explicit `--arena-stage` option and records
it in `inspection_options`. It retains the inspector's schema identity and
read-only marker. Other profiles refuse the option before creating a workspace;
the default collection scan keeps its existing schema selection.

Input must be unencrypted `#TBL`, at most 64 MiB. Pointer/string/array expansion,
common references and nested repeats are bounded. Repeated section names retain
directory index/occurrence. Unknown/mismatched/schema-refused sections remain raw,
with reasons; decoded rows retain raw bytes and trailing data. `--strict-schema`
instead refuses the input on schema interpretation errors. Names remain upstream
annotations, not proof of gameplay semantics or runtime offsets.

`coverage.json` lists each section's `status`, `record_size` in bytes, and
`count`. Use `table_inspect.py` on the same copy and profile to read each
record's `raw_hex` and the trailing bytes. Run the generated regression from
the repository root with no game files required.

Optional `--section-index` adds a sorted `section_index` grouped by exact section
name, record width and decode status. Each group counts tables, directory sections
and records. Its locations reference `files[file_index]`, `directory_index` and
`name_occurrence`, preserving repeated names and links to file hashes and schema
provenance. Empty sections remain indexed; container refusals remain in `files`
without invented section entries. This index helps select copied inputs for a
consumer; shared names or widths do not establish shared field meanings.

### Find event functions in copied scripts

Use the event index to find the compiled declaration behind a table entry.
Extract the base table and copy the `script/scena` directory from the same
game. Keep the original filenames. A modified or localized table with a
different SHA-256 is refused. Script copies may vary and the report records
the SHA-256 of every program it reads.

| `--game` | Table entry | Table archive | Script archive |
|---|---|---|---|
| `daybreak1`, `daybreak2`, `horizon` | `table/t_evtable.tbl` | `script.p3a` | `script.p3a` |
| `ysx`, `ysxpn` | `table/t_event.tbl` | `script.p3a` | `script.p3a` |
| `sky1`, `sky2` | `table/t_evtable.tbl` | `pac/steam/table.pac` | `pac/steam/script.pac` |
| `kyoto` | `table/t_event.tbl` | `pac/steam/table.pac` | `pac/steam/script.pac` |

From the install directory, search for a raw Kyoto value and then look up
one of its two entries. Use new output paths on each run.

```powershell
python tools/event_index.py COPY/table/t_event.tbl --game kyoto --scripts COPY/script/scena --value 12081 --output events.json
(Get-Content -Raw events.json | ConvertFrom-Json).rows | Select-Object id, scene, script, function, status
python tools/event_index.py COPY/table/t_event.tbl --game kyoto --scripts COPY/script/scena --event-id 1283 --function EV_01_18_04 --output dungeon.json
$row = (Get-Content -Raw dungeon.json | ConvertFrom-Json).rows[0]
$row.symbol | Select-Object index, code_offset, input_count
```

On the pinned copies, `12081` occurs in `values_b` for event 1282 in
`d0212` and `values_a` for event 1283 in `d0200`. The second query
finds function 6 at byte offset 75114 in `01_18_04.dat`, with zero declared
inputs. Indices and offsets start at zero. This links names to declarations.
It cannot establish execution, order, or the meaning of the two arrays.

All filters must match. `--event-id` and Kyoto's `--value` accept 0 through
65535. `--function` accepts an exact name of 1 to 127 ASCII letters, digits
or underscores. Without filters the report covers the entire event table.
Keep `directory_index` and `index` together when referring to a row. Daybreak I
has four sections with the same name and Kyoto has 14 rows with ID 9040.

Omit `--scripts` for a table inventory (`unchecked`). With a directory, the
tool opens only directly contained `.dat` files whose names match selected
rows exactly, including case. Each result distinguishes a declaration
(`matched`), an absent program (`missing_script`), an absent function
(`missing_symbol`) or a blank target (`empty`). A malformed selected program
stops the export. A query with no matches produces a valid empty row list.

Limits are 2 MiB for the table, 4,096 directory entries, 16 MiB per script,
128 MiB of scripts and 250,000 functions per run. Each program may declare
up to 8,192 functions and 8,192 input and output variables combined. Descriptor
and array reads count against 2 MiB per program and 128 MiB per run, including
repeated reads of the same span.

### Find local calls in a copied program

Use `script_calls.py` to look inside one copied `#scp` file. It works with
scenario programs from all eight profiles and with output from the FDKss
assembly compiler. Start with a declaration from the [event index](#find-event-functions-in-copied-scripts)
or search the whole file if the call might be in a helper.

From the install directory, look for calls to `chr_release` with integer
argument `1` in the Kyoto event above. Choose a new output file each time.

```powershell
python tools/script_calls.py COPY/script/scena/01_18_04.dat --caller EV_01_18_04 --callee chr_release --integer 1 --output calls.json
$report = Get-Content -Raw -Encoding UTF8 calls.json | ConvertFrom-Json
$report.sites | Select-Object caller, callee, packet_offset, call_offset, return_offset, integer_arguments
```

On the pinned copy, the one matching sequence starts at byte 124387.
The candidate call in function 6 names local function 94 at byte 124405.
The stored return offset is 124408. Offsets are zero-based from the start
of the file. Check the report's `sha256` before comparing offsets between
copies. For example, a different Kyoto program, `01_15_00.dat`, has a
candidate in `EV_01_15_00_END` with argument `201`. Searching only the
entry function would miss it.

The filters are optional and must match together. Names are exact
and case-sensitive, with 1 to 255 UTF-8 bytes. `--integer` matches any
argument from -536870912 through 536870911. Each site preserves
`argument_words` as unsigned 32-bit numbers in source order. The parallel
`integer_arguments` list contains signed 30-bit integers or JSON `null`
for other tags, including nil. A nil argument differs from integer zero.
The report counts both `total_sites` and `selected_sites`. An empty
selection is valid.

The search looks for the enclosing function index, a return offset, the
declared number of immediate pushes in reverse order and a local call
with a valid function index. It skips register and computed arguments.
The byte pattern can occur in data or unreachable code. It cannot identify
which instructions ran or what an argument means at runtime.

The [per-program limits](#find-event-functions-in-copied-scripts) above
apply. Metadata arrays must precede code, entries must be distinct and
symbol names cannot split a body. The tool stops on overlapping candidates
or more than 1,048,576 matching prefixes, 262,144 argument words examined
or 65,536 candidate sites. Filtering does not lower the work counted.

### Find events that call a local function

Use `event_calls.py` when you know the local function but need to
find candidate calls in the scenario programs named by an event table.
Supply the [base table and copied scenario directory](#find-event-functions-in-copied-scripts)
for the selected game.
The search works on all eight profiles and creates a new JSON file.

For example, search the Kyoto scenario programs for calls to `chr_release`
with integer argument `1`. From the installation directory, run

```powershell
python tools/event_calls.py COPY/table/t_event.tbl --game kyoto --scripts COPY/script/scena --callee chr_release --integer 1 --output releases.json
$report = Get-Content -Raw -Encoding UTF8 releases.json | ConvertFrom-Json
$report.matches | ForEach-Object {
    [pscustomobject]@{
        Events = $_.rows.id -join ', '
        Script = $_.script
        Caller = $_.caller
        Offsets = $_.sites.call_offset -join ', '
    }
}
```

The pinned copies return three candidates. Offsets count bytes from the
beginning of each program. Use `script_sha256` to compare your copies.

| Event | Script | Caller | Call offset |
|---|---|---|---:|
| 1280 | `01_18_01` | `EV_01_18_01` | 95390 |
| 1283 | `01_18_04` | `EV_01_18_04` | 124405 |
| 1405 | `01_SUB_42` | `EV_01_SUB_42` | 5403 |

The optional `--event-id`, `--function` and Kyoto `--value` filters select
table rows first. The tool scans only the programs those rows name.
`--callee` is required and case-sensitive. Use `--integer` or
[`--float`](#inspect-typed-arguments) to match an immediate argument.
Omit both to include calls with no arguments.

- `matches` groups sites by program and caller index. Each group includes
  every selected row naming that declaration. Use `directory_index` and
  `index` together to distinguish repeated records.
- `other_callers` contains sites in those programs whose enclosing function
  has no selected row. For example, searching for `chr_release` without
  `--integer` also finds `EV_01_15_00_END` here. A name ending in `_END`
  cannot establish a connection to an event.
- `rows_without_calls` distinguishes a matched declaration with no matching
  call from a missing script, missing symbol or empty target.

`total_sites` counts candidates before the call filters. `selected_sites`
counts matching sites in both groups and `linked_sites` counts only those
with a selected row. When several rows name one declaration, its sites count once.
`linked_rows` counts the rows attached to those sites.

The [local call search](#find-local-calls-in-a-copied-program) defines the
byte pattern, argument tags and per-program limits. The same table and
directory budgets apply. Across the selected programs the output is
limited to 65,536 matching sites and 262,144 argument words, including
other callers. Narrow the filters if the search exceeds either limit.
The tool compares selected filenames and program hashes between the two
reads. Work on a stable copy. A byte match cannot establish execution,
call order or the meaning of an argument in a running game.

### Inspect typed arguments

Both searches accept `--typed-arguments`. Use it to tell an integer
from a float with the same numeric value, or to inspect a site where
`integer_arguments` shows `null`. Use `--float` to search for a
particular stored float. It turns on the typed view automatically.

For example, list the candidate `wait` calls in Kyoto's `EV_01_18_04`.
Then find just the calls with a float argument of `1.5` in the event
table search. Run both commands from the install directory with new
output filenames.

```powershell
python tools/script_calls.py COPY/script/scena/01_18_04.dat --caller EV_01_18_04 --callee wait --typed-arguments --output waits.json
$program = Get-Content -Raw -Encoding UTF8 waits.json | ConvertFrom-Json
$program.sites | ForEach-Object {
    [pscustomobject]@{
        Offset = $_.call_offset
        Kind = $_.arguments[0].kind
        Value = $_.arguments[0].value
    }
}
python tools/event_calls.py COPY/table/t_event.tbl --game kyoto --scripts COPY/script/scena --event-id 1283 --function EV_01_18_04 --callee wait --float 1.5 --output event-waits.json
$events = Get-Content -Raw -Encoding UTF8 event-waits.json | ConvertFrom-Json
$events.matches.sites.call_offset
```

On the pinned copy, the first report shows a float at byte 81583 and
an integer at byte 96666. Both have numeric value 1. The second report
returns offsets 88155, 94755, 116671 and 124429. Only the last follows
the `chr_release` candidate at 124405 in file order. These offsets do
not establish which instructions ran.

Without either new option the report stays at version 1. Version 2
keeps the raw words and integer list. Each site adds `arguments` in
the same order, with one object per word.

| `kind` | Additional fields |
|---|---|
| `nil` | None |
| `integer` | `value` is a signed 30-bit integer. |
| `float` | `value` is the stored number with the two missing low bits set to zero. Nonfinite words have `value: null` and `nonfinite` set to `nan`, `infinity` or `-infinity`. |
| `string` | `offset` is a byte offset inside the copy. The search never reads or validates text there. |

The float filter uses the assembly compiler's scalar encoding. It rounds
to binary32 and discards the two low bits, so different inputs can match
the same word. For example, `--float 0.3` can return a stored value of
`0.2999999523162842`. Positive and negative zero match different words.
Version 2 records the requested number in `filters.float_argument` and
the encoded word in `filters.float_word`. Both are `null` when you request
only the typed view. Check the word if a JSON viewer hides the sign of zero.

Use finite floats that encode as normal numbers, or either sign of zero.
Overflow, underflow, subnormal results and nonfinite filters are refused.
For a negative exponent-form argument, use `--float=-1e-3`. Combine
`--integer` and `--float` to require both tags in the same call.
Each may occur at any argument position. The same per-program and
aggregate limits apply.

### Kyoto serialized item-effect slots

```powershell
python tools/table_effect_slots.py COPY/t_item.tbl --game kyoto --output .cache/new-item-slots.json
python tools/table_effect_slots.py COPY/t_item.tbl --game kyoto --effect-id 120 --output .cache/new-raw-id-120.json
```

The read-only inventory uses the pinned Kyoto KuroTools 176-byte ItemParam
definition and visits all five serialized effect slots, including zero IDs.
Rows retain directory/record indices, repeated-name occurrence, raw item ID,
one-based slot, raw effect ID and all three float32 values. Repeated item IDs
retain separate record locations. The optional unsigned ID filter changes the
selected rows; totals and raw ID counts still cover every slot.

Reports include the input SHA-256 and selected schema provenance. Missing,
unknown, incompatible or malformed ItemParam sections refuse the report.
Other game profiles are unsupported by this inventory. Kyoto SkillParam stays
raw. Schema labels and matching numeric IDs do not establish damage, healing,
runtime effect categories or action attribution. Output paths must be new;
source tables are unchanged.

```powershell
python tests/table_inspect_tests.py TableTests.test_kyoto_mixed_section_coverage_preserves_records
```

The regression checks deterministic coverage output and byte-for-byte records
in a mixed Kyoto table. `ItemParam` decodes with its Kyoto schema. `SkillParam`
stays `raw_unknown_schema` at the observed 136-byte width and at a width that
matches a Daybreak schema of the same name. Its field meanings remain unknown.

All extracted table collections completed container inspection without refusal:

| Profile | Tables | Decoded sections | Decoded records | Unknown sections | Size mismatches |
| --- | ---: | ---: | ---: | ---: | ---: |
| ysx | 243 | 258 | 176313 | 156 | 0 |
| ysxpn | 450 | 110 | 8060 | 665 | 15 |
| daybreak1 | 179 | 233 | 40002 | 117 | 22 |
| daybreak2 | 473 | 131 | 49818 | 648 | 1 |
| sky1 | 1185 | 525 | 60974 | 1150 | 0 |
| sky2 | 2520 | 1072 | 63048 | 2680 | 24 |
| kyoto | 3376 | 2468 | 70452 | 1800 | 0 |

Total: 8,426 tables, 468,667 decoded records. Unknown/mismatched sections are an
explicit coverage boundary. Inventing their layouts is outside the accepted
decoder contract; the coverage report identifies them for a future named consumer.

An edit document requires `input_sha256` and an `edits` list, each naming exact
`directory_index`, `record_index`, `field` and `value`. Only schema-decoded fields
are editable. Scalars check serialized bounds; strings/arrays append trailing
data; nested composites require the schema's exact shape. Opaque fields cannot
be edited. Reinspection verifies every expected decoded field and retains
unselected record/header bytes. Edited Ys price/name fields were independently
compared with KuroTools: 881 records, 11 compatible fields each (9,691 checks).
Other annotations differ between peers, including signedness; they are not
silently treated as equivalent. Gameplay effects and native loading are unverified.

## External model, animation and shader workflows

Acquire kuro_mdl_tool at the manifest pin and install its declared dependencies.
The wrapper requires the pinned tracked source to be clean. External importers
overwrite their input and change working directory; the wrapper passes one
absolute copied asset path, retains logs/hashes and checks the original unchanged.

```powershell
python tools/peer_model_workflow.py ORIGINAL.mdl --peer PINNED_KURO_MDL --mode mesh --compress-after --workspace .cache/new-mesh
python tools/peer_model_workflow.py MOTION.mdl --peer PINNED_KURO_MDL --mode animation-json --workspace .cache/new-motion
python tools/peer_model_workflow.py MOTION.mdl --peer PINNED_KURO_MDL --mode animation-gltf --workspace .cache/new-gltf
python tools/peer_model_workflow.py ORIGINAL.mdl --peer PINNED_KURO_MDL --mode mesh --material-index 0 --switch-name SPECULARMODE --switch-value 1 --workspace .cache/new-material
python tools/shader_compare.py --peer PINNED_KURO_MDL --game sky1 --model ORIGINAL.mdl --output .cache/new-shader.json
```

Real v1/v2 Daybreak mesh/JSON motion roundtrips preserve sections exactly; the
pure-motion version tag is restored only after validating the supported sections.
Real v4 skinned/static Sky and Ys/Proud/Kyoto samples passed geometry/material/
hierarchy comparison. D9BA compression is bounded to 128 MiB and four layers;
F9BA/C9BA encryption is explicitly unsupported. Skinned SNORM endpoint changes
(-128 to -127) are counted separately and accepted only for equal normalized
normal/tangent values. Other byte changes are not generalized away.

The glTF route restores unknown track words by exact track identity and checks
key metadata/trailer plus local/world poses at keys/midpoints. The selected
81-pose roundtrip has maximum matrix error approximately 4.8e-7, within 1e-5.
This is sampled serialized pose agreement, without clocks/blending/GPU playback.
The JSON route preserves animation sections exactly.

Independent collision inspection confirms the tested static model's reachable
11-node tree, triangle positions/membership and leaf bounds. Ten unreachable
empty nodes were removed; derived normals/midpoints/radii changed by at most
about 1.2e-7. Collision responses and native traversal remain unverified.

Shader comparison independently reproduces the external CSV switch differences
and applies explicit game availability across all seven profiles. Material
signature hashes are independently computed. Similarity is an authoring lead;
shader interchangeability/rendering fidelity requires live acceptance. Upstream
GPL code/datasets remain external and are not incorporated or redistributed.

## FPAC access and external packing

```powershell
python tools/pac.py COPIED_LAYOUT.pac --allow-duplicates --output .cache/new-inventory.json
python tools/pac.py COPIED_LAYOUT.pac --extract 'layout/actioncard/support/card.lay' --entry-index 12 --output .cache/new-card.lay
python tools/archive_workflow.py COPIED_ASSET_TREE --kind fpac --tool EXTERNAL_FPACker --wsl-distro Ubuntu --workspace .cache/new-fpac
```

Kyoto's layout/layout_a archives each contain one duplicate path whose entries
have equal bytes. Explicit name/index extraction passed independent slice checks;
strict default refusal remains. Native first/last lookup precedence is unknown.
External FPACker packs one top-level asset directory into an isolated output.
Both a copied font and an edited Sky model passed exact name/content verification.
Its assessed source lacks a top-level license: no source/binary is distributed.

On the assessed Windows host, the unmodified pinned C source was built using
existing WSL Ubuntu and `gcc -std=gnu11 -O2 -o OUTPUT` with `main.c`, `common.c`,
`util.c`, `unpacker.c`, `packer.c`, `strnatcmp.c`. Select an absolute external
output path. Linux executable SHA-256 and distro/commands are evidence, not an
installed Windows dependency. Without WSL, supply a compatible native build and
omit `--wsl-distro`. Game installation writes/loading remain a separate phase.

## Inspect Sky2 encounter placements

From copied Sky2 archives, extract a binary system Scene and its corresponding
monster configuration table. For the checked `mp2000` inputs:

```powershell
python tools/pac.py COPIED_SCENE.pac --extract 'scene/mp2000_sys.json' --output mp2000_sys.json
python tools/pac.py COPIED_TABLE_EN.pac --extract 'table_en/t_mon_mp2000.tbl' --output t_mon_mp2000.tbl
python tools/sky2_encounter_assets.py mp2000_sys.json t_mon_mp2000.tbl --output encounter-placements.json
```

The report links every pinned `MonsterSettingParam` row to its named
`MonsterArea` placemark in the supplied Scene. It records the input
hashes, table schema, stored translation and the original record index.
Missing and duplicate placements remain visible. The table fields use
the pinned KuroTools annotations, and the match describes authored
placements. A live encounter requires an independently verified trigger
and current combatants.

## Horizon Shard Skill catalog

Use the copied English `table_eng/t_shard_skill.tbl` from the pinned
Horizon `script_eng.p3a`. Install `OfflinePeerTools` and export to a new file.

```powershell
python tools/quartz_catalog.py HORIZON-ENGLISH-TABLES HorizonShardSkills.json --game horizon
python tools/quartz_catalog.py HORIZON-ENGLISH-TABLES HorizonQuartz.json --game horizon --quartz-items
python tools/quartz_catalog.py HORIZON-ENGLISH-TABLES HorizonQuartzPaired.json --game horizon --quartz-items --japanese-item-table COPIED-JAPANESE/t_item.tbl
python tools/table_inspect.py HORIZON-ENGLISH-TABLES/t_item.tbl --game horizon --output HorizonItemsRaw.json
```

The catalog contains the IDs, English names, and seven stored elemental
requirements of all 116 skills, with the copied table and pinned KuroTools
Kai schema identities. An independent packed reader verified every row.
The Quartz catalog joins 126 `QuartzParam` IDs to the corresponding names
and descriptions in the copied English `t_item.tbl`. The item and Quartz
record layouts are scoped to that file hash. The catalog retains the raw
Quartz rows and reports each row's seven stored elemental amounts alongside
the amounts parsed from the English description. For this copy, 106 rows
agree. The optional Japanese table comes from `table/t_item.tbl` in the
pinned build's `script.p3a`. The catalog checks both file identities and the
complete packed Quartz records by ID before comparing the description values.
The Japanese descriptions corroborate Septium Vein, Sapphirl Gem, and
Emerald Ring, bringing the total to 109. The other 17 rows retain both
description vectors with their conflicting status. The catalog identifies
which language corroborated each row. [Horizon preset checks](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/evidence.md)
use the corroborated rows for base arithmetic and enforce the
[documented item line restrictions](#xipha-item-line-restrictions).

## Daybreak Quartz catalogs

Use the copied English `table_en/t_item.tbl` for the selected game. Install
`OfflinePeerTools` and supply a new output path.

```powershell
python tools/quartz_catalog.py DAYBREAK-I-TABLES Daybreak1Quartz.json --game daybreak1
python tools/quartz_catalog.py DAYBREAK-II-TABLES Daybreak2Quartz.json --game daybreak2
```

The version 1 `fdkss.daybreak-quartz-catalog` joins 105 Daybreak I and 126
Daybreak II Quartz IDs to the names and descriptions in `ItemTableData`.
Each row retains the original indices in both sections, the seven stored
sepith costs and elemental amounts, and the packed `QuartzParam` bytes.
The report includes the input and schema hashes. The two unnamed fields
retain their decoded numeric values and raw bytes. A wrong game, modified
table, duplicate ID or missing join is refused before output is created.

These catalogs provide static choices and stored values for loadout authoring.
Equipped items, spare counts, slot rules and live preset application require
separate evidence. The Daybreak schemas and values are specific to each game.

### Xipha item line restrictions

Daybreak I, Daybreak II and Horizon mark 42 Quartz per title as specific to
Weapon/Extra, Shield/Extra or Drive/Extra. The catalog corroborates each label
in the copied item's description against the two serialized line codes at
zero-based offsets 23 and 24 of its 28-byte `QuartzParam` record. The pair
`0, 0` has no corresponding line-only label and permits all four lines for
this item-level check. A disagreement leaves the item line check unavailable.
The optional Japanese Horizon copy corroborates every English line result.
The catalog retains both the label and numeric codes. [Falcom's Xipha overview](https://www.falcom.co.jp/kuro/system/xipha.html)

Preset checks fail on a forbidden line. Single and party suggestions exclude
those candidates before checking stock. Character slot availability,
elemental affinity, duplicates and skill activation still require separate
evidence.

### Xipha exclusive-slot multiplier

The catalogs expose each Quartz's primary `affinity` from its pinned item
record. The Japanese descriptions for the same three builds corroborate all
357 English item affinity codes. Each title's help tip 50 describes matching
affinity and doubled elemental values for exclusive slots. Its copied
`t_quartz_line.tbl` independently stores the rate as `2.0` in
`ElementSlotRate`.

The [indexed preset check](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/evidence.md)
uses that multiplier only on compatible slots in an independently supplied
layout. It leaves `QuartzLineParam` fields raw. The Japanese table copies
serve as corroborating material. The verifier uses the pinned English item
table and, for Horizon, can still use the optional Japanese table for base
elemental values.

## Sky2 Quartz catalog

Extract `table_en/t_orbment.tbl` and `table_en/t_item.tbl` from a copy of the
pinned Sky2 English table archive using the FPAC tool. Place both files in
the same directory. Run the OfflinePeerTools command below.

```sh
python tools/quartz_catalog.py copied-tables quartz-catalog.json
```

The catalog joins 128 Quartz IDs to item names and records 98 static slot
definitions across 14 character IDs. Slot numbers repeat across lines. Use
the tuple of character, line and slot number. Restriction integers retain the
pinned schema annotations. Inventory quantities, current slot levels,
equipped items and the meaning of restriction codes require separate game
evidence. Sky1 has a different 28-byte slot definition and no accepted schema
in this catalog.

## Working with saved Quartz loadouts

The FDK Saved Quartz Loadouts project owns the QuartzNotebook mod, preset
planning, copied-save comparisons and route verification. The FDKss table and
runtime tools above provide the input observations. [Saved Quartz Loadouts](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts)
