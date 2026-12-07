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
which language corroborated each row. [Horizon preset checks](structured-gameplay-qa.md#check-a-horizon-quartz-preset)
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

The [indexed preset check](structured-gameplay-qa.md#check-indexed-xipha-slots)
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

### Save and compare a Sky2 field loadout

With LiveIntegrationTools installed, capture a materialized character while the
pinned Sky2 game is in a field with an empty battle roster. Supply a new output
name for each preset. Install OfflinePeerTools and use the copied English
tables above when requesting item names.

```powershell
python tools/quartz_loadout.py capture --pid $gamePid --character 0 --tables copied-tables field-setup.json
python tools/quartz_loadout.py compare earlier-setup.json field-setup.json
python tools/quartz_loadout.py preview --pid $gamePid earlier-setup.json
```

Keep named capture files in a preset folder. Run
`python tools/quartz_loadout.py presets presets` to list their game, character
and slot count. Add `--current field-setup.json` to compare every preset for
that game and character against a single saved observation. Each comparison
lists changed slots and additional copies needed per item. Inventory counts
are unknown unless the observation includes them. To capture the inventory
for several presets at once, add `--inventory-for presets/field.json
--inventory-for presets/boss.json` to the capture command. All selected presets
must match the game and character and together request at most 64 distinct item
IDs. Invalid JSON presets appear by filename alongside the usable presets.

With QuartzNotebook enabled, the mod console can save the same JSON format
directly from an empty-roster Sky field. Run
`return save_quartz_loadout(0, "Krone Trail")` to save character 0 under
`Mods/QuartzNotebook/Data/Krone Trail.json`. A second export with the same
name returns false and preserves the first observation. Use the file with
`quartz_loadout.py compare`, `plan`, or `presets --current`. It includes
the observed counts for the character's equipped items.

On either Sky build, add `--return-capacity --tables copied-tables` to
`preview` or `presets --current`. For each occupied slot that would change
item, the report checks whether inventory could accept its current item
at the observed count. The limit comes from the pinned English item table,
with the original 99,999 limit for IDs 310 through 317. A missing item row
or stock count leaves the result unknown. Each check starts from the same
observed inventory. Several removals or rearrangements can compete for the
same space. Slot item zero is empty and requires no inventory copy.
The same report includes `combined_quartz_returns`. It groups all outgoing
Quartz by item and compares the number of copies with that stack's free space.
For a stack that would overflow, `overflow_slots` lists the excess slots in
ascending removal order. The overall result is false if any stack is short
of space, null if a required count or ordinary Quartz record is unknown,
and true if all returns fit. This models emptying the changed slots before
equipping any replacements. Installing one first can change the available room.
The `slot_order_inventory` projection models direct replacements in ascending
slot order. Each replacement needs an available incoming copy before it can
return the old item to inventory. The report carries both stack changes forward
and stops at the first shortage, full outgoing stack or unknown observation.
A swap between two occupied slots can therefore require a spare copy even when
the character already has every requested item. The projection assumes other
equipment checks succeed. Read the element, level and duplicate results
separately before interpreting any projected counts.
With `--return-capacity`, `direct_inventory_order` also checks other orders of
those same direct replacements. Its `slots` array gives a zero-based order
that fits the observed stock and outgoing stack limits. An empty array means
there are no item changes. A false `fits` means every direct order is blocked.
A null result means missing stock or rule information prevented a decision.
Temporary removals and intermediate equipment restrictions are outside this search.
Capturing with `--inventory-for` also reads stock for the currently equipped
items so that the saved observation can answer these checks offline.

On Sky2, add `--tables copied-tables` to `preview` or to `presets --current`.
Each slot then shows whether its **current** level meets the desired Quartz's
level requirement. The compatibility routine subtracts one from the unsigned
table word before comparing with the stored level. An item missing from the
pinned Quartz table gets a null result. This check covers one prerequisite.
Character, slot element, duplicate restrictions and inventory side effects
still affect equipment changes.

Sky1 accepts its own copied English `t_orbment.tbl` for `preview --tables`
and `presets --current --tables`. Its original lookup selects the Nth slot
definition for the requested character. The level gate passes when the
definition's bypass byte is nonzero or the current stored level is nonzero.
The report gives the table row, raw bypass byte, current level and the gate
result. A character without the corresponding definition gets a null result.
The 60 pinned rows cover ten characters. Other fields of these 28-byte
records remain outside the Sky1 decoder.

The reader opens the process with query and read access. It verifies the original
slot consumers, lookup and manager bodies and compares the character record and field context across
reads. An absent or duplicate materialized character fails the capture.
`index` is the zero-based storage index. With the pinned Sky2 tables, each slot
also has a `slot_definition` with its line ID, slot number and raw restriction.
The engine looks up the Nth row for that character in file order. Line IDs and
slot numbers are table values. A missing definition is null. Numeric item IDs
survive name lookup failures.
The comparison checks character, build, item and level in stored order.
Preview also reads the original count storage for each in-range item in the
preset. It reports how many copies would be needed beyond those already on
this character and the shortfall against the observed count. A move between
two slots on the same character adds no copies. A stored word outside the
item range has an unknown count. Slot legality and equip order remain unverified.

### Save and compare a Sky1 field loadout

Select `--game sky1` for capture. The Sky1 adapter uses six slots, its own
character lookup, manager identity and inventory offsets. Pass the directory
containing the pinned Sky1 English `t_item.tbl` for optional item names.
It supplies 779 item names. Sky1 static Orbment line definitions still await
schema verification. Preview takes the game from the preset and rejects a
different running build. Comparison requires two files for the same build
and character.

```powershell
python tools/quartz_loadout.py capture --game sky1 --pid $gamePid --character 0 --tables sky1-en sky1-field.json
python tools/quartz_loadout.py preview --pid $gamePid sky1-field.json
```

Sky1 coverage includes original-code replay and generated field snapshots.
Its protected live loadout comparison remains open.

### Read script-visible item counts from Lua

A mod can request counts for up to 64 distinct item IDs in one owner update.
The result is an owned table keyed by item ID. For example, this prints the
script-visible counts for Haze and Cloak in the pinned Sky2 English catalog.

```lua
if fdk.binding_kind("engine.inventory_counts") == "typed" then
    local stock = fdk.inventory_counts({4340, 4360})
    if stock then
        print("Haze", stock.counts[4340], "Cloak", stock.counts[4360])
    end
end
```

Both Sky profiles use the storage consumed by their original `item_count_get`
command. The adapter validates the item ID range (0 through 4999), manager
type and original bodies, and compares two copies. A stable absent manager
returns nil. An invalid selection, changed count or failed identity check
raises an error. The counts alone do not establish which items a character
may equip or how the game accounts for equipped items.

### Inspect stored character slots in a Lua mod

Enable the QuartzNotebook example and run `return quartz_characters()` in its
console to list direct character IDs, then `return quartz_report(0)` to
inspect character 0. Each row shows a storage index, an item ID, a slot level and the
script-visible count for that item. An out-of-range item word displays
`unknown` in the inventory column.

Use `fdk.quartz_slots(character)` to get the same slot data from another mod.
Sky1 has six slots and Sky2 has seven. A stable absent manager returns nil.
If the manager has no direct record for the supplied ID, `present` is false
and `slots` is empty. A successful result owns its values. The Lua array
starts at one and each row's `index` gives the zero-based storage index.
The reader checks both slot consumers, the original character lookup and the
manager identity. Duplicate or changing character records fail the copy.

`fdk.stored_characters()` groups all direct records with IDs from 0 through
65534, in first-seen storage order. Each group reports its multiplicity.
`excluded_records` counts the remaining entries among the 100 stored words.
These IDs describe saved character records. Active party membership and
eligibility to edit a character require separate evidence.

### Compose a Quartz preset

In the QuartzNotebook console, `return table.concat(list_quartz_loadouts(), "\n")`
lists the JSON names in the mod's Data directory without the filename extension.
Saved observations remain discoverable after a mod reload.

Start from a saved Sky1 or Sky2 character snapshot. Supply one or more
zero-based slot assignments and that game's pinned English item table.

```powershell
python tools/quartz_loadout.py plan field.json "Travel.json" --tables sky2-en --slot 0=Haze --slot "2=Defense 1" --slot 4=empty
python tools/quartz_loadout.py compare field.json "Travel.json"
```

Assignments accept an exact English name (case-insensitive), a Quartz item
ID or `empty`. Ambiguous names require an ID. Unedited slots keep their
original item IDs. The new preset stores the game, build, character, desired
items and a digest of the base document. Slot levels and inventory come from
the current observation when you preview it. The same preset works with
`presets --current`, `preview`, and `capture --inventory-for`. To revise it,
pass the preset as the base and give the revision a new filename.

When supplied the pinned item and Orbment tables, a Sky preview also reports
the required element byte for each slot and the proposed Quartz element.
An unrestricted slot has byte zero. A restricted slot requires an exact
match. An empty slot, unknown item or missing character slot definition has
no element result. Other equipment rules still affect whether a player can
apply a configuration.

Sky2 previews with pinned tables also list `preset_duplicate_checks`. Each
desired Quartz is checked as if the other desired slots were already filled.
A character-wide rule compares the restriction group across all other slots.
A line rule compares group membership on the same Orbment line. Each result
lists the conflicting zero-based slot indices and any unresolved comparisons.
This describes the proposed layout. It does not simulate an equip order.

With `--return-capacity`, Sky2 also reports `direct_inventory_duplicate_order`.
It checks each incoming Quartz against the items still equipped at that step,
including slots that the preset will change later. Each direct replacement
must also fit the projected stock and return capacity. For example, a spare
Haze cannot move into the next slot while the original Haze still occupies
its old slot. A false result rules out a direct order under these checks.
Slot levels, elements, other equipment gates and temporary removals remain
separate.

`inventory_duplicate_rearrangement` also tries temporarily clearing an occupied
slot that the preset changes. It reports the fewest steps found under the
ordinary stock, outgoing capacity and incoming duplicate checks. Each step
shows the outgoing and incoming item IDs, the resulting counts for those
stacks, and whether the removal is temporary. Zero represents an empty slot.
For the captured Krone Trail swap, clearing slot 0 first allows slot 1 to
release Ember Blade while installing Haze. Slot 0 can then take the Ember Blade.
This is an offline projection. Inspect the separate level and element checks
before using a sequence in the game's equipment menu.

For a Sky2 capture with pinned tables, `install_checks_now` evaluates each
candidate against the current equipment. Steps in the rearrangement also
carry an `install_check` for the slots occupied at that point. The reason and
numeric code follow the game's compatibility check for a materialized
character and known Quartz. The check covers character restrictions, slot
element and level, duplicate groups and an already equipped item, in the
game's order. Code 0 passes this check. Code 4 means the slot already has
the item. A removal or incomplete source data has a null code. Inventory
availability, refresh effects and successful equipment changes are separate.

To check one named preset against a previous field or copied-save observation,
use the observation as the source for `preview`. For example, run
`python tools/quartz_loadout.py preview "Trail swap.json" --current "Krone Trail.json" --tables COPIED_SKY2_TABLES --return-capacity`.
The same command accepts a Sky1 preset and matching Sky1 observation and tables.

Read `compatible_rearrangement` for a route that passes both the inventory
projection and the game's install checks at each step. A character, element
or level restriction appears in `blocked_installs` even when stock is unknown.
A null `fits` means the observations could not establish a route. A true
result includes the shortest projected route using direct replacements and
temporary removals in changed slots. Each step describes the menu change
to inspect. The command reads the two files without applying equipment.

To compare every named Sky2 Quartz for one observed slot, run
`python tools/quartz_loadout.py options "Krone Trail.json" --slot 1 --tables COPIED_SKY2_TABLES`.
The output groups totals by reason and lists each Quartz with its original
compatibility code and observed inventory count. A null count means the
capture omitted that stack. A measured zero means no spare copies were seen.

The same command accepts a six-slot Sky1 capture and that game's English
tables. It lists 84 Quartz. Sky1 code 1 indicates a character-wide duplicate
and code 2 a duplicate on the same line. Code 3 covers several refusals.
The `reason` identifies the first failing check, including an already equipped
item, an element mismatch or a closed slot. A slot with a nonzero bypass
byte passes the level check even at level zero. Preset previews use these
rules when checking the intermediate configurations of a rearrangement.

### Read a Sky1 loadout from a copied save

Use the pinned Sky1 executable and a copy of the slot's `user.dat`. The
exporter checks the executable hash, compressed frame, header words and the
game's payload checksum. It selects one stored character by ID and writes
a new loadout containing the map, six item IDs and slot levels. With the
pinned English tables it also includes the item names. The source digest
identifies the copy used for the export. Add `--quartz-stock` with the tables
to include the saved inventory count for each of the 84 Quartz entries.
Slot options and named preset previews can then report spare copies and
shortfalls from that same save.

```powershell
python tools/quartz_loadout.py from-save COPIED_USER.DAT "Perzel Farm.json" --character 0 --executable PATH_TO_SORA_1ST_EXE --tables COPIED_SKY1_TABLES --quartz-stock
python tools/quartz_loadout.py options "Perzel Farm.json" --slot 1 --tables COPIED_SKY1_TABLES
```

The exported file works with `plan`, `compare` and `presets --current`.

### Check a single equipment change

Capture both sides of a normal change made through the game's equipment menu.
Include the outgoing and incoming stack in both observations. QuartzNotebook's
optional third argument accepts up to 64 distinct inventory IDs. For example,
`save_quartz_loadout(0, "Before", {4340, 3960})` saves both stacks even if a
Quartz is unequipped. Repeat with a new name after changing one slot.

```powershell
python tools/quartz_loadout.py verify-step Before.json After.json --slot 0 --item 3960 --tables copied-tables
```

Use item 0 for removal. The checker compares the target item, other slot
contents, all slot levels, the expected ordinary stack deltas and any other
inventory counts observed in both files. Missing affected counts give
`incomplete` if everything observed matches. A discrepancy gives
`mismatched`. Either result exits with status 1. The report checks the captured
values and cannot identify who caused a change between captures. Captures must
agree on game, build, character and map. When both contain process identities,
they must also agree on PID and creation time.

### Check each step of a planned Quartz route

Save the JSON output of a `preview --tables ... --return-capacity` run. When
`compatible_rearrangement.fits` is true and includes steps, use the initial
capture and one observation after each step in the supplied order. Include the
affected inventory stacks in those captures.

```powershell
python tools/quartz_loadout.py verify-route route.json Before.json After1.json After2.json After3.json --tables copied-tables
```

The report checks each observed slot change, the ordinary stack deltas, and
the absolute post-step quantities from the plan. It preserves each result and
the preview and capture hashes. Known process identities across the entire
sequence must agree, even where an intermediate capture has no identity.
`mismatched` and `incomplete` reports exit with status 1. The command checks
supplied observations and leaves equipment application to a separate workflow.

### Check captured Quartz restoration

Use QuartzNotebook's fourth argument to include ordinary inventory acquisition
marks in the initial and restored loadout files. Include every item involved
in the change, including any unequipped spare. For example, capture
`save_quartz_loadout(0, "Initial", {4340, 3960}, true)`, then capture
`"Restored"` with the same item IDs after returning to the initial loadout.

```powershell
python tools/quartz_loadout.py verify-restoration Initial.json Restored.json --stock-item 4340 --stock-item 3960
```

The checker compares all slot item IDs and levels, plus the saved count and
acquisition mark for each requested ordinary item. Without `--stock-item`, it
checks the ordinary items found in either capture. An observed clear mark is
`false`. An unavailable mark or count is `null` and gives `incomplete` when
the observed values agree. A difference gives `mismatched` even if other
values are missing. Both states exit with status 1. The two observations
must agree on game, build, character and map. Known process identities must
also agree. The result describes the captured values.

### Read a Sky2 loadout from a copied save

Pass a copy of the slot's `savedata` file and the pinned Sky2 executable.
The exporter checks the container offsets, bounded compressed gameplay frame,
version words and original payload checksum. It reads seven slots for a
unique stored character. With the English tables, `--quartz-stock` includes
all 128 Quartz counts for planning.

```powershell
python tools/quartz_loadout.py from-save COPIED_SAVEDATA "Krone Trail.json" --character 0 --executable PATH_TO_SORA_2ND_EXE --tables COPIED_SKY2_TABLES --quartz-stock
python tools/quartz_loadout.py options "Krone Trail.json" --slot 1 --tables COPIED_SKY2_TABLES
```

### Find character IDs in a copied Sky save

```powershell
python tools/quartz_loadout.py characters COPIED_SAVE --executable PATH_TO_PINNED_SKY_EXE
```

Use a `char_id` with `records` equal to one for a loadout export. The report
preserves first-seen order, groups duplicate IDs and counts out-of-range
records separately. These are stored characters and can include characters
outside the current party.

### Compare stored loadouts across two copied Sky saves

```powershell
python tools/quartz_loadout.py compare-saves BEFORE_COPY AFTER_COPY --executable PATH_TO_PINNED_SKY_EXE
```

Use copies from the same pinned Sky build. The report includes both save hashes
and map IDs. It compares each character with one stored record on both sides and
lists only that character's changed slot item or level words. Characters
present on one side report `added` or `removed`. Duplicate records report
`ambiguous`, with both multiplicities. Each save's excluded record count is
also retained.

Repeat `--stock-item ID` for up to 64 distinct item IDs to add an inventory
comparison. The report includes the count on both sides and `acquisition_mark`
when the pinned ordinary entry supports it. A marker-only change sets
`changed` even when both counts are zero. Special wide-count IDs 310–317 and
reserved IDs 0 and 318 have count fields only. The values describe the saved
inventory and do not identify the operation that changed it.

```powershell
python tools/quartz_loadout.py compare-saves BEFORE_COPY AFTER_COPY --executable PATH_TO_PINNED_SKY_EXE --stock-item 4340 --stock-item 3960
```
