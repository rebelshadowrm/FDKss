# FDKss

**Experimental release candidate (0.8.0-rc.18).** The Windows x64 candidate
package targets mod authors and includes the shared runtime, public SDK,
standalone host, and examples. Current work includes eight-game engine coverage
and repeatable autonomous integration testing. See the [roadmap](ROADMAP.md)
and [per-game support matrix](docs/reference/supports.md).

On all eight pinned builds, the [slot inspector](docs/reference/actor-export-query.md#export-and-filter-direct-actor-slots)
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
- Copied battle rosters with level and HP/EP/CP values; selected native resource pre/post observers.
- Application/VM hooks, selected verified native calls and restricted pure asynchronous script jobs.
- SDK prefixes, Lua annotations, class/vtable metadata and scene/script/battle exports.
- File overlays, FPAC extraction, JSON bytecode assembly and supported MDL v4 model/isolated-animation conversion.

Engine object APIs are bounded to independently pinned Sky 1st and Sky 2nd Chapter
builds. Pinned original Ys X and Proud Nordics builds additionally support the core
Framework mod platform and a [copied application-state ID](docs/reference/application-state.md).
Pinned Daybreak I/II, Kyoto and Horizon builds support that core platform and
separately verified copied tracked-state IDs in startup/reload tests. Actor handle/property/VM/content/render
APIs remain unavailable on these six non-Sky games. Both Nordics builds provide
separate [owned stored Actor name/flag copies](docs/reference/scene-actors.md)
with no retained receiver or instance identity. All eight have autonomous
core lifecycle scenarios; Sky1/Sky2 have pinned field-fixture comparisons across
reload. Both Nordics builds, Kyoto, Horizon and Daybreak I/II also provide bounded [stored scene identifiers](docs/reference/current-scene.md)
through Lua and inspection tools, with explicit non-atomic copy limits.
See the
[supported executable contracts](docs/reference/installation.md).

## Supports

- **Sky 1st / Sky 2nd:** pinned runtime and bounded engine/resource APIs.
- **Ys X / Proud Nordics:** pinned core runtime and copied state IDs; gameplay/menu observations verified on original Nordics.
- **Daybreak I/II:** pinned core Framework runtime and copied tracked-state IDs; gameplay labels pending.
- **Combat observations:** shared Lua subscriptions provide sampled battle windows
  on Sky, Daybreak and Horizon, plus selected-character resources on all eight profiles. The
  [recorder example](docs/reference/combat-observations.md#record-and-export-a-sampled-session)
  exports observations and shows resource gains and losses. Natural action
  attribution remains open.
- **Kyoto and Horizon:** pinned core Framework runtime and copied tracked-state IDs; gameplay labels pending.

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
