# Copied-value API SDK bundle

`dump_sdk.py --copied-api-only` exports editor declarations for the shared Lua
runtime and accepted non-Sky copied-value APIs. It reads the original
executable and project annotation files, without starting a game or scanning RTTI.
The executable must match one of eight separately pinned catalog builds.

```powershell
python tools/dump_sdk.py '<pinned original executable>' --copied-api-only --output new-copy-sdk
```

The new directory contains `metadata.json` and selected `lua/*.lua` annotation
files. Add the bundle's `lua` directory to your editor's Lua library path.
`lua/lua_runtime.lua` declares the common mod lifecycle, timers, bindings,
mod data, snapshots, messages and [combat observation API](combat-observations.md).
Its function names, fields and checksum appear
under `lua_runtime` in the manifest. The full Sky SDK inherits the same
declarations in `fdk.lua` alongside its engine API.

Both bundle formats include `combat_observation` in `metadata.json`. Its
`streams` gives the activity and resource sources for the exact profile, and
the resource names supported by each source. The Nordics profiles list
`party_resources` and both supported party IDs. The Sky profiles list
`resource_changes` for the post-setter hook and `resource_target_status`
for its opt-in target status word. Use `fdk.combat_observation_capabilities()`
in the running mod to learn which bindings are registered in the attachment.

Each copied operation identifies its capability, typed binding, Lua functions,
annotation path and SHA-256. Annotation bytes are preserved, including limits on
raw strings, flags, quaternion normalization and copy-local ordering. The tool
accepts only bounded comment/empty editor declarations from these project files.
These are editor stubs: do not execute them as mod code.

| Pinned profile | Listed copy operations |
| --- | --- |
| Sky 1st / Sky 2nd | Shared Lua runtime only in this mode. Use the full Sky SDK for engine APIs. |
| Nordics / Proud Nordics | Application state/timing, current scene, Scene inventory and Actor group slot counts, copied boss Actor presence, legacy Actor name/flag copies, Actor string metadata, stored spatial components, combined Actor details, controlled-character pose, Scene locator and health, party members by ID with current control status, exact enemy-slot HP |
| Horizon | Application state, Framework timing, current scene, Scene inventory, Actor string metadata, stored spatial components, combined Actor details, primary field-map character pose, Scene locator, health, HP/EP/CP copy and observation, turn-battle flag |
| Daybreak I / Daybreak II | Application state, Framework timing, current scene, Scene inventory, Actor string metadata, stored spatial components, combined Actor details, field-map character pose, Scene locator, selected health, HP/EP/CP copy and observation, turn-battle flag |
| Kyoto | Application state, Framework timing, current scene, Scene inventory, Actor string metadata, stored spatial components, exact-slot Actor selector and status key, [character pose and selector copies and watches](scene-actor-spatial.md#watch-a-kyoto-character-by-selector), [character lookup](scene-actor-spatial.md#find-a-kyoto-character-after-its-slot-moves) and [observation by selector](scene-actor-spatial.md#watch-a-kyoto-selector-across-slot-changes), combined Actor details with exact selected-slot HP, presentation rectangle, selected-player HP copy and observation, WaveBattle dispatch activity |

The six copied-API bundles declare [bound slot pose readers](scene-actor-spatial.md#bind-a-slot-pose-for-later-reads)
in `scene_actor_details.lua`. The two full Sky SDKs declare them in
`fdk.lua`. A Sky reader can report `reference_changed`. Only Kyoto
character poses include `actor_selector`.

The [player location reader](scene-actor-spatial.md#track-one-player-selection)
appears in `controlled_character.lua` for both Nordics games, both Daybreak
games and Horizon. Its copied-API entry lists the typed selection, Scene
and loader queries under `location_reader_bindings`. The existing six-value
slot query is unchanged. These readers can report `slot_count_changed`.
The full Sky SDKs declare `reference_changed` for a stale Actor instead.
Kyoto has no player location declaration.

The scope follows [accepted runtime support](supports.md), including the separate
six-profile spatial boundary. Current process state and capability availability
are not observed. Check `game.capabilities` before using a generated declaration.
Listed observer helpers own cancellable mod timers; their callback values are
copies. They do not confer engine receiver ownership.

The report leaves native property, method and call collections empty. It exports
no game memory offsets, C++ object layouts, callable receiver declarations or new
runtime support. It establishes neither current liveness nor atomicity, retained
identity or safe native invocation. Raw class/vtable discovery remains available
through [metadata-only SDK mode](tools.md); its existing output is unchanged.
The existing full native SDK remains restricted to its two pinned Sky builds.

This mode and `--metadata-only` are mutually exclusive. Output must be a new
directory; prior exports and executable inputs are preserved. Unknown builds,
unsupported PE architecture/image bounds, missing annotations and changed
annotation function sets refuse before creating the output directory. The
`EngineDiagnostics` install component includes the catalog and its annotation
inputs for standalone reuse.

## Export a native call on owned values

On all eight pinned builds, use the original executable to export the
Lua signature for `fdk.rotate_vector`.

```powershell
python tools/dump_sdk.py '<pinned original executable>' --value-calls-only --output new-value-call-sdk
```

The exporter checks the executable SHA-256 and the original routine's complete
390 or 393 bytes in a file-backed executable section. The new directory contains
`metadata.json` with the input shape, result ownership, dispatch requirement
and body digest, plus the editor declaration in `lua/vector_rotation.lua`.
At runtime, check `fdk.binding_kind('engine.rotate_vector') == 'typed'` before
calling it. The operation accepts finite float32 values and preserves the
quaternion's stored magnitude.
