# Structured gameplay acceptance

`tools/structured_gameplay_acceptance.py` compares a saved JSON trace with an
independently authored scenario expectation. It reads files and emits a JSON
report. It checks one encounter per scenario and can verify a complete session journal.

```powershell
python tools/structured_gameplay_acceptance.py --expect tests/fixtures/structured-gameplay-sky2-expect.json --trace tests/fixtures/structured-gameplay-sky2-trace.json
python tools/structured_gameplay_acceptance.py --fixture-matrix
python tests/structured_gameplay_acceptance_tests.py
```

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
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --trace-journal CAPTURE.jsonl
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

## Check existing structured exports

```powershell
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --combat-log CAPTURE.json
python tools/structured_gameplay_acceptance.py --expect EXPECTATION.json --combat-journal-replay SEALED.jsonl
python tools/structured_gameplay_acceptance.py --combat-corpus CORPUS.json
```

The auditor preserves source identity, sample coverage and explicit loss.
Reports show absent action or outcome evidence as unavailable. The release
fixture matrix checks all eight pinned profiles without launching games.

## Consumer integrations

The Combat Logger converts accepted FDKss traces into its desktop replay
format. Saved Quartz Loadouts verifies game-specific presets and inventories.
[Combat Logger](https://github.com/rebelshadowrm/FDK-Advanced-Combat-Logger) · [Saved Quartz Loadouts](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts)
