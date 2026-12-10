# Copied stored scene identifiers

`fdk.scene_identity()` provides a shared Lua entry point across the eight pinned
builds. On Sky it reads the current scene's `map_id`. The other adapters forward
their stored `path` or `name` copy. Each result contains `kind`, `value` and
`atomic=false`. Nil means the selected reader reported an absent or empty
identifier. An unregistered reader or invalid native value raises an error.
Use `fdk.observe_scene_identity(seconds, callback)` for owned timer samples and
cancel with `fdk.cancel_timer(token)`.

```lua
local scene = fdk.scene_identity()
if scene then print(scene.kind, scene.value) end
```

The value keeps its original representation and describes the sampled stored
field. The call leaves file paths, load completion and gameplay predicates to
their existing APIs.

The pinned original Nordics, Proud Nordics, Kyoto, Horizon and Daybreak I/II builds expose `fdk.current_scene_snapshot()`.
`game.capabilities.current_scene` advertises this operation while its required
scene observer is enabled. The result is an owned table, or nil when the checked
root is absent or its identifier is empty:

```lua
local scene = fdk.current_scene_snapshot()
if scene then
    print(scene.kind, scene.value) -- Nordics/Kyoto: path; Horizon/Daybreak: name
end

local token = fdk.observe_current_scene(0.25, function(current, previous, initial)
    print(current and current.value or "absent", initial)
end)
-- fdk.cancel_timer(token) stops sampling; mod lifecycle cleanup also cancels it.
```

Both Nordics builds and Kyoto copy the stored full path, such as `scene/d0052.json`, with `kind="path"`
and a maximum of 255 printable ASCII bytes. Horizon copies the stored normalized
name, such as `d6010`, with `kind="name"` and a maximum of 31 bytes. Daybreak I/II
copy their own normalized name, such as `c0000`, under the same 31-byte bound. All tables
have `atomic=false`. An original path cannot be reconstructed from a
stored name. The API takes no arguments and exposes no native address or handle.

The value describes the identifier in the sampled root's Scene storage. These
games can write it before a later load fails, and deletion can precede pointer
clearing. It therefore supplies no load-success, gameplay-readiness, ownership
or retained-object guarantee. Repeated reads can detect changes observed during
copying; they cannot exclude same-address reuse or every concurrent writer.
Unreadable, malformed or observably changing native records refuse the query.
The copy also refuses when the load journal advances between its two reads,
including when a completed load uses the same identifier.
Nil means checked absence or an empty identifier, rather than an error fallback.

Each query uses bounded `ReadProcessMemory` copies on the verified Framework
owner. It checks the game's own root, applicable Manager self link, table identities,
Scene member and bounded string descriptor, then rereads the consumed record
and chain. Complete original constructor, writer and teardown bodies are pinned
separately for each build. The existing observer's owned entry patch, full tail
and application context are checked around the copy. These are scoped integrity
and observation checks; no native game method is called by this operation.

Kyoto uses Manager root `0xb6dcb8`, Scene member `+0x198`, full path `+0x54` and
32-bit length `+0x154`. Horizon uses root `0xd600b8`, member `+0x148`, name `+0x8`
and length `+0x28`. Daybreak I uses root `0x90d4b8`, Scene member `+0xe8`,
Manager/Scene tables `0x7cca48`/`0x7cec50`; Daybreak II uses root `0xa7e3f0`,
member `+0x128`, tables `0x9246f8`/`0x926ea0`. Their own name descriptors use
`+0x8`/`+0x28`. Each Daybreak profile pins 15 complete original constructor,
writer, initialization and teardown families. A zero-length descriptor must also contain a terminal NUL.
Both Nordics profiles instead select CApp's main Scene member `+0x480`.
Original Nordics uses root `0xc0fdb8`, CApp/Scene tables `0xa5a590`/`0xa65be8`
and path record `+0x718`; Proud Nordics uses root `0xd2a280`, tables
`0xb3ebf0`/`0xb4bcb8` and record `+0x710`. Each record stores a pointer at
`+0`, a four-byte inline buffer at `+8`, length at `+0xc` and allocation capacity
at `+0x10`. Capacities up to four require the inline buffer; larger capacities
require separate storage. The bounded copier checks capacity against length,
the terminal NUL and every consumed descriptor/buffer byte. Empty or missing
records and malformed or unreadable records retain the same distinct behavior.
Buffer freeing can precede pointer clearing. These profiles copy the selected
main Scene's identifier without claiming a generic current-world receiver.
Exact executable hashes and profile tables remain mandatory; other games refuse
this binding. See [supported builds](installation.md).

`observe_current_scene` samples every 0.01..60 seconds and delivers an initial
copy followed by changes or disappearance. Callback arguments are independent
owned tables. Polling can miss intermediate values and is not an engine event
stream. [CurrentSceneObserver](../../examples/Mods/CurrentSceneObserver/Scripts/main.lua)
is a runnable example with structured status output and normal lifecycle cleanup.
As with other owned timers, a reader or callback error cancels the sampler and
is logged. Reestablish a verified attachment/context before creating a new one;
the last delivered copy does not become fresh merely because it remains readable.

The [status tool](tools.md) includes this section with `--current-scene`;
the non-Sky external inspector displays supported/available/snapshot values.
The shared runner's `--with-current-scene` checks startup and before/after reload
copies against the independent `tools/current_scene.py` reader, owner progress
and the observer. With a known-save scene test it also requires that fixture's
exact stored identifier. See [game tests](game-tests.md). Synthetic tests and
opt-in original-code tests exercise different acceptance layers.

For an existing verified attachment, `game_state_trace.py --current-scene`
adds independent stored-field copies to the passive recording. Add
`--scene-identifier c0000` (or the selected profile's exact stored path/name)
to wait for consecutive progressing matches. This option implies scene copies;
an optional `--state-id` combines through AND. Unknown profiles, malformed targets
and unsupported representations refuse before querying a process. Source changes
reset the streak, while stable native/API disagreement ends the recording.
It performs no launch, input, injection, reload, native game call or memory write.

Use [scene-load snapshots](scene-loads.md) when the intended value is the latest
observed loader completion and its boolean result. That cache can describe an
earlier load; it is never substituted for an unavailable stored-field copy.
