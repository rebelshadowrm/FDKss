# Copied scene-load observations

The pinned **original Ys X: Nordics** build supports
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

## Independent contract and acceptance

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
'scene/mp_s0001.json'` with the original Nordics core scenario. The runner checks
native path, copied API, Lua journal, owner lifecycle and full additional loader
restoration. Co-op must remain disabled for this baseline.

Per-game scene/root layouts, argument/result ABI and natural loading paths need
independent verification before extending this API. Async Actor ownership and
arbitrary native save loading remain separate unsupported operations.
