# Structured gameplay acceptance

`tools/structured_gameplay_acceptance.py` compares a saved JSON trace with an
independently authored scenario expectation. It reads files and emits a JSON
report. It can check evidence for one encounter per scenario and an optional
Quartz loadout checkpoint.

```powershell
python tools/structured_gameplay_acceptance.py --expect tests/fixtures/structured-gameplay-sky2-expect.json --trace tests/fixtures/structured-gameplay-sky2-trace.json
python tools/structured_gameplay_acceptance.py --fixture-matrix
python tests/structured_gameplay_acceptance_tests.py
```

The fixture matrix covers every title in the pinned game-test profiles. The
scenario fixtures use invented save, scene, build, actor and encounter data.
Sky 2 exercises hostile target evidence and action attribution amid unrelated
actions. The two Sky fixtures also check Quartz slots and stock. Horizon and
several additional titles exercise movement. The expectation and event
documents are independent inputs. Every fixture also checks that an end
event for another encounter fails.

The installed `StructuredGameplayQA` component includes the files used by
`--fixture-matrix`. Its report lists each title's accepted authored scenario
and the rejection of a conflicting encounter end, with digests for the inputs
and profile register. Its mode is `fixture` and fresh acceptance is false.
The same matrix checks a separate action-history fixture under each title's
profile. It verifies repeated casts with interleaved HP effects and fails a
check that assigns a hit to the wrong cast. It also checks explicitly observed
damage and healing without an action, an unavailable expected source, and
a conflicting critical-hit flag.
The HP continuity fixture independently checks start and end HP for two
combatants. It catches a broken sequence that preserves the damage total.
The action outcome fixture checks explicit misses, evasions, full blocks and
immunities. The matrix rejects an outcome rebound to a repeated cast and rejects
an attempt identified as both an outcome and an applied HP effect.

The `fdk_mod_configuration` CTest exercises
[revisioned mod settings](lua-api.md#revisioned-mod-settings) with local data
files and fixture settings keyed by all eight profiles. Its coverage is
separate from accepting a structured gameplay trace or an applied loadout.

## Version 1 input contract

An expectation uses `format: fdkss.structured-gameplay.expectation` and
`version: 1`. Set `game`, `build_sha256` and `scenario`, then define the
known test `save`, expected `scene`, field observation, action `actor`,
`ability`, `target` and encounter `outcome` (`win`, `loss`, `escape`).
For the field observation, set `field` to either `{"kind":"hostile","target":"…"}`
or `{"kind":"movement","actor":"…","from":"…","to":"…"}`. Movement must cross
distinct scenario checkpoints.

A trace uses `format: fdkss.structured-gameplay.trace` and `version: 1` with
the same game, build and scenario. It declares a `mode`, a `producer`, and
a `session` unique to the capture run. Identifiers use ASCII letters, digits,
underscore, hyphen, period, colon or slash, up to 128 characters. The build
hash is 64 lowercase hexadecimal characters. Every event has a `kind`, an
integer `seq`, and the same `session` as the trace. Ordinals must be contiguous
in file order. Use one authoritative observation per required step, with any
additional registered actions confined to the same encounter.

| Event | Required observations |
| --- | --- |
| `game_launched` | A launch-only or active-gameplay trace supplies `process` and `observed_at` for comparison with an independent saved launch receipt. |
| `scenario_loaded` | `save` and `scene` match the expectation. In an active trace it follows launch. |
| `field_ready` | Observed `field` matches the expectation and follows save load. |
| `combat_started` | A positive start in the prepared field, with a stable `encounter` ID. |
| `combat_phase_changed` | Explicit `phase` with `id` and `mode`, an encounter ID, and an observation timestamp. |
| `combatant_changed` | Explicit `joined` or `retired` transition for a combatant instance `target` in the encounter, with an observation timestamp. |
| `action_registered` | Unique action occurrence `action`, start's `encounter`, `actor`, `ability`, and `target`. The event can also supply an observed `ability_name` or `trigger`. Each action falls inside the encounter window. Without `action_occurrence`, exactly one row must match the expected attribution. |
| `action_outcome_observed` | Explicit `result` of `miss`, `evaded`, `fully_blocked` or `immune` for an encounter-scoped `attempt`. Links an earlier registered `action` with its `encounter` and `actor`, and names the affected `target`. |
| `status_observed` | Explicit `transition` of `applied`, `refreshed` or `removed` for an encounter-scoped `status_instance`, a numeric `status_code`, a `target` and `observed_at`. An optional known `actor` is required when linking an earlier registered `action`. |
| `effect_applied` | Optional applied damage or healing. Links an earlier registered action in the same encounter and precedes encounter end. |
| `damage_absorbed` | Observed barrier reduction for an exact damage or full-block attempt, with `barrier`, `before`, `after`, `incoming_amount`, and `resolution`. |
| `hp_loss_observed` | Optional confirmed HP drop with unknown source. Supplies a unique `loss` ID, recipient, encounter, and before and after HP. |
| `resource_changed` | Optional observed EP or CP change. Supplies a unique `change` ID and links an earlier action in the same encounter. |
| `knockout_observed` | Optional explicit knockout occurrence. Supplies a unique `knockout` ID, encounter and target. An action link requires a matching earlier registration and source actor. |
| `revival_observed` | Optional explicit revival occurrence. Supplies a unique `revival` ID, encounter and target. Action links use the same checks as knockouts. |
| `encounter_ended` | Same `encounter` and an explicit matching `outcome`. |
| `quartz_loadout` | Optional `loadout` and matching `save` after the load. The expectation enables this checkpoint. |
| `quartz_preset_applied` | Optional saved operation with matching `save` and `preset`, an `operation` ID, an `observed_at` timestamp, and `before_sha256` and `after_sha256` capture digests. |

Set `action_occurrence` to a one-based position among registrations matching
the expected actor, ability, and target. This lets the harness select one
of several uses of the same ability in a fight. Any selected-action totals
and metadata checks use that occurrence.

To verify the encounter's action history, add `encounter_actions` to the
expectation. Each entry has `actor`, `ability`, `target`, and `effects`.
List entries in registration order. Each action's ordered `effects` list
contains `target`, `effect_kind`, `hp_before`, and `hp_after`. Use `[]` for
an action expected to have no HP effects. The trace supplies the occurrence
IDs and can interleave effects of several actions. The report retains those
IDs and sequence numbers for each checked registration and effect.
A conflict fails acceptance. A matching unsealed prefix or explicitly
unavailable HP telemetry leaves the history unavailable. See the independent
[expectation](../../tests/fixtures/structured-gameplay-action-history-expect.json)
and [trace](../../tests/fixtures/structured-gameplay-action-history-trace.json).

### Verify barrier absorption

Add `damage_absorptions` to the independent expectation in observation order.
Each row gives the one-based `registration`, `resolution` (`damage` or
`blocked`), and `ordinal` among that action's damage hits or full-block
outcomes, respectively. It also gives the `target`, the barrier instance ID
in `barrier`, its `before` and `after` values, and `incoming_amount`.
Use `encounter_actions` to check referenced damage hits and `action_outcomes`
to check referenced full blocks.

Each `damage_absorbed` observation supplies these barrier values together
with `attempt`, `action`, `actor`, `encounter`, `target`, and `observed_at`.
The attempt must link to the exact HP damage result or explicit full-block
outcome. Several distinct barriers can drain for one attempt. Each observed
reduction contributes once. For a damage hit, their sum plus the observed
post-barrier `resolved_amount` must equal the incoming amount. Effective HP
loss cannot exceed the resolved amount. For a full block, barrier reductions
must account for the entire incoming amount.

Missing resolved values, missing timestamps, and matching unsealed prefixes
leave coverage unavailable. Conflicting links, repeated consumption of one
barrier on an attempt, or inconsistent amounts fail. Details receives the
barriers as resource timeline rows and counts effective HP damage. Its
overkill calculation uses post-barrier resolved damage.

See the independent [expectation](../../tests/fixtures/structured-gameplay-absorption-expect.json)
and [trace](../../tests/fixtures/structured-gameplay-absorption-trace.json).

### Verify producer sequence continuity

Add `combat_streams` to an expectation when the producer exports its own
source ordinals. Each named stream supplies the `kinds` it counts and an
independently expected `records` count for the encounter. Every listed kind
must have its own scenario check and belong to one stream. Use zero to
require evidence of an empty stream.

The producer records `source_cursors` on `combat_started` and
`encounter_ended`. Each entry has an `epoch` and an `ordinal`. The start
cursor gives the last ordinal before the encounter and the end cursor gives
the last ordinal through the encounter. A tracked event supplies
`source_sequence` with its `stream`, `epoch`, and `ordinal`. These producer
counters cover the same event kinds throughout the interval. The trace's
ordinary `seq` numbers still order normalized records separately.

The harness checks boundary counts, epoch identity, and source ordinals
against each independently scoped stream. A skip, repeat, restart, or
conflicting count fails even when normalized order and damage totals match.
A missing cursor, an unannotated event, an explicitly unavailable event
kind, or a matching unsealed prefix leaves coverage unavailable when the
remaining observations agree. Verified source sequence metadata leaves the
Details event projection and meter totals unchanged.

See the independent [expectation](../../tests/fixtures/structured-gameplay-combat-streams-expect.json)
and [trace](../../tests/fixtures/structured-gameplay-combat-streams-trace.json).

### Verify combat phases

Use `combat_phases` alongside `encounter_actions` when the source observes
multiple phases of one encounter. Each expected phase gives its `mode`,
the one-based action `registrations` observed within it, and the `effects`
that landed there in observation order. Each effect names its original
`registration` and its one-based `ordinal` among that action's HP effects.
Together the expected phases cover every registration and applied HP effect
in the independent action history.

The source supplies `phase` with `id` and `mode` on `combat_started` and on
each `combat_phase_changed` event. Phase instance IDs are unique within the
encounter. Returning to a previous mode creates a distinct phase instance.
Mode labels are lowercase and may contain digits or hyphens after the first
letter. Phase boundaries, registrations, and applied effects follow observed
sequence. A hit after a phase change stays linked to its original action,
source, and ability. QA reports measured HP changes per impact phase.

Missing initial phase evidence, omitted boundary timestamps, declared
unavailable streams, and matching unsealed prefixes leave coverage
unavailable. A reused phase ID, wrong phase, or conflicting impact assignment
fails even if the encounter-wide totals match. Details shows the boundaries
as `combat-phase-` timeline rows with the phase instance ID. The meter totals
use the attributed damage and healing rows.

See the independent [expectation](../../tests/fixtures/structured-gameplay-combat-phases-expect.json)
and [trace](../../tests/fixtures/structured-gameplay-combat-phases-trace.json).

### Verify combatant instances

Use `combatant_lifecycle` to check encounters with reinforcements, summons,
or actors with the same display name. Its `combatants` array independently
specifies each instance's `id`, `name`, and `team`. Its `initial` array gives
the IDs present at combat start, and its `transitions` list gives each
expected `target` and `transition` in observation order.

The trace supplies the same metadata in its roster. Its `combat_started`
record carries `initial_combatants`, and timestamped `combatant_changed`
records describe which IDs joined or retired. Initial list order does not
affect the comparison. A replacement requires a distinct ID even if its
name and team match. Knockout and revival events are independent of roster
transitions. A delayed result can keep a retired source when it links to
that source's earlier action. New registrations and effect recipients must
refer to active instances. End HP checkpoints can retain the last value
for a retired instance.

Missing initial or roster observations, missing transition timestamps, a
declared unavailable transition stream, or a matching unsealed prefix
leave coverage unavailable. Known identity, team, sequence, or membership
conflicts fail. Details retains the roster IDs and shows `combatant-joined`
and `combatant-retired` timeline rows. Its damage meters keep same-name
combatants separate by ID.

See the independent [expectation](../../tests/fixtures/structured-gameplay-combatants-expect.json)
and [trace](../../tests/fixtures/structured-gameplay-combatants-trace.json).

### Verify action triggers

Use `action_triggers` alongside `encounter_actions` when the export identifies
which registered action triggered an assist, counter or follow-up. Each
expectation has the child's one-based `registration`, an earlier
`parent_registration` and a `relation` of `assist`, `counter` or `follow_up`.
The child registration carries `trigger` with the observed parent `action` ID
and `relation`. Each registration retains its actor, ability and target.

The harness checks exact occurrence IDs within the encounter. Assigning a
trigger to another cast of the same ability fails even when all hit totals
match. An earlier registration in the same encounter must precede the child
by sequence, and any observed time must agree with that order. A missing
expected link or a matching unsealed prefix leaves trigger coverage
unavailable. An empty `action_triggers` list expects no observed links.
Effects stay attached to the actor and ability of their own registration.

See the independent [expectation](../../tests/fixtures/structured-gameplay-action-triggers-expect.json)
and [trace](../../tests/fixtures/structured-gameplay-action-triggers-trace.json).

### Verify explicit action outcomes

Use an `action_outcomes` expectation to check the outcomes in observation
order. Each entry gives the one-based `registration` within all action
registrations, the registered `actor`, `ability` and `registered_target`,
the actual outcome `target`, and the expected `result`. A secondary target
can differ from the registered target. The report retains the original
action, attempt and event sequence.

Action outcome rows carry no HP or damage amount. A missed attempt and a
landed attempt can share an action and target. If an applied HP effect
supplies an `attempt`, that identifier must differ from every explicit
non-damaging attempt in the encounter. An incorrect result, action link,
or shared attempt fails. An interrupted matching prefix or a declared
unavailable outcome stream leaves coverage unavailable.

See the independently authored [expectation](../../tests/fixtures/structured-gameplay-action-outcomes-expect.json)
and [trace](../../tests/fixtures/structured-gameplay-action-outcomes-trace.json).

To check aggregate effects for one action, add `action_effects` to the expectation. Each row
specifies one `target`, `effect_kind` (`damage` or `healing`), positive
`count`, and total HP `amount`. An effect event carries `effect` (a unique
occurrence ID), `action`, `actor`, `encounter`, `target`, `effect_kind`,
`hp_before` and `hp_after`. The source actor and encounter must match the
registered action. Each effect can name a different recipient, including
secondary recipients of the same action. The evaluator sums effective HP
changes for the selected action and compares both amounts and event counts.
An expected zero requires an observed effect with unchanged HP. HP polls,
requested damage, and time proximity supply no effect attribution. The
Horizon effect fixture checks multi-hit damage, healing, a zero-HP effect,
and an interleaved action using invented telemetry.

A damage effect can carry `damage_class` (`physical`, `arts`, or `other`)
and a `damage_class_provenance` identifier from the observing producer.
An omitted class or an explicit `unknown` has no class provenance. To gate
classifications, add `action_damage_classes` alongside `action_effects`.
For each damage hit of the selected action, supply its `target`, exact
effective HP `amount`, and expected `damage_class` in observation order.
An unobserved required class is unavailable. A known class mismatch or a
difference in the ordered target and amount observations fails the check.

Use `unattributed_hp_loss` for an ordered list of expected HP drops with an
unknown source. Each entry supplies `target`, `hp_before` and the lower
`hp_after`. The matching `hp_loss_observed` events carry the same values plus
`loss` and `encounter`. They must occur after encounter start and before
encounter end. Actor, action, ability, and attributed damage metadata remain
unset. Missing producer support can be declared unavailable. An empty list
expects zero explicit loss events. Sampled HP changes alone supply no such event.

Use `unlinked_hp_effects` for an ordered list of explicitly observed damage
or healing whose action is unknown. Include the effect's `target`,
`effect_kind`, `hp_before` and `hp_after`. Include `actor` when its source is
known. The matching `hp_effect_observed` events supply the same fields plus
a unique `effect` ID and the enclosing `encounter`. Leave action and ability
fields unset. A missing expected source is unavailable. A different observed
source, HP change or recipient fails the check. Details keeps the action and
move unresolved. Damage contributes to the recipient's damage taken and to
the source's damage dealt when known. Healing to a party recipient with an
unknown source appears under Unknown source. Use `hp_loss_observed` for a
drop where only the HP change is known.

### Verify status transitions

Add `status_transitions` to the independent expectation in observation order.
Each row gives the `status_code`, `target`, `transition` and the one-based
`application` number among all status applications in the encounter.
Refresh and removal rows refer back to the application number. Include a
known `actor` and, for a linked action, its one-based `registration` among
the encounter's registered actions. The observing trace supplies the actual
action and status instance IDs. The status code is a nonnegative 32-bit
signed integer from the observation source.

Two instances may have the same code and target. Their lifecycle checks
use their distinct instance IDs. A refresh or removal must identify an
active instance with the same code and target. A removed instance cannot
be used again, and a linked refresh or removal may come from a different
actor than the original application.

The report records the time between the observed application and removal
in `duration_us`. A refresh leaves that clock anchored to the application.
An open instance has an unavailable lifetime even when an independently
expected sequence of transitions passes. A matching unsealed prefix,
missing required timestamps or attribution, or a declared unavailable
status stream leaves transition coverage unavailable. Conflicting identity,
chronology or a missing transition in a closed stream fails.

See the independent [expectation](../../tests/fixtures/structured-gameplay-status-expect.json)
and [trace](../../tests/fixtures/structured-gameplay-status-trace.json).

### Reconcile HP through an encounter

Use `hp_continuity` to supply independently expected `start` and `end` HP
for each tracked combatant, keyed by target ID. Also enable an independent
HP effect or loss check such as `action_effects` or `unattributed_hp_loss`.

```json
{"leader": {"start": 30, "end": 31}, "dummy": {"start": 18, "end": 3}}
```

The producer supplies two `hp_checkpoint` records per tracked combatant.
Each record includes `encounter`, `target`, `point` (`start` or `end`) and
`hp`. Place both inside the fight window, with the start before the target's
first HP change and the end after its last. The harness checks the snapshots
against the expectation and reconciles each intervening damage, healing and
unclassified-loss record in sequence order.

An incorrect checkpoint or a broken HP sequence fails the check. The report
lists any gap with the neighboring record sequence numbers and HP values.
Missing checkpoints, an open encounter and declared unavailable HP streams
leave continuity unavailable. If a declared missing stream could explain a
gap, the report retains the gap and leaves continuity unavailable. Details
uses the checked effect and loss records for replay.

A damage effect can also carry an independently observed `resolved_amount`.
The effective amount remains the observed loss from `hp_before` to `hp_after`.
To check resolved damage, add `action_resolved_damage` alongside `action_effects`.
List the selected action's damage hits in observation order, with the `target`,
effective `amount`, and expected `resolved_amount` of each. An expected `null`
requires that the resolved amount be unknown. Zero requires an explicit
observation. Missing required resolved damage reports unavailable. A different
observed resolved amount or an out-of-order target or effective amount fails.

For confirmed damage, an observing producer can supply `is_critical` as
`true`, `false`, or `null`. An omitted flag and `null` represent unknown
critical status. Include the flag on expected damage rows under
`encounter_actions` or `unlinked_hp_effects` to check it independently.
A confirmed flag that differs from the expectation fails with the affected
event sequence. A missing expected boolean leaves the check unavailable.
Details preserves the nullable flag alongside the observed HP amounts.

To check EP and CP, include an ordered `action_resource_changes` list in the
expectation. Each entry supplies the resource recipient `target`, `resource`
(`EP` or `CP`), and exact nonnegative observed `before` and `after` values.
The matching events carry the same fields plus `change`, `action`, `actor`
and `encounter`. The actor and encounter must match the prior action
registration, and recipients may differ from the action's primary target.
The report retains the signed `after` minus `before` delta. An unchanged
value requires an explicit observation. The listed values apply to the
selected action. Other observed changes must also have valid action links.
Declare `resource_changed` unavailable when the producer only supplies
unlinked resource samples.

To check these transitions, include ordered `knockouts` and/or `revivals` lists
in the independent expectation. Each row supplies a `target`, with optional
`actor` and `action` IDs. Omitted or null IDs expect unresolved attribution.
An empty list expects zero explicit observations of that kind. If the producer
lacks either event, declare that event kind unavailable. The harness checks
occurrence uniqueness within each kind and requires events within the encounter.
Healing from zero HP and damage to zero HP stay in the HP ledger.

A `revivals` entry can include `after_knockouts`, the exact number of earlier
explicit knockouts for that target in the encounter. Use this with a `knockouts`
expectation to verify chronology. For example, `after_knockouts: 1` puts a
revival between two expected knockouts of the same target. If the knockout
observations cannot be verified, the revival order is unavailable.

For Quartz, the expectation's `quartz_loadout` and the event's `loadout` contain
the numeric `char_id`, each ordered slot's numeric `item_id` and `level`,
and a `stock` object with decimal item IDs as keys and nonnegative counts as
values. All slots must match. Supply just the stock IDs relevant to the
expectation. An expected count of zero requires an observed zero. The optional
`acquisition_marks` object uses ordinary item IDs as decimal keys and boolean
values. A missing requested mark is unavailable. An observed opposite value
fails the checkpoint. An observed clear mark is `false`. The Quartz file tools support
[named presets](offline-assets.md#compose-a-quartz-preset) and
[before/after route checks](offline-assets.md#check-each-step-of-a-planned-quartz-route)
on existing Quartz exports.

The report returns the declared producer and mode, input SHA-256 digests, event
ordinals, and observed action identity. The encounter identity is scoped to
`(game, build_sha256, session, encounter)`. An action occurrence is scoped
to that encounter. A replay should retain the original session identity.

## Runs and coverage

| Mode | Meaning |
| --- | --- |
| `fixture` | Hand-authored telemetry for the evaluator and its consumers. |
| `replay` | Saved telemetry evaluated offline. |
| `supported_launch` | Checks a saved process binding. All gameplay steps are unavailable. |
| `active_gameplay` | Checks the saved process binding and gameplay sequence in the same session. |

The launch and gameplay modes describe the scope of the producer's saved
evidence. This offline tool always sets `fresh_live_acceptance` to false.
Authenticating the producer and verifying that an authorized harness ran
the actions belong to the collection workflow.

A trace may declare a step unavailable with an `unavailable` object mapping
event kind to a reason. Omit observations for those steps. An expected step
with no observation fails unless explicitly unavailable or blocked by an
unavailable prerequisite. A mismatching observation fails. Omit `--trace`
to report no producer evidence as unavailable. Exit codes are 0 for passed
in the declared mode, 1 for failed coverage, 2 for invalid inputs and 3 for
unavailable required coverage. A launch pass covers launch alone.

### Verify a saved launch binding

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --trace TRACE.json --launch-receipt LAUNCH-RECEIPT.json
```

Supply a separate receipt in either launch or active gameplay mode. Use
`format` equal to `fdkss.structured-gameplay.launch-receipt`, `version` equal to
`1`, and `game`, `build_sha256`, `scenario`, `producer`, and `session` matching
the trace. The packaged game profiles supply the expected executable build.

The receipt includes `launch_requested_at`, `observed_at`, and a `process`
object with integer `pid` and `creation_filetime`. The creation time is the
exact Windows FILETIME tick count. Preserve the integer when serializing it.
Both times carry a UTC offset and support up to six fractional-second digits.
The request must precede or coincide with process creation, and the observation
must follow or coincide with creation. The trace's launch event identifies the
same process using both fields and references the same observation time.

The report records the profile and receipt digests. With a launch marker and
no receipt, launch coverage is unavailable. An unpinned build or receipt
disagreement fails the launch check. An invalid receipt document is an input
error. Fixture and replay traces use their existing evidence paths.

Add `"gameplay_timing": {"max_elapsed_ms": 90000}` to the independent
expectation to check a bounded active-gameplay recording. Every gameplay event
must supply `observed_at` with a UTC offset. The check compares those times in
event order against the verified launch observation and the maximum elapsed
time. Equal timestamps are allowed. A regression, invalid timestamp or
event past the bound fails. Missing timestamps leave this coverage unavailable.
The same bound can cover a Loadouts-only trace. Existing expectations without
this field retain their original coverage.

## Connecting a supported producer

The documented attachment-based game tests and combat samplers provide historical
files for their respective receipt tools. An input edge, a resource delta, a
sampled active flag, or a recorder shutdown cannot fill the registered action
or explicit outcome fields. The [combat replay tools](combat-observations.md)
and [Sky 2 evidence audit](sky2-encounter-evidence.md) retain those observations
at their original scope.

Active acceptance needs a documented action/state interface that can load a
dedicated test save and execute the scenario. Its structured event export needs
the save and scene, verified movement or hostile identity, positive encounter
start, registered action with actor/ability/target, and explicit encounter end
with outcome, linked to one build and session. The Quartz path additionally
needs a supported preset operation and an independent slot and inventory export
to check its result. Run Sky 2 first and Horizon second when those prerequisites
are available. Reserve screenshots for ambiguity in the structured evidence.

Steam Timeline is a possible source of corroborating recordings. PH3 documents
area descriptions, battle boundaries and selected event markers for Daybreak I.
Horizon lists Steam Timeline support. Valve documents sending events to the
overlay, reviewing clips and exporting MP4 video. The reviewed documentation
does not specify a supported structured reader for the session identity,
registered action attribution, outcome or Quartz state this harness needs.
[Daybreak I patch notes](https://steamcommunity.com/app/2138610/announcements/)
[Horizon PC feature list](https://store.steampowered.com/app/3316940/The_Legend_of_Heroes_Trails_beyond_the_Horizon)
[Steam Timeline API](https://partner.steamgames.com/doc/api/ISteamTimeline?l=english)
[Steam Game Recording](https://store.steampowered.com/gamerecording)

### Review archived launch receipts

```powershell
python tools/game_test_report.py MATRIX.json --require-traces --launch-evidence | Set-Content -Encoding utf8 ARCHIVED-LAUNCH.json
python tools/structured_gameplay_acceptance.py --archived-launch-report ARCHIVED-LAUNCH.json
```

Run the first command from the checkout or an installation with
`LiveIntegrationTools`. The receipt auditor reads the saved matrix and linked
files and exports the recorded launch and process binding. The installed
`StructuredGameplayQA` tool accepts this compact report and checks the title and
build against the packaged eight-game profile register.

Each title reports archived launch coverage and any audited saved-field trace
references. Missing records are unavailable. Inconsistent records fail. The
report leaves fresh supported launch, active gameplay, Details, and Loadouts
unavailable and retains the archive and receipt digests for follow-up.

## Check a gameplay journal

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --trace-journal CAPTURE.jsonl --details-output NEW-REPLAY.json
```

A journal supplies the same independent expectation and event fields as a
JSON trace. It uses UTF-8 with one JSON object per line. Complete each
record with LF or CRLF.

- The first record is the trace header with
  `format: fdkss.structured-gameplay.trace-journal` and no inline `events`.
  Use `mode: fixture` for authored scenarios or `mode: replay` for recorded
  exports on an exact pinned build. Both modes cover combat scenarios.
- Use `mode: active_gameplay` for a saved active-gameplay export with a
  committed `game_launched` event as the first observation. Supply the
  separate `--launch-receipt` file to verify the pinned build and process
  binding. Every gameplay observation needs an offset-bearing timestamp in
  session order at or after launch. Active-gameplay journals can also use
  `scenario_scope: loadouts` for a saved Sky preset operation.
- Subsequent records carry the trace events in contiguous sequence order
  and keep the original session, encounter and action identities.
- The final record uses `kind: journal_end`, an integer `records` counting
  the event rows, and `payload_sha256` over the exact bytes of all previous
  lines including their terminators. The trailer marks completion of
  the file and provides an integrity check.

For an interrupted journal, the report retains committed observations and
counts the discarded bytes of any unterminated final line. An open encounter
keeps aggregate effect and transition checks unavailable while preserving
observed totals and rows. Invalid committed records, broken action links
and contradictions in the observed prefix fail. A complete encounter in
an unsealed file can pass its individual coverage checks. The journal's
overall status is still unavailable and Details output requires a valid
trailer. The report includes the hash of the full input and of the
committed payload. Replay runs leave fresh gameplay and launch
coverage unavailable.

A saved active-gameplay journal with no receipt or missing timestamps leaves
coverage unavailable. A conflicting binding or regressing timestamp fails.
Reports retain the receipt digest and whole-journal timing check. The
optional expectation time limit still applies to the selected scenario.
Fresh live acceptance remains false.

### Seal a completed producer journal

```powershell
python tools/structured_gameplay_acceptance.py --seal-gameplay-journal SEAL.json --journal-output SEALED.jsonl
```

A producer can write the header and event records and leave the completion
trailer to the harness. Use this manifest for one finished capture:

```json
{
  "format": "fdkss.structured-gameplay.journal-seal",
  "version": 1,
  "journal": "capture.jsonl",
  "journal_sha256": "<full capture SHA-256>",
  "encounters": {
    "fight-1": {"expectation": "fight-1-expectation.json", "sha256": "<expectation SHA-256>"}
  }
}
```

Paths are relative to the manifest. Include every observed encounter ID
and an independent expectation for each, up to 32 encounters. The source
uses one initial save and scene load followed by one or more field and
combat windows. A Quartz snapshot before the first field event belongs to
the first window. Each window requires an explicit matching encounter end.
For active gameplay, the launch observation precedes the save load. Include
`"launch_receipt": {"path": "launch.json", "sha256": "<receipt SHA-256>"}`
in the seal manifest. The seal check verifies the receipt pin, launch
binding and timestamps across all committed records before publishing.

For a Sky Quartz operation in a combat journal, the expectation for the
containing window includes `quartz_application`. A preset operation before
the first field observation goes with the first window. Each window
includes operations from its field observation up to the next field
observation. Use a unique operation ID within the journal.

For a Loadouts-only journal, replace the manifest's `encounters` field with
a single `loadouts` entry. Each entry that verifies an operation supplies
the before and after files as `quartz_captures` and their ordered digests as
`input_sha256.quartz_captures`. Optional authored preset and route files use
the same fields as the [Details batch](#combine-accepted-encounters-in-one-replay),
with pins for each supplied file. The copied tables use their title's table
pins. A single-character operation entry can use this structure.

```json
{
  "loadouts": {
    "expectation": "loadouts-expectation.json",
    "sha256": "<expectation SHA-256>",
    "quartz_captures": ["before.json", "after.json"],
    "input_sha256": {"quartz_captures": ["<before SHA-256>", "<after SHA-256>"]}
  }
}
```

The tool preserves the source bytes, publishes a new file with the verified
trailer, and reports the full output digest for the Details batch. The seal
covers file integrity and the checked observations.

An unterminated record, pending combat start, open encounter, or missing
expected window leaves publication unavailable. Changed digests, an unexpected
encounter, and known contradictions fail the gate. The original capture remains
available to review with `--trace-journal`.

## Check existing structured exports

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --combat-log COMPACT-LOG.json
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --combat-journal-replay SEALED-REPLAY.jsonl
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --quartz-export CAPTURE.json
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --quartz-route PREVIEW.json BEFORE.json AFTER1.json AFTER2.json --quartz-tables COPIED-TABLES
```

Each option accepts one export and uses replay mode. Use the exact pinned
build in the expectation. The compact combat replay uses the
[CombatObservation validator](combat-observations.md#replay-a-combatobservation-export)
and reports sampled windows, retained states, drops and stream availability.
A conflicting build is refused. If an early export omits the build hash, the
build match is unavailable. A compact file lacks the session linkage and
attribution required by the gameplay scenario, so the scenario returns
unavailable even when sampled windows opened and closed.

For longer recordings, `--combat-journal-replay` uses the
[sealed replay verifier](combat-observations.md#record-a-longer-session-in-fdksslog).
It checks the footer and digest and reports stream and sampled-boundary
counts. A valid seal verifies the recorded data. The same scenario identity,
attribution and outcome gaps remain.

Use `--archived-details-replay REPLAY.json --replay-sha256 SHA256` to audit an
already projected Details version 2 replay from its independently recorded
file digest. The audit uses the archived setter effects and action anchors in
that file. It reports measured HP changes, verified links for measured damage,
and unavailable source, ability, or outcome evidence. An effect anchor
establishes a link within the archived replay. Registered gameplay actions
and the same-session launch check require a supported gameplay trace.

Use the [sampled resource replay](combat-observations.md#replay-sampled-resource-changes-in-sora2-details)
for sealed player journals from both Sky builds, both Daybreak builds and
Horizon, or sealed party HP journals from both Nordics builds. The pinned
Details reader verifies the resource timeline in schema 3. The Nordics
replay lists changes with exact integer endpoints and counts omitted
changes. Sampled changes preserve the original game, build and session
and leave action attribution and encounter outcome unavailable.

### Replay timestamped Kyoto HP samples

```powershell
python tools/structured_gameplay_acceptance.py --timed-hp-replay SEALED.jsonl --resource-timing TIMES.json --details-output NEW-REPLAY.json
```

The resource timing receipt uses format
`fdkss.structured-gameplay.resource-timing` and version `1`. It supplies
`game`, `build_sha256`, the stable capture `session`, `origin` (`fixture` or
`recorded`) and `journal_sha256` from the verified sealed journal footer.
Record the `samples` array in increasing delivery order. Each entry supplies
the global CombatObservation resource row `order` and its independently
recorded `observed_at` timestamp with a UTC offset. Include unavailable
resource samples. Activity rows keep their own scope and need no entry.

The report keeps untimed Kyoto journals readable and leaves timed playback
unavailable when the receipt or any sample time is missing. A wrong journal
pin, time for a non-resource row or regressing time fails the join. Successful
replay retains exact integer HP and maximums, including values beyond
Float32 precision. A read gap or new selection scope starts a new baseline.
The replay preserves recorded order and supplies no action, outcome or live
coverage. Existing archived Kyoto fixtures lack the required timing receipt.

Use `--combat-corpus MANIFEST.json` to check exact-build replay coverage across
the pinned titles in one run. A version 1 manifest has format
`fdkss.structured-gameplay.combat-corpus` and an `entries` list. Each entry
supplies `game`, `path`, `kind` (`compact` or `sealed`), `origin`
(`fixture` or `recorded`), and `sha256`. Relative paths are resolved from the
manifest folder. For compact exports, hash the file. For sealed replay exports,
use the payload SHA-256 checked against the footer. The report rejects duplicate
digests and groups verified results by title and declared origin. Missing inputs
or missing build hashes leave coverage unavailable. Invalid exports, mismatched
pins and mismatched digests fail the audit. Passing requires a verified export
for every title and covers replay of the supplied observations. The report
keeps action attribution, encounter outcome and active gameplay unavailable.

The Quartz replay compares a documented
[Sky loadout capture](offline-assets.md#compose-a-quartz-preset)
with the independent `quartz_loadout` expectation. The title, build, character
and slot count must agree. The report lists slot and stock differences. A
missing requested stock count is unavailable, and a known difference fails.
When the expectation requests acquisition marks, the replay compares them with
the capture's inventory `acquisition_mark` fields and reports missing and
different flags separately from stock counts.
A match passes the `quartz_export` assessment. Scenario coverage remains
unavailable because the file does not link to a gameplay session or record
the preset operation.

### Check a copied-save Quartz comparison

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --quartz-saved-comparison COMPARISON.json
```

Supply the existing [copied Sky save comparison export](offline-assets.md#compare-stored-loadouts-across-two-copied-sky-saves).
The `sky_saved_quartz_comparison` expectation includes the independent
`before_sha256` and `after_sha256` copy identities and a `characters` object
keyed by decimal character IDs. Each value is the ordered list of expected
slot changes. A change supplies `index`, `before_item`, `after_item`,
`before_level`, and `after_level`. An empty list expects an observed, unchanged
character. Additional stored characters must be unchanged. Missing expected
characters and ambiguous duplicate records are unavailable. Observed additions,
removals, and conflicting slot changes fail. A different copy identity invalidates
the input.

The optional `stock` expectation maps decimal item IDs to `before` and `after`
objects with independent `count` values and optional boolean `acquisition_mark`
values. A missing requested count or mark is unavailable. A conflicting observed
value fails. The gate checks the documented JSON export and performs no save
reads. The report covers stored outcomes and has no linked gameplay session.

For a planned exchange, optionally add `conserve_stock` with a list of
distinct ordinary item IDs already tracked in `stock`. Across all paired
stored characters, adding an item to an equipped slot increases its equipped
count and removing it decreases that count. For each tracked ID, the equipped
and inventory count deltas must sum to zero. A nonzero sum fails even when
individual slot and stock observations agree with the expectation. Missing
counts or unpaired character records make the balance unavailable.
Acquisition marks retain their separate comparison. This checks net quantities
across the two copies. The report does not identify the sequence of transfers.

Use `--quartz-route` to combine the
[Quartz route verifier](offline-assets.md#check-each-step-of-a-planned-quartz-route)
with the independent final `quartz_loadout` expectation. Supply a compatible
saved preview, the initial capture, and one capture after every planned step
in order. Use the pinned copied English item table for the selected Sky title.
Component installations need both `StructuredGameplayQA` and
`OfflinePeerTools`.

The route report retains per-step slot and stock checks, absolute planned stock
at each step, the process comparison, the independent final comparison, and
the SHA-256 hashes of the plan, captures and table. A known route or final
difference fails. Missing required stock or process identity is unavailable.
Conflicting known process identities invalidate the inputs. A pass applies to
the recorded route and final configuration. Gameplay-session coverage
remains unavailable.

Add `--quartz-restored RESTORED.json` to check the round trip. The
expectation must also supply `quartz_initial_loadout`, with the same shape
as `quartz_loadout`. It defines the initial equipment, requested stock and
optional acquisition marks independently of the captures. Supply the restored observation as a distinct
file. The original and restored captures must each match the baseline.
The restoration comparison checks counts and
acquisition marks for every ordinary item involved in the route, plus
ordinary item IDs requested by either expectation. A clear acquisition
mark is an observed `false`. Missing marks, counts or process identity
leave coverage unavailable. A known mismatch fails. The captures establish
the recorded forward route and restored end state. They do not describe the
intermediate steps taken to restore the loadout.

### Verify a saved Sky Quartz preset application

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --trace TRACE.json --launch-receipt LAUNCH-RECEIPT.json --quartz-application BEFORE.json AFTER.json
```

For either pinned Sky layout, add `quartz_application` to the expectation.
It names the `preset` and supplies independent `before` and `after` loadout
expectations for the same character, using the `quartz_loadout` shape.
Use the existing Sky Quartz JSON export for each capture. Each capture also
supplies the observed `save`, `session`, `process`, and `observed_at`.

The active-gameplay trace includes the saved preset operation and its two
capture digests. Give the scenario load an `observed_at` timestamp as well.
The harness checks the receipt-bound process identity, the expected save and
session, and the order of launch, load, before capture, application, and after
capture. The before and after captures must strictly bracket the operation.
It compares all selected slots, stock counts, and requested acquisition marks.
Missing required evidence is unavailable. Conflicting capture bindings,
operation digests, or observed values fail. This check reads saved exports
and reports their coverage. Execution requires a supported producer.

For a sealed journal, use `--trace-journal CAPTURE.jsonl` in place of
`--trace TRACE.json`. The remaining options and independent capture checks
are the same.

To verify the authored configuration as well, set `quartz_application.preset_sha256`
in the independent expectation and include `preset_sha256` on the saved operation.
Both refer to the bytes of the same preset file produced by the
[Sky preset planner](offline-assets.md#compose-a-quartz-preset).

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --trace TRACE.json --launch-receipt LAUNCH-RECEIPT.json --quartz-application BEFORE.json AFTER.json --quartz-preset PRESET.json --quartz-tables COPIED-ENGLISH-TABLES
```

The harness checks the authored item IDs against both the independent expectation
and the observed final slots. The preset's original authoring-base digest is retained
as provenance so a named preset can be reused from a different starting loadout.
For each ordinary Quartz touched by the recorded slot changes, the difference in
equipped copies plus the difference in observed stock must equal zero. The check
uses the pinned English item table from `OfflinePeerTools` and covers the selected
character and inventory. Unknown items and missing counts leave stock conservation
unavailable. A nonzero net change fails even when the independent captures match
their explicit slot and stock expectations.

### Verify a saved Sky party loadout exchange

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --trace TRACE.json --launch-receipt LAUNCH-RECEIPT.json --quartz-application BEFORE.json AFTER.json --quartz-party-preset FRONT.json --quartz-party-preset SUPPORT.json --quartz-tables COPIED-ENGLISH-TABLES
```

Use the same `quartz_application` expectation and `quartz_preset_applied` trace
event. In the expectation, supply `members` keyed by decimal character ID.
Each member has its own `preset_sha256` and `before` and `after` slot arrays.
The top-level `before` and `after` under `quartz_application` hold the shared
`stock` and optional `acquisition_marks` expectations. On the trace event,
record the individual preset digests in `member_preset_sha256` using the same IDs.

Each phase uses format `fdkss.quartz-party-capture`, version `1`, and
`atomic: false`. It carries the usual game, build, save, session, process and
timestamp fields, one `members` map with the observed indexed slots, and one
shared `inventory` array. Supply one authored preset file per member. The
verifier matches the files and observed slots by character ID, then sums the
equipped deltas across the whole party before comparing the shared inventory.
The report covers the before and after configurations. Individual transfer
order remains unavailable. Missing members, presets, or affected counts leave
coverage unavailable. Conflicting observations or unexpected members fail.

### Preflight a Sky party preset transfer

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --quartz-party-preflight BEFORE.json --quartz-party-preset FRONT.json --quartz-party-preset SUPPORT.json --quartz-tables COPIED-ENGLISH-TABLES
```

Supply the party expectation, an initial saved party capture, and the authored
presets. The command checks the preset digests, initial slots, and shared
inventory. It uses the pinned English item and Orbment tables from
`OfflinePeerTools` to evaluate the receiving character's slot restrictions,
level and duplicate groups, the incoming count, and the outgoing stack capacity.
One projected stock is shared across all characters and steps.

A passing plan lists an order of direct replacements and temporary removals
in the slots that the presets change. For a swap with full stacks, the party
expectation can also list `buffer_slots` under `quartz_application`, using
`{"char_id": 0, "index": 2}` for each permitted slot. Each buffer slot must
be empty in the initial and desired loadouts. If the original search
cannot place the presets, the planner may temporarily place a Quartz from
an affected stack into a declared buffer. It checks the same compatibility
and stock rules and ends with every buffer empty.

Each search checks up to 8,192 states. Missing inputs or reaching a search
or route length limit leave feasibility unavailable.
A failed plan reflects a known incompatibility, shortage, or exhaustion of
the supported step choices. The plan describes saved inputs and projected
actions. The receipt-linked party application check verifies observed results
separately.

### Verify each step of a saved Sky party route

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --quartz-party-route PLAN.json BEFORE.json STEP1.json STEP2.json --plan-sha256 SHA256 --quartz-tables COPIED-ENGLISH-TABLES
```

Use the saved passing preflight report and its independently recorded file
digest. The initial capture must match the file used by that plan. Supply
one saved party capture after each step, in order. The verifier checks
the pinned build, preset digests, copied tables, save, session, process
identity, and timestamps. Each observed step must change the selected
character's slot without changing other equipment or any slot level. It
also checks the shared inventory delta and projected counts and compares
the final configuration with the independent expectation.

A missing phase, character, or required stock count leaves coverage
unavailable. Equal timestamps leave that pair's order unavailable. A
known slot, stock, identity or order conflict fails the route. This
verification runs on saved observations.

### Preview or verify a party rollback

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --quartz-party-route PLAN.json BEFORE.json STEP1.json STEP2.json --plan-sha256 SHA256 --quartz-tables COPIED-ENGLISH-TABLES --quartz-party-rollback
```

Supply the initial capture and only the consecutive forward steps you have
observed. The rollback preview checks those replacements in reverse order
against the copied slot rules, shared stock and captured loadout at each
phase. Its report identifies the latest verified capture by SHA-256. It
withholds the proposed steps when a forward capture conflicts, a required
value is missing, or a reverse replacement fails compatibility.

To verify an observed rollback, add the return captures after
`--quartz-party-rollback`, one per reverse step. Each must follow the
preceding capture in the same save, session and process. The final capture
must match the independent initial slot and stock expectations, including
any requested acquisition marks. Missing return phases leave verification
unavailable. The report keeps the forward-route status visible and records
whether the rollback was previewed or verified. This is a file-only check.

### Bind a verified route to the saved party application

Set `quartz_application.route_plan_sha256` in the expectation to the
independently recorded plan digest. The `quartz_preset_applied` event must
record the same `route_plan_sha256` and an ordered `route_capture_sha256`
array for the intermediate captures. Its existing `before_sha256` and
`after_sha256` bind the first and last captures.

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --trace TRACE.json --launch-receipt LAUNCH-RECEIPT.json --quartz-application BEFORE.json AFTER.json --quartz-party-preset FRONT.json --quartz-party-preset SUPPORT.json --quartz-tables COPIED-ENGLISH-TABLES --quartz-party-route-evidence PLAN.json STEP1.json
```

For a two-step route, supply one intermediate file and use the final
capture as the observation after step two. Supply the plan alone and
record an empty intermediate array when there are no intermediate steps.
The check reuses the application endpoints for the route audit. Scope,
preset or digest conflicts and observed route failures prevent acceptance.
Missing requested route evidence leaves the application unavailable even
when its final slot and stock checks pass.

### Verify a Loadouts-only scenario

For a preset operation outside combat, set `scenario_scope` to `loadouts`
in the expectation and in the trace or journal header. Supply the pinned title and build,
expected save and scene, and the `quartz_application` expectation. The
receipt-bound trace supplies `game_launched`, `scenario_loaded`, and
`quartz_preset_applied`. The same before and after captures, authored
presets, copied tables, and optional route evidence apply.

In this scope, omit the actor, ability, target, field, outcome, and other
combat expectations. The report marks combat coverage unavailable and
records the application result separately. The default scope remains
`combat` for the encounter and combined workflows.

## Preview an authored Daybreak Quartz preset

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --daybreak-quartz-preset PRESET.json --quartz-tables COPIED-ENGLISH-TABLES
```

Use both the `StructuredGameplayQA` and `OfflinePeerTools` components.
The expectation must name the executable digest from the packaged game
profile for Daybreak I or Daybreak II. The same check applies to party stock
acceptance. The preset selects item IDs from the
[pinned catalog](offline-assets.md#daybreak-quartz-catalogs):

```json
{
  "format": "fdkss.daybreak-quartz-preset",
  "version": 1,
  "game": "daybreak1",
  "name": "Guard",
  "lines": {"weapon": [3700], "shield": [3701], "drive": [], "extra": []}
}
```

For this case, include the following object under `daybreak_quartz_preset`
in the standard expectation for the same title:

```json
{
  "name": "Guard",
  "lines": {"weapon": [3700], "shield": [3701], "drive": [], "extra": []},
  "base_elemental_amounts": {
    "weapon": {"earth": 2, "water": 0, "fire": 0, "wind": 0, "time": 0, "space": 0, "mirage": 0},
    "shield": {"earth": 4, "water": 0, "fire": 0, "wind": 0, "time": 0, "space": 0, "mirage": 0},
    "drive": {"earth": 0, "water": 0, "fire": 0, "wind": 0, "time": 0, "space": 0, "mirage": 0},
    "extra": {"earth": 0, "water": 0, "fire": 0, "wind": 0, "time": 0, "space": 0, "mirage": 0}
  },
  "available_stock": {"3700": 1, "3701": 1},
  "shard_skills": [
    {"line": "weapon", "skill_id": 100, "base_requirements_met": true,
     "requirements": {"earth": 2, "water": 0, "fire": 0, "wind": 0, "time": 0, "space": 0, "mirage": 0}}
  ]
}
```

The check sums the stored base amounts for the authored choices and counts
required copies across all four lines. With an independent `lines` expectation,
it also compares the exact ordered item IDs in each authored list. This catches
substitutions between distinct Quartz with identical base elemental amounts.
A shortage or a difference in name, expected IDs or base sum fails. An omitted
required stock count is unavailable, and an explicit zero is a known count.
Stock counts come from the scenario's author. The `line_restrictions` report
checks each item against its [documented lines](offline-assets.md#xipha-item-line-restrictions).
A forbidden line fails even if the base totals and stock agree. A conflicting
item line rule leaves coverage unavailable. Both copied English builds have one 20-byte `OrbmentSlotData`
record. `QuartzLineParam` contains 80 records in Daybreak I and 120 in
Daybreak II, each 40 bytes. The registered schemas retain these records
as raw bytes. Eligibility needs a documented same-title field layout and
an independent observation of the slot or line rule.

The optional `shard_skills` expectation compares an authored line's base amounts
against the seven stored requirements for a named skill. Each check identifies
the line and numeric skill ID and supplies independent requirements and the
expected result of the base comparison. The report includes the skill name,
per-element shortfalls and pinned `t_shard_skill.tbl` and schema identities.
Use the copied English skill table for the selected game. A missing table
leaves this check unavailable and a different table hash is invalid input.
The comparison uses the line named in the expectation. Skill upgrades,
activation and gameplay-session checks require separate evidence.
[NIS America's Xipha guide](https://thelegendofheroes.com/daybreak/system/xipha)

### Check indexed Xipha slots

The same preset commands can check explicit slot placement in Daybreak I,
Daybreak II and Horizon. Add `slot_indices` to the preset. It maps the four
line names to arrays of zero-based indices, one per ordered item in `lines`.
Add these fields to the independent preset expectation, or to each relevant
member of a party expectation.

- `lines` and `slot_indices` contain the expected ordered items and slots.
- `slot_layout` maps each line to its ordered slot records. Each record has
  `state` set to `open`, `locked` or `unknown` and `element` set to
  a known element, `null` for an unrestricted slot or `unknown`.
- `slot_adjusted_elemental_amounts` contains the expected totals for all seven
  elements on each line, including the exclusive-slot multiplier.

Include the copied `t_quartz_line.tbl` to evaluate bonuses on selected
exclusive slots. An Earth-exclusive slot rejects a Fire Quartz even when its
secondary values include Earth. A compatible Quartz contributes twice its
base values in that slot. The report records each placement and the resulting
totals under `slot_checks`. A locked slot, an unavailable index in a supplied
line or an incompatible affinity fails. Unknown state or a missing required
multiplier leaves coverage unavailable.

Add `slot_requirements_met` to a Shard Skill expectation to check whether the
adjusted totals meet its stored requirements. Keep `base_requirements_met`
for the base comparison. The harness uses the supplied layout. The current
unlock state and actual skill activation need separate game evidence. The
[indexed planner](#draft-indexed-xipha-placements) can
draft a preset for a supplied layout.

Horizon has separate [read-only Shard Skill and Quartz catalogs](offline-assets.md#horizon-shard-skill-catalog).

### Check Xipha equip limits

Supply `equip_limits` on a single preset expectation or on each applicable
party member. `covered_items` gives the Quartz IDs for which the independent
evidence establishes the complete set of applicable limits. `groups` maps
rule IDs to `items` and `max_equipped`. A rule counts every equipped item in
its group across all four lines of that character. Groups may overlap. A
covered item outside the groups has no supplied limit.

Suggestions reserve the starting items against these rules and apply the
remaining limits across each character's target lines. Loose inventory is
still shared across the party. Exceeding a known limit fails. A relevant
item outside `covered_items`, or `equip_limits: null` when the check is
requested, leaves coverage unavailable. The suggested preset passes the
same independent limit checks before publication.

Supply the same `equip_limits` field on a member of a saved Xipha exchange
expectation to check each before, after, interrupted, or restored snapshot.
The harness verifies the supplied rules. Actual in-game rules require a
supported source of character-scoped evidence.

### Verify saved Xipha slot and stock changes

Use independently authored slot and stock expectations to check two saved
snapshots for Daybreak I, Daybreak II or Horizon. Each snapshot covers the
same declared set of one to sixteen characters. Stock counts describe loose
Quartz in one shared inventory. Both sources use the exact pinned build.

```powershell
python tools/structured_gameplay_acceptance.py --expect exchange-expect.json `
  --xipha-quartz-exchange snapshots.json --quartz-tables copied-table-folder
```

Add `xipha_quartz_exchange` to the gameplay expectation. Set `session` to the
expected capture session and key `members` by stable character ID. Each
member supplies `slot_layout` and two full slot maps, `before` and `after`.
Each map has the `weapon`, `shield`, `drive` and `extra` arrays. The position
in the array is the zero-based slot index. Use a numeric Quartz ID for an
occupied slot and `null` for an observed empty slot. Supply `before_stock`
and `after_stock` as maps from Quartz ID strings to counts. Include every
item on a changed slot even when a party transfer uses zero loose stock.

The snapshot export has `format: "fdkss.xipha-quartz-exchange"`, `version: 1`,
`game`, `build_sha256`, and `before` and `after` objects. Each phase records
its `phase`, `session`, distinct `capture_id` and UTC-offset `observed_at`.
Its `members` map holds the observed slot maps and `stock` holds observed
loose counts. Omit an unobserved count or use `"unknown"` at an unread slot.
Use `--horizon-japanese-item-table` to supply the pinned optional Horizon
item evidence.

The report checks exact slots in both phases, their supplied layout rules,
and shared stock changes against the net Quartz equipped across the declared
members. Missing evidence or tied capture times leave coverage unavailable.
Known differences, reversed timestamps, reused capture IDs or a nonzero net
Quartz change fail the comparison. A pass verifies the recorded snapshots
against the authored intent. Live application requires evidence from a
supported operation.

#### Bind the exchange to a selected preset

Supply the original indexed preset with `--xipha-preset selected.json` and
add its independently recorded `preset_sha256` to `xipha_quartz_exchange`
in the expectation. The regular indexed planner's single and party outputs
can both be used. For a single preset, also identify its recipient with
`preset_member`. A party preset supplies the IDs in its `members` map.

The verifier expands the preset's indexed placements across the supplied
layout and matches every slot against the independent `after` arrays.
Members outside the preset keep all their `before` slots. The saved exchange
must still pass its separate slot, session, chronology and shared stock
checks. Missing preset evidence leaves the check unavailable. Changed bytes,
a different slot, or a change to a member outside the preset fails.

In a mixed Details batch, put the preset path in `xipha_preset` on the
`xipha_quartz_exchange` entry. You can also pin that path under
`input_sha256.xipha_preset` in the batch manifest.

#### Verify restoration after an interrupted exchange

Add `recovery` to the `xipha_quartz_exchange` expectation. Its `slots` map
contains the independently expected interrupted slot maps for every declared
member. Its `stock` map gives the expected loose counts at that point.
Keep `members[].after` and `after_stock` as the intended preset outcome.
Any supplied indexed preset is still checked against that intended outcome.

The snapshot export supplies `before`, `interrupted` and `restored` in the
same capture session, with three distinct capture IDs and increasing
timestamps. Use the matching phase name inside each snapshot. The restored
snapshot is checked against the independent `before` slots and stock. Include
explicit counts for every item moved on either leg. `stock_by_phase` reports
conservation from baseline to interruption, interruption to restoration,
and directly from baseline to restoration. An item lost and later recovered
still fails if either intermediate balance is wrong. Missing captures or
counts leave coverage unavailable, while known conflicts still fail.

The command and mixed batch fields are the same as for a saved exchange.
A passing recovery verifies the recorded intermediate and restored state.
Forward application remains unavailable in this scenario.

#### Bind the snapshots to a saved gameplay session

Add `launch_receipt_sha256` to the `xipha_quartz_exchange` expectation and
pass the matching saved receipt with `--launch-receipt`. Every snapshot
supplies its observed `save`, `scene`, and `process` with `pid` and
`creation_filetime`, alongside its own session and timestamp. The verifier
checks the pinned receipt's game, build, scenario and session and matches
the snapshot process to the receipt. Snapshot times must follow or equal
the launch observation. Missing observations or receipt evidence leave
the session binding unavailable. Conflicting values fail. Slot, stock and
recovery checks still apply.

To require that a Details replay and a Xipha exchange belong to the same
recorded session, add `session_links` to the batch manifest. Each link has
one-based `combat_entry` and `loadouts_entry` indexes. Use a saved
active-gameplay trace or journal for the combat entry and place the same
`launch_receipt` on both entries. The combat scene load needs its own
`observed_at` timestamp. Both entries must agree on the build, session,
scenario, save, scene, process and exact launch receipt bytes. Exchange
snapshots must occur at or after the observed load.

A failed or unavailable link withholds the batch replay even when the two
entries pass independently. A passing link verifies saved evidence.

#### Verify a saved preset operation receipt

Add `operation` with the expected `id` and independently recorded `sha256`
to the `xipha_quartz_exchange` expectation. Pass the matching file with
`--xipha-operation` along with the pinned preset and launch receipt. The
operation export uses `format: "fdkss.xipha-quartz-operation"` and
`version: 1`.

- `operation` names the observed ID. `outcome` is `applied` for a completed
  forward operation or `restored` for a verified recovery.
- `game`, `build_sha256`, `scenario`, `session`, `save`, `scene`, and `process`
  bind the operation to the receipt-verified capture session.
- `preset_sha256`, `launch_receipt_sha256`, and `exchange_sha256` bind the
  complete saved files. `capture_ids` maps each phase to its observed capture ID.
- `started_at` and `finished_at` are timestamps with UTC offsets between the
  before and final snapshots. A recovery also supplies `interrupted_at`
  before the interrupted snapshot and `rollback_started_at` afterward.
  Ties between a capture and an operation boundary leave ordering unavailable.

A matching forward receipt reports saved application coverage. A matching
recovery reports the `restored` outcome and leaves forward application
unavailable. Missing receipt or supporting observations leave coverage
unavailable. Conflicting pins, identity, outcome, snapshots or chronology fail.

Use `xipha_operation` as the receipt path in a mixed batch. The optional
batch `input_sha256.xipha_operation` supplies a second file pin. Refer to a
single operation entry from each applicable session link. Reusing its ID
in multiple entries for one session withholds the batch replay. The verifier
reads saved evidence. Fresh acceptance still requires a supported producer.

#### Verify each recorded Xipha route step

Use `xipha_quartz_exchange.route.forward` in the independent expectation
to declare the ordered slot changes from `before` to `after`. For a recovery,
declare the changes from `before` to `interrupted` in `forward` and the changes
from `interrupted` to `restored` in `rollback`. Each expected step has an
`id` unique within the exchange, a `member`, a `line`, a zero-based `index`,
and `from_item` and `to_item` values. Use a numeric Quartz ID or `null` for
an empty slot. A step must change the slot. An optional `route.stack_limits`
map supplies independent loose stack limits by Quartz ID for returned items.
When the map is supplied, every returned item needs a limit to verify the
route.

The exchange export supplies `route.forward` and, for a recovery,
`route.rollback`. Each leg lists `{"id": "step-id", "snapshot": {...}}`
in step order for all steps before the terminal step. Use snapshot phases
`forward-1`, `forward-2` and `rollback-1` with one-based numbering within
each leg. The existing `after`, `interrupted` or `restored` snapshot supplies
the terminal observation. Use an empty array for a leg with zero or one step.
Use an empty object in the position of any missing intermediate observation
if later observations are available.

Each intermediate snapshot uses the same party and stock fields as an
endpoint, with its own capture ID and timestamp. Supply the session binding
fields when a launch receipt is pinned. The verifier compares each capture
to the projected party state, checks slot rules and stock conservation at
each transition, and checks the projected endpoint against the independent
expectation. With a preset operation receipt, forward captures must follow
the operation start and precede finish or interruption. Rollback captures
must fall between rollback start and finish. The exchange digest covers all
of these intermediate captures.

Known conflicts fail the route even when its final slots and stock match.
Missing intermediate evidence or an unresolved timestamp tie leaves route
coverage unavailable. Both outcomes withhold mixed replay output.

#### Preflight an indexed Xipha preset

```powershell
python tools/structured_gameplay_acceptance.py --expect exchange-expect.json `
  --xipha-quartz-preflight baseline.json --xipha-preset preset.json `
  --quartz-tables copied-table-folder
```

Use the saved exchange format with only its `before` snapshot. The independent
exchange expectation supplies full before and target slots, before and after
loose stock, and the selected indexed preset's `preset_sha256`. For preflight,
omit any recorded operation or recovery. Use `route.stack_limits` to supply
the limit of each loose stack that a changed slot can return Quartz to. Supply
`--launch-receipt` when the baseline expectation pins a launch receipt. Horizon
also accepts `--horizon-japanese-item-table`.

The planner checks the baseline and the preset against the independent
expectations, then searches for an order across the party's changed slots.
Each projected step can clear a slot, fill it, or replace its item with the
target item. The planner uses shared stock, copied line restrictions, supplied
slot layouts, and any declared per-character equip limits. It can schedule an
equip first to free space in a full return stack. It considers only changed
slots and leaves unchanged equipment in place.

Use `xipha_quartz_preflight.plan.route` as the exchange expectation's `route`
when checking subsequently recorded steps. Keep the preflight report with its
baseline, preset, and table digests. Missing evidence or exhausted search
bounds leave the plan unavailable. Known conflicting evidence or a complete
search with no route in the changed slots fails preflight. A passing report
describes a proposed route. Application requires later operation and capture
evidence.

### Draft Quartz additions for Daybreak lines

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --daybreak-quartz-suggestion REQUEST.json --quartz-tables COPIED-ENGLISH-TABLES --daybreak-preset-output NEW-PRESET.json
```

For the `Guard` expectation above, a request could reserve Quartz `3701`
for the shield line and ask for enough base Earth on the weapon line to
meet Shard Skill `100`:

```json
{
  "format": "fdkss.daybreak-quartz-suggestion",
  "version": 1,
  "game": "daybreak1",
  "name": "Guard",
  "line": "weapon",
  "lines": {"weapon": [], "shield": [3701], "drive": [], "extra": []},
  "skill_ids": [100],
  "candidate_ids": [3700, 3701],
  "max_additions": 2
}
```

The planner reserves the starting Quartz on all four lines against the known
`available_stock` in the expectation. It chooses the fewest additions from
the named candidates, using ascending item IDs to break ties. The request can
list up to 32 skills and 128 candidates. `max_additions` is an authored search
limit. Suggestions fail if a starting item is on a forbidden line. They
exclude candidates forbidden on the requested line before checking stock
or elemental data. The report lists those candidates and the restriction
that excluded each one. Slot eligibility and gameplay application remain
unavailable.

Use version `2` to request two to four lines against the same stock. Replace
`line`, `skill_ids`, `candidate_ids`, and `max_additions` with `targets`:

```json
{
  "weapon": {"skill_ids": [100], "candidate_ids": [3700, 3701], "max_additions": 1},
  "shield": {"skill_ids": [100], "candidate_ids": [3700], "max_additions": 1}
}
```

With an existing `3700` on the extra line and total stock of two `3700`
and one `3701`, the shared allocation adds `3701` to the weapon line and the
remaining `3700` to the shield line. Supply independent expected lines,
elemental amounts, and skill requirements for the resulting preset. The
joint search minimizes the total additions across the requested lines.
Ties use weapon, shield, drive, and extra line order, then ascending item
IDs within each line. The report lists each target's shortfall and additions.

The draft is written in the regular Daybreak preset format only after it
matches the independently expected ordered lines, base amounts and Shard
Skill checks. The report binds the request, source tables and written file
by digest. Missing stock or skills data and an exhausted search budget leave
the suggestion unavailable. A proven shortage or a completed search with no
match within the supplied candidates, stock and addition limit fails the check.

### Draft indexed Xipha placements

Add `slot_indices` to a Daybreak or Horizon suggestion request to keep the
starting items at their supplied indices. The four arrays pair with the
starting `lines`, so a request with no starting items supplies four empty
arrays. Both version 1 and version 2 accept this field. For a party request,
supply `slot_indices` for every member, including members with no targets.

Use each member's independent `slot_layout`, expected final `lines` and
`slot_indices`, base amounts and adjusted amounts from the
[indexed preset check](#check-indexed-xipha-slots). Every requested skill
includes `slot_requirements_met: true` in that member's expectation.
`base_requirements_met` still records the independent expected base result.

The planner allocates only open, compatible free slots and uses the
exclusive-slot bonuses to cover the skill requirements. It uses shared
stock across all targets and minimizes total additions. Ties use member
and line order, then slot index and item ID. It appends additions in
ascending slot order and returns their indices in `added_slot_indices`.
The final expected selections check the draft after the search.

A target with no usable slot or a search that proves no allocation
fails. Evidence that could change the choice, such as an unknown slot
state, matching candidate stock or missing exclusive-slot rate, leaves
planning unavailable. An exhausted search also leaves planning unavailable.
The planner publishes the indexed preset only after the independent preset
checks pass.

### Check shared party stock in Daybreak or Horizon

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --daybreak-quartz-party PARTY.json --quartz-tables COPIED-ENGLISH-TABLES
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --horizon-quartz-party PARTY.json --quartz-tables COPIED-ENGLISH-TABLES
```

A party document uses `format: fdkss.daybreak-quartz-party`, `version: 1`,
and the same `game` as the expectation. Its `members` object maps stable
authored member IDs to inline presets with `name`, `lines` and optional
`slot_indices`.

In the standard expectation, add a `daybreak_quartz_party` object with the
same member IDs. Each expected member supplies `name`, exact ordered `lines`,
independent `base_elemental_amounts`, and optional `shard_skills` as above.
At the party level provide the known `available_stock` and independently
expected `required_stock`, keyed by decimal Quartz IDs. Stock is checked once
against the sum of all simultaneous presets. Two members each requiring one
copy fail against a shared count of one even if both selections match. An
omitted required stock count is unavailable. An observed shortage or differing
expected total fails. The member IDs describe an authored plan. Slot eligibility
and in-game application remain unavailable.

For Horizon, use `fdkss.horizon-quartz-party` as the format and
`horizon_quartz_party` in the expectation. Elemental checks use Horizon's
corroborated Quartz values. A conflicting item leaves its member's elemental
check unavailable. The shared stock counts and exact member selections are
still checked.

Daybreak and Horizon party checks apply the documented item line restrictions
to each member independently. Party suggestions apply the same candidate and
starting-item checks as the single-preset planner.

### Draft a party Quartz allocation

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --quartz-party-suggestion REQUEST.json --quartz-tables COPIED-ENGLISH-TABLES --quartz-party-output NEW-PARTY.json
```

Use `format: fdkss.quartz-party-suggestion`, `version: 1`, and the same
`game` as your party expectation. Each member in `members` supplies its
`name`, four starting `lines`, and `targets`. Target fields are `skill_ids`,
`candidate_ids`, and `max_additions` from the line suggestion format. A
member with empty `targets` reserves all starting items. The request supports
two to sixteen members and requires at least one target line.

The planner reserves every starting item, then minimizes additions across
all requested member lines against one stock pool. Ties use member ID order,
then weapon, shield, drive, and extra line order, then ascending Quartz IDs.
Missing necessary stock or conflicting Horizon values leave the suggestion
unavailable. The planner writes a normal party preset document only after
the independent party checks pass, including exact member selections,
Shard Skill checks and aggregate required stock.

### Check a Horizon Quartz preset

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --horizon-quartz-preset PRESET.json --quartz-tables COPIED-ENGLISH-TABLES
```

Use the pinned Horizon executable identity in the expectation and the
`table_eng` copies of `t_item.tbl` and `t_shard_skill.tbl`. The preset uses
`format: fdkss.horizon-quartz-preset`, `version: 1`, `game: horizon`, a name,
and the four ordered line arrays. Use `horizon_quartz_preset` for the
independent check with the expected name, exact ordered lines, base elements,
known stock, and optional Shard Skill requirements shown in the Daybreak format.

The harness verifies stored base arithmetic for items whose element values
agree with their copied descriptions. Add
`--horizon-japanese-item-table COPIED-JAPANESE/t_item.tbl` to admit the three
additional rows corroborated by the pinned Japanese table. The report retains
the table digest and cites each selected row's corroborating language. A selected
row without corroborating text leaves the elemental check unavailable. A known
stock shortage or preset name or line mismatch fails the check. Use this
assessment as a standalone `horizon_quartz_preset` entry in a Details batch
with `quartz_tables`. The same documented item line checks apply as in
Daybreak. Slot eligibility and in-game application remain unavailable.
For standalone Horizon preset and party batch entries, the corresponding
manifest field is `horizon_japanese_item_table`.

### Draft Quartz additions for Horizon

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --horizon-quartz-suggestion REQUEST.json --quartz-tables COPIED-ENGLISH-TABLES --horizon-preset-output NEW-PRESET.json
```

Use `format: fdkss.horizon-quartz-suggestion` and `game: horizon` in the
request. The [Daybreak request layouts](#draft-quartz-additions-for-daybreak-lines)
specify the same one-line options for version 1 and shared-stock targets
for version 2. The Horizon expectation supplies exact final lines and
independent Shard Skill requirements for every target. The output uses
`fdkss.horizon-quartz-preset` and can pass through the standalone or mixed
batch verifier above.

Every starting item must have corroborated elemental values. When a line
still needs additions, a conflicting candidate with spare or unknown stock
makes the suggestion unavailable. A conflicting candidate with known zero
spare stock is excluded. The report preserves both the stored values and
the description evidence for each blocking item. The optional Japanese table
also applies to Horizon line and party suggestions.

## Open verified effects in Details

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --trace TRACE.json --details-output NEW-REPLAY.json
```

The Details exporter accepts a passing fixture, replay, or saved active-gameplay
trace with verified HP effects or losses, EP or CP changes, action triggers,
explicit action outcomes, status transitions, combatant changes or combat
phases. For saved active
gameplay, supply `--launch-receipt` and keep the combat timestamps at or after
the bound launch observation. The acceptance report includes the receipt digest.
Supply a trace-level `combatants` array with
each observed `id`, `name`, and `team` (`Party`, `Enemy`, or `Other`).
Supply offset-bearing `observed_at` timestamps on combat start, each
registered action, action outcome, status transition, combatant change, applied effect, barrier absorption, HP loss, resource change, knockout, revival and
encounter end. Every exported actor and target must occur in the roster. The exporter retains the build
and session IDs, action and ability IDs, event order, effective HP changes
and observed encounter result. Fixture replays carry the fixture origin.
Details loads explicit outcomes as timeline entries with an
`action-outcome-` stage and the original attempt ID. These entries have no
amount. The damage, healing and death meters aggregate their corresponding
effects, including observed zero-damage HP effects.
An `action-trigger-` timeline row retains the child action in `ActionId` and
the parent action in `RawEffectId`. The child's actor and ability still
determine credit for its own effects. Trigger rows carry no HP amount.
Details also loads `Status` timeline entries with a `status-` stage, the
observed code and the original status instance ID. Linked transitions keep
their action and ability identities. Status rows carry no HP amount. The
QA report retains the measured lifetimes for closed instances.
The exporter passes an observed `ability_name` from the registration to
its linked effects as the Details move name. An expectation can require the
selected action's exact display name. A missing name is unavailable and a
different observed name fails that check. An action with only an ability ID
keeps its individually shown unresolved results. The Details consumer
groups named hits by display name and damage class. Known classes and their
provenance come from the effect observation. Effects without class evidence
stay in Details' Unknown group. Individual hits retain their action and
ability IDs. EP and CP changes appear as Details
`ResourceChange` timeline entries. They retain the source, recipient, action,
ability, and before and after values. The HP meters use HP effects alone.
Details receives the resolved amount when the effect records it. Its per-hit
view keeps that total alongside the observed HP loss and computes overkill as
the difference when the total is at least the effective amount. A missing or
smaller resolved amount leaves overkill unknown. Damage meters sum effective HP loss
from attributed damage events. An unattributed drop appears in the timeline as
`HpLoss` with the observed target and HP values. It has no source or action and
contributes no damage, healing, or death meter entry.
Details death counts and recaps use the explicit knockout records. They
retain the observed target and any linked source or action. A recap includes
preceding events targeting that combatant and ends at the selected knockout.
A revival appears as its own timeline event, alongside any separately
recorded healing. Repeated explicit knockouts of the same party member each
contribute a death and have separate recaps.
Coverage is partial because the input supplies only its recorded events.
The export never overwrites a file. Use the existing
[Details replay workflow](combat-observations.md#open-projected-battles-in-details)
to open the result.

The opt-in `fdk_structured_details_replay` regression uses the unchanged
Details replay loader and meter projection pinned in the
[peer register](asset-tools.md). Set `FDKSS_DETAILS_ROOT` to that checkout
when running the test. Synthetic Horizon cases cover independently expected
incoming damage, outgoing damage, healing, zero damage, an explicit revival,
two death recaps for the same party member, action-linked EP and CP changes,
separate physical, arts, other, and unknown move groups, and per-hit resolved,
effective, and overkill amounts, and separate unattributed HP-loss observations.

### Combine accepted encounters in one replay

```powershell
python tools/structured_gameplay_acceptance.py --details-batch BATCH.json --details-output NEW-REPLAY.json
```

```json
{
  "format": "fdkss.structured-gameplay.details-batch",
  "version": 1,
  "entries": [
    {"expectation": "fight-1-expectation.json", "trace": "fight-1-trace.json"},
    {"expectation": "fight-2-expectation.json", "journal": "fight-2-journal.jsonl"}
  ]
}
```

Supply 2 to 32 entries in the desired replay order. Relative paths are
resolved from the manifest directory. Every combat pair must independently
pass the same action-effect, roster and timestamp checks as the single
export. Each pair uses one `trace` or `journal` path. A journal entry requires
a valid completion trailer. Saved active-gameplay journals also require a
launch receipt and valid timestamps across the entire journal. Loadouts-only
and supported-launch entries can gate the batch without contributing
encounter records. A replay needs at least one passing combat entry.
Standalone Loadouts entries can also gate the batch. Supply `expectation`
and one of the following paths:

| Batch field | Evidence |
| --- | --- |
| `quartz_export` | Sky Quartz snapshot |
| `quartz_saved_comparison` | Sky copied-save comparison export |
| `daybreak_quartz_preset` | Daybreak authored preset, including a preset produced by the suggestion command |
| `daybreak_quartz_party` | Daybreak authored party presets |
| `horizon_quartz_preset` | Horizon authored preset checked against corroborated Quartz values |
| `horizon_quartz_party` | Horizon party presets checked against corroborated values and shared stock |
| `xipha_quartz_exchange` | Daybreak or Horizon before-and-after slot and stock export |

Also supply `quartz_tables` for each Daybreak or Horizon entry. These checks use the
same expectations and table validation as the individual commands. The
batch retains their separate reports and source digests. Standalone
Loadouts entries contribute no Details encounter. Xipha exchange entries
retain the snapshot session in their exchange report.

Each active-gameplay entry includes a `launch_receipt` path for that session.
An active-gameplay entry with a Quartz application check includes a `quartz_captures` array
with its before and after paths.
To verify authored intent and affected stock, also include `quartz_preset`
and `quartz_tables` paths in that entry.
For a party exchange, use the `quartz_party_presets` array of member preset
paths in place of `quartz_preset`.
An entry with a route-bound application also supplies
`quartz_party_route_evidence`, starting with the plan path followed by the
intermediate capture paths.
Encounter IDs are scoped to game, build, session and local encounter. Reusing
a local ID in another session is allowed. Repeating the same scoped
encounter is refused.

Several entries can use one sealed journal by supplying its path and an
explicit `journal_encounter` ID in each entry. The shared journal uses one
`scenario_loaded` event after the launch observation, when present.
Each encounter starts with its own
`field_ready` and `combat_started` events and carries a matching
`encounter_ended` record. A Quartz snapshot may precede the first field event,
appear between field and combat start, or follow an encounter end.
The load, game, build, scenario ID and capture session are shared across
the batch entries. Each selected encounter has its own independent
expectation and retains the original event sequence numbers. The harness
checks the journal's global sequence before checking individual encounters.
Each Details entry lists the actors and recipients observed in its own events.
An unsealed journal can report observations from its committed prefix and
keeps replay publication unavailable.

When accepted entries reuse a session within the same game and build, the
batch checks that their modes, producers and saved process identities agree.
A supported-launch entry may share its session with active gameplay bound
to the same process and producer.
This includes Loadouts-only entries. Combat windows use the recorded start
and end in UTC. Windows may touch at a timestamp, and overlap fails the
batch. The manifest still controls replay order. The report names the
affected entries and any conflicting session binding fields.

An entry can also provide an `input_sha256` object. Use independently
recorded full-file digests under `expectation`, the selected source field,
`launch_receipt`, or `quartz_preset` for supplied files. For
`quartz_captures`, `quartz_party_presets`, and `quartz_party_route_evidence`,
provide an array with one digest per path in manifest order. For a journal,
hash the entire file, including its completion record. A mismatch fails the
entry and withholds the replay. The report identifies the field or zero-based
array position and both digests. Copied tables use the selected title's
registered table pins.

The batch report retains each acceptance result and input hash. A failed,
unavailable or invalid entry prevents publication of the whole replay.
The opt-in regression uses the pinned Details loader and meter to check
totals for a combined Horizon and Sky 2 fixture and receipt-linked fixtures
for every pinned title. The all-title check uses the same local encounter
and action IDs across the cases. It verifies actor, ability, recipient,
effective damage, and explicit outcome and tests that conflicting action
attribution prevents batch publication.
