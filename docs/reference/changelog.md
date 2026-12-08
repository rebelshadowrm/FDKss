# FDKss changelog

## 0.8.0-rc.1 · Windows SDK and core lifecycle

- Windows x64 package for mod authors with the runtime, standalone host,
  public SDK and examples.
- Installed authoring checks compile NativeClock from the packaged headers
  and exercise Lua/native coexistence, reload, persistence and failed replacement.
- Protected NativeClock lifecycle checks cover the eight pinned builds on a
  separate Windows desktop. Kyoto uses its title scene and the other profiles
  use their individually verified copied-save fields.

## 0.7.0-rc.1 · Shared toolkit and evidence contracts

- Keep mod loading, Lua/native SDKs, typed inspection and observation, generic
  gameplay QA, and offline asset readers in the toolkit.
- Release the replay consumer and saved-loadout tools through their own
  projects. The public SDK retains Quartz slot, inventory and catalog reads.
- Verify the authored combat evidence matrix for the same eight pinned profiles.

[Combat Logger](https://github.com/rebelshadowrm/FDK-Advanced-Combat-Logger) · [Saved Quartz Loadouts](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts)

## 0.6.0-rc.1 ? Offline gameplay QA and loadout verification

- Check saved combat traces for encounter boundaries, action attribution,
  HP continuity, explicit outcomes and barrier absorption. The installed
  fixture matrix exercises all eight pinned profiles with generated inputs.
- Replay verified observations into a Details-compatible timeline and combine
  accepted encounters from a pinned batch of inputs.
- Preflight and verify copied Quartz loadout routes, including intermediate
  stock and restoration captures. Daybreak I, Daybreak II and Horizon Xipha
  planning requires explicit observed slot, stock and eligibility rules.
- Inspect revisioned Lua mod settings and copied table evidence for selected
  Quartz and encounter records.

[Structured gameplay QA](structured-gameplay-qa.md) documents the input
contracts. Fresh in-game action capture and live loadout application require
supported producers and separate game evidence.

## 0.5.0-rc.1 ? SDK, inspection and observations

- Lua mods can subscribe to sampled battle windows on both Sky builds, both
  Daybreak builds, Horizon and Kyoto's WaveBattle mode. The same API observes selected-character
  resources on all eight profiles. The CombatObservation example exports a bounded
  JSON session and totals observed gains and losses in the current scope.
  Its window meter tracks the latest scope inside an observed activity window
  and freezes on closure or capture stop. An opt-in Sky capture also shows
  copied setter totals for the window.
  [Combat observations](combat-observations.md)
- The CombatObservation example can display its current or most recent window
  and resource totals in the Sky read-only overlay. Closing the panel leaves
  the recorder running. [Combat recorder](combat-observations.md#record-and-export-a-sampled-session)
- The pinned Nordics builds can subscribe to either party member's HP through
  the shared combat observer, with per-member scope and cancellation. The
  CombatObservation example can record either member or both in a compact
  export or sealed journal. Paired sessions report independent HP meters,
  scopes and replay coverage for each member.
  [Party HP subscriptions](combat-observations.md#observe-either-nordics-party-members-hp)
- Kyoto exposes the field player's current and maximum integer HP through the
  same recorder, Lua observer and exact Scene Actor slot query. Original code
  and fixtures verify the copied values and selection changes.
  [Kyoto coverage](supports.md)
- Kyoto's exact Scene slot lookup can copy the Actor selector and optional
  status row key. [Slot key inspection](scene-actor-spatial.md#copy-kyoto-actor-selectors-and-status-keys)
- Both pinned Nordics builds expose the copied boss Actor predicate across
  direct, grouped and descendant Scene entries. [Boss Actor presence](scene-inventory.md#sample-nordics-boss-actor-presence)
- The Proud Nordics table inspector can read stock Arena stage keys, monster
  IDs and placement arrays from copied files. [Offline table inspection](offline-assets.md#seven-explicit-table-profiles-and-authoring)
- QuartzNotebook can record acquisition marks with its named loadouts. The
  restoration checker compares slot IDs, levels, spare counts and marks from
  two observations. [Quartz restoration](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts/blob/main/docs/sky-loadouts.md#check-captured-quartz-restoration)
- The offline engine call tracer can select a branch from a pinned,
  directly indexed dword table and validate the saved table and projection.
  [Engine call tracing](tools.md)
- Both Sky SDKs declare an owned resource setter callback. A successful copy
  gives the resulting delta and the roster lookup state from that callback.
  The CombatObservation example can include those rows in a compact export or
  a sealed journal alongside sampled activity and resources. An opt-in capture
  also preserves the copied raw status word when the callback has one unique
  roster match. The target report retains each delivery and can label four
  corroborated party words on the pinned Sky2 build.
  [Setter observations](combat-observations.md#observe-native-resource-setters-on-sky)
- The offline `log-replay` command validates those exports and preserves
  explicit loss, evicted openings and unfinished windows. The installed
  recorder has protected idle or selected-party baselines on Sky2, Horizon,
  and both Nordics builds. [Replay and acceptance](combat-observations.md#replay-a-combatobservation-export)
- The opt-in `journal-replay` workflow keeps complete stopped sessions in
  delivery order beyond the compact export's 96-record bound. `verify-journal`
  validates saved replay seals. `observation-summary` reports changes for
  each recorded resource scope, including the coverage limits of a compact export.
  `observation-window-summary` reports same-scope movement observed within each
  retained activity window and excludes comparisons across its boundaries.
  Its `--setter-effects` report totals copied Sky setter deltas by resource
  and retained window, with separate coverage for unavailable readbacks and
  deliveries outside retained activity. It reports per-stream retention
  and preserves ambiguous evictions in compact exports.
  [Journal recording](combat-observations.md#record-a-longer-session-in-fdksslog)
- `details-effects` produces an offline reference damage report from the pinned
  Details replay. It preserves partial coverage and unknown healing sources.
  Its `--actions` option groups measured damage by the linked action and lists
  the source, target and effect sequences from the archive.
  [Archive report](https://github.com/rebelshadowrm/FDKss/blob/v0.6.0-rc.1/docs/reference/combat-observations.md#summarize-projected-damage-and-healing-from-an-archive)
- The protected Sky original-byte preflight uses faster x64 relocation. The
  complete relocated images match the previous implementation on both pinned
  builds, and the Sky2 trial passed with the existing command deadline.
  [Protected tests](isolated-game-tests.md#verify-a-candidate-native-build)
- A protected Sky trial preserves a guard error that stopped the run before
  the injector was called. [Protected tests](isolated-game-tests.md#verify-a-candidate-native-build)
- The shared Lua runtime includes mod-owned data files, deterministic JSON,
  ordered mod messages, copied snapshots and binding signatures. The full Sky
  and non-Sky copied-value editor bundles include shared runtime declarations
  and list the combat streams declared for each pinned profile.
  [Lua API](lua-api.md) · [SDK export](copied-api-sdk.md)
- The Framework core has independently pinned adapters on all eight targeted
  games. Added copied scene observation, Actor inspection and targeted field
  checks with per-build limits. [Compatibility](supports.md) ·
  [Protected tests](isolated-game-tests.md)
- The pinned Nordics builds expose per-Scene Actor group directory counts as an
  opt-in field on copied Scene trees. The typed member selection also copies
  the stored Actor slot counts for each SceneGrid. [Scene inventory](scene-inventory.md)
- Both Sky SDKs expand script registration inspection, loaded and compiled
  function declarations and bounded private script jobs. QuartzNotebook can
  inspect and compare observed loadouts and saved presets. The offline
  `compare-saves` command compares all stored character loadouts between two
  copied saves on the same pinned Sky build. It can also compare selected stock
  quantities and acquisition marks. `verify-route` checks captured slot and
  stock results against an ordered compatible preview.
  [Sky script API](lua-api.md#restricted-script-execution) ·
  [Offline asset and loadout tools](offline-assets.md)

Natural battle action and combatant attribution remain open. Observation deltas
describe stored values. The support matrix records the scope of each native
field comparison. Active combat windows have deterministic fixture coverage.
Equipment exchange and general Actor/VM lifetime guarantees remain open.

### Reproduce a local source candidate

Use the documented Windows x64 [build and installation steps](../../CONTRIBUTING.md#build-and-verification)
with a new build directory and install prefix. Run the public suite from a
clean source export. Run the private-enabled suite separately on a local
checkout with its pinned fixtures. Inspect the install manifest and smoke-test
installed examples using the standalone host. Use the
[release gates](release-definition.md) to record the evidence and limitations.

For an approved candidate revision, `git archive --format=zip --prefix=FDKss/ --output=FDKss-source.zip HEAD`
exports the committed paths. Verify the archive against the selected revision
and verify that local fixtures, save inputs, logs and private notes are absent.
The source archive uses a separate filename from the local CMake installation.

## 0.4.0-rc.1 ? Eight-game mod platform

- Added independently pinned Framework adapters for both Nordics builds,
  Daybreak I and II, Kyoto Xanadu and Horizon, alongside both Sky builds.
- Added core lifecycle automation, RuntimeDiagnostics, the NativeClock example,
  and copied runtime status for the eight pinned builds.
- Added scoped Nordics application state, timing and scene-load observations,
  menu-gated reload on Proud Nordics, and Kyoto presentation dimensions.
- Added a known-save Sky2 field scenario and documented per-build limitations.

## 0.3.0-preview.2

Experimental developer source preview at `cf64677`. It shipped the Lua and
native mod platform, bounded Sky object and resource APIs, limited Ys X
Framework support, and offline archive, table and model tools. It corrected
schema byte preservation on Windows checkouts. [Publication audit](source-preview-audit.md) ·
[GitHub release](https://github.com/rebelshadowrm/FDKss/releases/tag/v0.3.0-preview.2)
