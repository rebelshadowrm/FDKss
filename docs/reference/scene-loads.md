# Copied scene-load observations

The pinned **Ys X: Nordics**, **Proud Nordics**, **Daybreak I/II**, **Kyoto** and **Horizon** builds support
`fdk.scene_load_snapshot()` with no arguments. `game.capabilities` advertises
`scene_loads` only while its independently pinned observer is installed.
Other builds refuse the native binding. The result is an owned Lua table:

```lua
local value = fdk.scene_load_snapshot()
if value then
    print(value.sequence, value.path, value.succeeded)
end
```

`sequence` counts observed completions, `path` copies the incoming native path,
and `succeeded` preserves the loader's boolean return. Before an observation the
result is nil. The copy accepts nonempty printable ASCII paths up to 255 bytes;
unreadable, longer or unsupported paths still execute normally but produce no
observation. Mutating the Lua table does not change native state or the cache.

This is the latest observed **loader completion**, not a current-scene handle,
an Actor reference, a complete event stream, or an engine generation. A failed
native return is reported as false. An exceptional call publishes no completion.
Concurrent/nested calls publish in completion order; polling can miss intermediate
values. The observer starts after attachment and can miss earlier startup loads.
Native workers copy into a locked cache without invoking Lua. Reload preserves
that cache; detach disables observation, verifies original bytes, clears the
cache and retains the pinned forwarding trampoline for late calls.

## Scene observer baselines

On the six builds above, these observers check the latest completion
sequence before and after each sample.

| Observer | If a completion arrives during the read |
|---|---|
| [Stored Scene identifier](current-scene.md#resume-after-a-refused-read) with a third callback | Skip the sample and report `scene_changed` to that callback. The two-argument form keeps its original change-only behavior. |
| [Scene paths and slot poses](scene-actor-spatial.md#discover-the-current-scene-paths) (`observe_scene_paths`, `observe_scene_actor_at_path`, Kyoto's `observe_scene_actor_pose_with_selector` and `observe_scene_actor_by_selector`) | Skip the sample and report `scene_changed` to the optional interruption callback. |
| [Actor query](scene-actor-spatial.md) (`query:observe_properties`) | Skip the sample and call the optional interruption handler with no arguments. |
| [Class count](scene-inventory.md), [name count](scene-actor-metadata.md) and [named transform](scene-actor-spatial.md) | Skip the sample and report `scene_changed` to the optional interruption callback. |

After an interruption or a change in sequence between samples, the next
stable sample has `initial=true` and `previous=nil`. This also applies when
the same path loads again, when all copied values remain equal, and when
the loader returns `false`. A mod that computes a delta should start over
whenever `initial` is true.

A [bound pose reader](scene-actor-spatial.md#bind-a-slot-pose-for-later-reads)
also checks the completion sequence before and after each call, including
the initial copy. A changed sequence ends the selection with `scene_changed`,
even on a failed load or a reload of the same path. A failed sequence
read ends it with `read_failed`. Sky checks the current map and a guarded
Actor reference without a loader sequence.

On both Nordics games, both Daybreak games and Horizon, a
[bound player location](scene-actor-spatial.md#track-one-player-selection)
uses the same sequence checks as a bound pose. For a one-time read,
`fdk.player_location_snapshot()` raises an error if a completion arrives
while copying the coordinates. A [player region watch](scene-actor-spatial.md#watch-a-saved-area)
reports `transition` in that case. A new sequence between stable samples
starts a fresh comparison, even when the player remains inside the region.
If reading the sequence fails, the watch stops and calls its optional
failure handler.

A Scene can gain or lose Actors within one load. The
[optional count check for slot poses](scene-actor-spatial.md#check-the-owning-scene-during-a-watch)
also starts a fresh comparison after a sampled mismatch. If the load
sequence changes during the read, `scene_changed` takes precedence.

Kyoto's [selector watch](scene-actor-spatial.md#watch-a-kyoto-character-by-selector)
can also distinguish different selectors within one load. If you require
a particular selector, a mismatch reports `actor_selector_changed`.
Without that requirement, the watch starts a new comparison when it sees
a different selector. The watch stays on its original direct slot.
If the character can move to another slot, [observe the selector across slots](scene-actor-spatial.md#watch-a-kyoto-selector-across-slot-changes).
That watch searches the same Scene path each time. It starts a new
comparison on a change of slot, slot count or match state. An unavailable
path interrupts it. A missing or ambiguous match delivers a count without a pose.

Before the first observed completion the empty cache is a valid starting
point. An unreadable sequence interrupts sampling. Handlers that take a
reason receive `read_failed` in that case. Interruption handlers run once
per consecutive gap. The sequence stays internal to the comparison.

For class counts, name counts and named transforms, pass a final
`on_interruption` function to resume after a failed copy. Without it, a
reader error with a stable sequence still stops the timer. A change in
the stored Scene identifier during a read reports `scene_changed` to the
handler. The handler may also receive `read_failed` during startup while
the inventory is unavailable. A failure inside either callback stops
the subscription.

For `query:observe_properties`, the fourth argument is the existing
zero-argument interruption handler. Add `true` as the fifth argument
to resume after a failed property copy on the six copied builds.
An existing four-argument call retains its error behavior.

```lua
local token = fdk.observe_scene_actor_class('.?AVTerrainActor@field@ysX@@', 0.1,
    function(current, previous, initial)
        if initial then print("New baseline") end
        if current then print(current.count) end
    end, false, function(reason)
        print("Waiting for a stable sample", reason)
    end)
-- Call fdk.cancel_timer(token) when the display closes.
```

Only observed completions provide this boundary. A matching sequence cannot
prove that an Actor survived or that the scene stayed unchanged. Use
`observe_scene_loads` for completion records. The Sky builds keep their
separate identity and guarded Actor checks.

## Bounded completion history

`fdk.scene_load_history()` copies the last 32 observed completions in
completion order. Each entry has the same `sequence`, `path` and
`succeeded` fields as the latest snapshot. An available observer with no
recorded completions returns an empty `entries` array.

```lua
if fdk.binding_kind('engine.scene_load_history') == 'typed' then
    for _, load in ipairs(fdk.scene_load_history().entries) do
        print(load.sequence, load.path, load.succeeded)
    end
end
```

`truncated` reports whether earlier observations are outside the buffer.
If the signed completion sequence reaches its maximum, the next completion
starts again at 1. It clears the accessible prior sequence and sets
`sequence_wrapped` for the remainder of the attachment. Polling can still
miss completions after the buffer fills. Use an entry's sequence to identify a
completion within its current sequence run. Unsupported builds and an
unverified owner or loader hook refuse the read.

Use `fdk.observe_scene_loads(seconds, callback)` to receive the new retained
completions as a batch on the mod's owner thread. The first nonempty poll
delivers the entries already in the buffer. Each later poll delivers only
new entries. `missed` counts entries evicted before delivery. If
`sequence_restarted` is true, the batch starts the new sequence and
`missed` is nil because the full gap is unknown.

```lua
local token = fdk.observe_scene_loads(0.05, function(batch)
    for _, load in ipairs(batch.entries) do
        print(load.path, load.succeeded)
    end
end)
-- Stop when the mod no longer needs Scene-load observations.
-- fdk.cancel_timer(token)
```

The interval is 0.01 to 60 game seconds. Callback values are owned. Cancelling
the timer, stopping the mod or reloading it ends that subscription. A failed
read or callback stops the timer and logs the error. The replacement mod can
subscribe again and receives the currently retained history.
[SceneLoadJournal example](../../examples/Mods/SceneLoadJournal/Scripts/main.lua)

The protected Nordics history test records `scene/logo.json` followed by
`scene/mp_s0001.json` on the known Adamas resume path. It compares the final
entry with the latest-snapshot API and with the independently stored field
path, then verifies the restored loader and Framework bodies.
The protected Proud Nordics callback check delivered both completions once,
reported no missed entry, and verified cancellation while owner updates
continued.
The same installed history command on Daybreak I, Daybreak II and Horizon
verified one completion each. The final loader path matched the fixture
exactly, and independent reads of the native name agreed before and after
the query. A visible field name alone cannot establish completion.
[Protected live tests](isolated-game-tests.md#verify-a-candidate-native-build)

## Independent contract and acceptance

Horizon has a separately pinned 2,655-byte loader at `0x6a0310` under executable
SHA-256 `d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b`.
It consumes four register arguments: RCX receiver, borrowed RDX path and opaque
R8/R9 values. All four forward unchanged; only field-manager return `0x32e46a`
publishes. The complete 6,043-byte caller, name copier, startup and Scene/Manager
constructors are pinned. No receiver is followed by the observer.

Its independent reader follows its own Manager root/member and copies the inline
native basename. Horizon removes a leading-dot extension too, unlike Daybreak's
normalizer, and caps the stored name at 31 bytes. The diagnostic comparison
refuses extension prefixes above 63 bytes because of the original temporary's
extent; this narrower comparison policy does not change native forwarding or the
public 255-byte input-copy policy. An opt-in isolated original-name-helper oracle
checks 143 deterministic cases with modeled CRT imports and normal cookie return;
it proves neither the complete loader nor receiver lifetime.

Fresh natural and automated VAR-halla fixture loads compared `scene/d6010.json`
with independently copied `d6010` and the Lua journal across reload. The title
background also loads `scene/e2000.json`; it is insufficient for fixture success.
Title and gameplay both use application state 4. The shared runner's version4
diagnostic preparation gates its two inputs on Horizon's own advancing title
phases 7 and 14. It exposes no public title API or native save loading. A recorded
builtin-resume experiment missed the completion; scene tests use post-attachment
Continue/confirmation instead. See [game tests](game-tests.md).

Proud Nordics has a separately pinned 257-byte loader at `0x3656a0` under
executable SHA-256
`34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e`.
Only the controller return site `0x300c64` publishes; other calls still forward
normally. Its complete 8,644-byte caller, Scene constructor, application
constructor/startup and base loader are pinned independently. The borrowed RDX
path is copied before forwarding RCX/RDX once; the native AL result is preserved.
The independent reader follows the application's direct main Scene member and
checks its separate full-path descriptor at `+0x710`, including length and NUL.
It does not reuse original Nordics' controller or `+0x718` layout. Two fresh
isolated Adamas loads compared `scene/mp_s0001.json` with this stored path and the
Lua journal across reload, with full native restoration and normal cleanup.

Daybreak II has a separate 5,349-byte loader at `0x59e960`, preserving its incoming
RCX receiver, borrowed RDX C string and AL boolean. Only the field-manager return
site `0x296230` publishes; its complete 8,837-byte caller and selected constructor,
normalizer and virtual bodies are pinned under executable SHA-256
`2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27`.
Bounded streaming hashing verifies every byte of this larger caller. It neither
truncates validation nor changes the application-state helper's separate limits.
Its independent diagnostic uses its own Manager root and Scene member layout.
The Montmart Bistro copied fixture compares `scene/c0000.json` with stored `c0000`.

Daybreak II's title background can itself publish `scene/e2001.json`; any successful
completion is insufficient to prove the requested save loaded. The shared runner
waits for the exact fixture path, native stored name, Lua journal and independent
application baseline. Its title and gameplay both use application state 4.
The bounded [preparation route](game-tests.md#repeatable-local-matrices) therefore
uses separate title-controller diagnostics before its two inputs.

Daybreak I uses its separately proved 4,883-byte loader at `0x40f8a0`, with
RCX Scene receiver, borrowed RDX name and AL completion boolean. Only calls
returning to the pinned field-manager site `0x20cedb` publish observations;
child/factory calls still forward normally. Complete loader, manager caller,
constructor, name copier and selected other caller/virtual bodies are pinned
under executable SHA-256
`089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a`.
The stored native field name is a basename with extension removed and at most
31 bytes. The public observation preserves the incoming path instead. Fresh
post-attachment Edith loads compared `scene/c0000.json` against independently
copied native `c0000`, exercised the Lua journal across reload, and verified full
loader/frame restoration, isolated saves and normal exits in two fresh processes.

On the earlier `-latest` runs, attachment after field readiness missed the
Edith load. The snapshot can stay nil until another completion. The protected
history command attaches before field readiness and observed the first
Edith completion on the same resume path. The earlier journal checks used
the normal Continue and confirmation inputs. Private preparation records
support repeating that route. See
[game tests](game-tests.md#repeatable-local-matrices). Version2 independently
checks title phases before both inputs; version1 retains an explicit calibrated
wait assumption. Neither supplies a native save-load API.

Observer installation validates pinned code at attachment time, before the first
Framework callback. It does not inspect receivers or invoke native game methods.
Snapshot queries still require the accepted owner/build/application context.
Loads that preceded attachment remain unobservable through this hook.

On executable SHA-256
`224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246`,
RVA `0x2fe310` is a 241-byte loader wrapper receiving a native Scene receiver
in RCX and a borrowed path pointer in RDX. It calls the original file reader
`0x69ea40`, preserves AL, updates the stored path at receiver `+0x718`, executes
its normal scheduling/completion path, and returns the preserved boolean. The
controller loader `0x2a3770` builds the path and invokes this wrapper. Full wrapper,
controller caller and application constructor bodies are pinned. No new native
load invocation is exposed.

The original scene-request prototype observed zero calls during save loading.
This observer instead follows the exercised root/controller path. Fresh isolated
Adamas save runs using `-latest` observed `scene/mp_s0001.json`, compared it to
the original native stored path, and exercised the real
[SceneLoadJournal mod](../../examples/Mods/SceneLoadJournal/Scripts/main.lua) before
and after reload. Known-path completion can occur while application state is
still loading; the runner separately waits for the fixture's baseline state 4.
State 4 alone also occurs at title and is never a generic gameplay predicate.

Use `--with-scene-loads --with-application-state --resume-latest --isolate-saves
--save-fixture '<private fixture directory>' --expected-scene-path
'scene/mp_s0001.json'` with either Nordics core scenario. The runner checks
native path, copied API, Lua journal, owner lifecycle and full additional loader
restoration. Original Nordics requires co-op disabled for its baseline.

Per-game scene/root layouts, argument/result ABI and natural loading paths need
independent verification before extending this API. Async Actor ownership and
arbitrary native save loading remain separate unsupported operations.


## Kyoto field-manager completions

The pinned Kyoto build `3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610`
uses its separately checked 6,035-byte loader at `0x50d3c0`. The observer preserves
RCX receiver, borrowed RDX path and AL boolean; only the field-manager return
`0x1ac6f7` publishes. The second built-in child caller still forwards without
publication. Fifteen complete dependency bodies cover selected callers, Scene
construction, factories and early virtual chains. Exceptions publish no completion;
late calls retain forwarding storage and the same shared cancellation policy.
This does not approve arbitrary modified vtables or establish receiver lifetime.

Its independent reader copies the full path at Scene `+0x54`, with length at
`+0x154` and a 255-byte/NUL bound. Scene `+8` is a resource pointer, not an inline
name; no Daybreak/Horizon normalization is used for this comparison. Fresh isolated
Story autosave loads compare `scene/d0052.json` with the native copy and Lua journal
across reload. Application state is **3** at both title and this field, so it cannot
alone identify gameplay. Title-background `scene/e9999.json` is insufficient.

The [shared test route](game-tests.md) uses version5 title/selection diagnostics.
It exposes no public Kyoto title API or native save-load operation. Native loader
and frame restoration, original saves and normal process exit remain separate
acceptance conditions.
