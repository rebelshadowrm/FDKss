# FDKss

**Experimental release candidate (0.8.0-rc.34).** The Windows x64 candidate
package targets mod authors and includes the shared runtime, public SDK,
standalone host, and examples. Current work includes eight-game engine coverage
and repeatable autonomous integration testing. See the [roadmap](ROADMAP.md)
and [per-game support matrix](docs/reference/supports.md).

Check the loaded release with [`fdk.version`](docs/reference/lua-api.md#runtime-version).
RC31 reported an outdated value. Native ABI versions stay at 1.

Try [SceneDisplay](docs/reference/tools.md#inspect-a-mod-panel) to see a
stored scene identifier and change how it appears. The Windows inspector
reads [mod panels](docs/reference/lua-api.md#publish-status-and-settings)
from a running mod. The example starts disabled.

List [required mods](docs/reference/lua-api.md#require-another-mod) in
`fdkss.requires` beside `enabled.txt`. The loader starts providers before
clients and reports missing names and cycles before starting affected mods.

Use the exact folder name for `reload MyMod`. A running Lua or hybrid mod
can [reload itself](docs/reference/lua-api.md#reload-one-running-mod)
on the next tick. If startup fails, the previous instance keeps running.
Other mods keep their own state. In the [standalone host](docs/reference/installation.md#run-the-standalone-host),
`unload MyMod` stops one mod without editing its enable marker.
Unload clients before their providers.

Use [mod settings](docs/reference/lua-api.md#revisioned-mod-settings)
for shared preferences. Use [save journals](docs/reference/lua-api.md#keep-one-journal-per-save)
for independent histories by profile and save label. Your mod supplies
the label. Both share the 4,096-entry Data limit. Earlier revisions
stay readable if a new write would exceed it.

In both Sky games, a lifetime notification can interrupt
[Scene Actor searches](docs/reference/engine-api.md#current-roots-and-scene-actors).
Discard the interrupted search and start again on a later update.

Use the [offline event index](docs/reference/offline-assets.md#find-event-functions-in-copied-scripts)
to find a scenario declaration in any of the eight games. Search copied
tables by ID or function name and see which rows still lack a match.
Then [search a copied program](docs/reference/offline-assets.md#find-local-calls-in-a-copied-program)
by caller, callee or argument to locate candidate calls.
If you only know the callee, [find the event rows](docs/reference/offline-assets.md#find-events-that-call-a-local-function)
that name a function containing a candidate call.
Both searches can [show argument types and match stored floats](docs/reference/offline-assets.md#inspect-typed-arguments).

To tell same-name Actors apart, [open a saved slot export](docs/reference/tools.md#inspect-a-saved-actor-slot)
in the Windows inspector. Select a record by its original number to read
the current occupant's class, Scene class and position. Refresh manually.
Export again after leaving the Scene.

On all eight pinned builds, the [slot command](docs/reference/actor-export-query.md#export-and-filter-direct-actor-slots)
can compare up to 64 current occupants from one export. Repeat `--record`
to choose their order. Each read checks the recorded Scene. Add
[`--check-slot-count`](docs/reference/actor-export-query.md#check-the-owning-scenes-slot-count)
to check the owning Scene's direct slot count around each read.
A failed check discards the whole group. The copies can describe
different moments, and a slot can change occupants without changing
the count.

Lua mods can also pass a page's `slot_count` to a
[Scene slot pose watch](docs/reference/scene-actor-spatial.md#check-the-owning-scene-during-a-watch).
The watch skips mismatches and starts a new comparison when the
expected count returns.

For a delayed read that must stop after a mismatch, [bind a slot pose](docs/reference/scene-actor-spatial.md#bind-a-slot-pose-for-later-reads).
The reader checks the Scene, slot count, class and name on each call.
A refusal is final. Matching samples cannot prove continuous Actor identity.

To stop a measurement on a detected player change, [bind the selected
player's location](docs/reference/scene-actor-spatial.md#track-one-player-selection).
This works on both Sky games, both Nordics games, both Daybreak games and
Horizon. FieldBookmarks can use the same reader to track distance to a saved point.

On both Sky games, [compare party stock with a starting sample](docs/reference/engine-api.md#compare-party-stock-for-one-player-selection).
InventoryExport can save just the changed counts and acquisition marks.
The comparison ends if the reader detects a different map or player.

On Kyoto, [find a character after its slot moves](docs/reference/scene-actor-spatial.md#find-a-kyoto-character-after-its-slot-moves).
A unique selector returns the current slot and pose. Missing and
ambiguous results withhold the pose. To keep searching as slots move,
[watch the selector](docs/reference/scene-actor-spatial.md#watch-a-kyoto-selector-across-slot-changes).
Each move starts a fresh comparison. To monitor one direct slot,
[watch its occupant](docs/reference/scene-actor-spatial.md#watch-a-kyoto-character-by-selector)
and optionally require a particular selector. Selectors can repeat.

On the six copied Scene adapters, [Scene and Actor watchers](docs/reference/scene-loads.md#scene-observer-baselines)
start a fresh comparison after an observed load, even when the path stays
the same. Class counts, name counts, named transforms and property queries
can report a failed copy and resume on the next stable sample. For larger fields,
use [bounded Actor pages](docs/reference/scene-inventory.md) or the
[installed direct-slot exporter](docs/reference/actor-export-query.md).

FDKss is an experimental Lua and C++ modding runtime for Falcom's Development Kit.
It aims for [UE4SS](https://github.com/UE4SS-RE/RE-UE4SS)-comparable modding utility:
scripting, object inspection, hooks, SDK generation and content/export tools.
FDKss implements verified FDK equivalents rather than Unreal-specific APIs.
**Full parity is not yet implemented.**

FDKss provides the shared runtime, inspection APIs, developer tools and evidence formats.
The FDK Advanced Combat Logger and FDK Saved Quartz Loadouts use these capabilities
from separate repositories. [Combat Logger](https://github.com/rebelshadowrm/FDK-Advanced-Combat-Logger) · [Saved Quartz Loadouts](https://github.com/rebelshadowrm/FDK-Saved-Quartz-Loadouts)

The design target is shared engine discovery and modding facilities with validated
build profiles and game-specific extensions. The current two Sky implementations
are the initial validation base; broader engine adaptation is still incomplete.

## Documentation

Start with the [technical documentation](docs/reference/index.md).
The [publication audit](docs/reference/source-preview-audit.md) records checks and exclusions for this preview.

- [Build, installation and supported executables](docs/reference/installation.md)
- [Lua API and mod lifecycle](docs/reference/lua-api.md)
- [Engine objects, battle snapshots and resource hooks](docs/reference/engine-api.md)
- [Native C++ mods](docs/reference/native-mods.md)
- [Developer tools and exports](docs/reference/tools.md)
- [Autonomous per-game tests and startup readiness](docs/reference/game-tests.md)
- [Implemented features and remaining limitations](docs/reference/features.md)

## Implemented features

- Lua 5.4 mod states, lifecycle callbacks and explicit reload with failed-candidate retention.
- Native/hybrid C++ mods with a versioned C ABI and shadow-copy reload.
- Owned timers, foreground keybindings and requests executed on the engine update thread.
- Scene Actor search, RTTI inheritance, guarded references and 52 property schema entries per supported build.
- Selected property edits, watches, external inspector and in-game console/browser.
- [Console transfer diagnostics](docs/reference/tools.md#console-transfer-timeouts) for requests, replies and acknowledgments.
- Copied battle rosters with level and HP/EP/CP values; selected native resource pre/post observers.
- Application/VM hooks, selected verified native calls and restricted pure asynchronous script jobs.
- SDK prefixes, Lua annotations, class/vtable metadata and scene/script/battle exports.
- File overlays, FPAC extraction, JSON bytecode assembly and supported MDL v4 model/isolated-animation conversion.

## Supports

All eight [pinned game builds](docs/reference/installation.md#pinned-game-builds)
support the mod lifecycle and [Scene slot pose reads](docs/reference/scene-actor-spatial.md#copy-a-scene-slot-pose-across-games).
A pose contains copied values. A matching slot can have a different occupant
between reads.

- **Sky 1st and Sky 2nd** also expose guarded Actor references, property
  inspection and selected edits.
- **Ys X and Proud Nordics** expose [stored Actor names and flags](docs/reference/scene-actors.md)
  and [copied application state](docs/reference/application-state.md).
- **Daybreak I, Daybreak II and Horizon** expose [selected character properties](docs/reference/scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot)
  through a direct slot query. Check the slot's schema before requesting fields.
- **Kyoto Xanadu** can [find a character by selector](docs/reference/scene-actor-spatial.md#find-a-kyoto-character-after-its-slot-moves)
  when the selector is unique in the Scene.

The six games outside Sky expose [stored Scene identifiers](docs/reference/current-scene.md)
and [Actor metadata](docs/reference/scene-actor-metadata.md). A Scene observer
can [resume after a refused read](docs/reference/current-scene.md#resume-after-a-refused-read)
and signal when to start a new comparison. A copy does not keep the Actor
alive. The available operations vary by build.

[CombatObservation](docs/reference/combat-observations.md#record-and-export-a-sampled-session)
records selected-character resources on all eight profiles and sampled
battle windows on Sky, Daybreak and Horizon. Resource changes alone cannot
identify which action caused them.

See the [per-game support matrix](docs/reference/supports.md) for offline tooling,
capability boundaries and promotion criteria. The
[peer register](docs/reference/asset-tools.md) records upstream materials,
hosted forks and actual integration status.

## Build

Windows x64, Visual Studio 2022 Build Tools with C++ support, and CMake 3.24+:

```powershell
python -m pip install -r tools/test-requirements.txt
cmake -S . -B build -G "Visual Studio 17 2022" -A x64
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
cmake --install build --config Release --prefix dist
```

Dependencies are downloaded with pinned hashes. The install places binaries and
example mods in `dist/bin`, plus headers, tools and public reference docs.
Python ownership-trace tests require the pinned PE/Capstone dependencies above
in the interpreter selected by CMake; offline tool dependencies are separate.
See the installation guide before attaching to a game.

Public tests use synthetic inputs and generated numerical comparisons. Original-byte
research checks are explicitly skipped unless opted into with local pinned evidence;
see [fixture policy](tests/fixtures/README.md). Public success is not fresh game
acceptance. [Contributor guidance](CONTRIBUTING.md) includes an isolated environment
recipe and portable agent skills. Machine/session-specific instructions remain private.

## First Lua mod

Create `Mods/MyMod/enabled.txt` and `Mods/MyMod/Scripts/main.lua`:

```lua
fdk.on('start', function()
    print('Loaded', fdk.mod_name)
end)
fdk.on('update', function(dt)
    -- Work runs on the runtime owner thread.
end)
fdk.on('stop', function()
    print('Stopping')
end)
```

Runnable [mod examples](examples/Mods) and a [native example](examples/NativeClock)
are included. Mods are trusted local code, not a security sandbox. Engine bindings
require a supported game attachment; the standalone host tests core lifecycle only.

## Not yet implemented

General all-engine object reflection and editing, unrestricted gameplay/native
invocation, real Actor-context action/wait jobs, owned engine object creation,
the original script source-language compiler, complete native animation/render
fidelity and additional-game adapters remain incomplete. Battle snapshots do not
provide complete action logs or persistent combatant identities. Selected working
examples do not establish full parity or coverage of every game state.

## References

Project-owned code and guidance are MIT licensed; [notices](NOTICE.md) distinguish
third-party terms and interoperability evidence. No game executables, archives,
saves, raw logs or bulky original-byte research fixture dumps are published.

The [UE4SS documentation](https://docs.ue4ss.com/) supplies the comparison workflows;
its implementation targets Unreal Engine, not FDK. Lua embedding follows the
[Lua 5.4 manual](https://www.lua.org/manual/5.4/manual.html). Native interfaces are
specified in [api.h](include/fdkss/api.h) and [plugin.h](include/fdkss/plugin.h).


Both pinned Nordics builds provide [copied scene-load completions](docs/reference/scene-loads.md).
Pinned Daybreak I/II, Kyoto and Horizon also support field-manager scene completions. Daybreak I adds
[copied title phases](docs/reference/title-phase.md) for bounded save-test preparation.
These owned path/result observations retain no Scene/Actor reference and do not
approve arbitrary native loading or generic gameplay readiness.
The [shared runner](docs/reference/game-tests.md) gates Daybreak I/II, Kyoto and Horizon copied-save
routes through separately checked title observations.
