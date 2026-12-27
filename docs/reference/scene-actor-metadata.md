# Copied stored Actor metadata

Both pinned Nordics builds, Daybreak I/II, Horizon and Kyoto expose
`fdk.scene_actor_metadata_snapshot()` through `scene_actor_metadata`. This copies
separately verified base-Actor string slots and opaque update flags from the
bounded Scene tree. It returns values without addresses, handles or game calls.
The older [name/hash API](scene-actors.md) keeps its Nordics-only scope.

```lua
local snapshot = fdk.scene_actor_metadata_snapshot()
if snapshot then
    for _, actor in ipairs(snapshot.actors) do
        for index, field in ipairs(actor.strings) do
            print(actor.class_name, index, field.hex, field.hash)
        end
    end
end
```

The snapshot contains `actor_count`, `scene_count`, `string_hashes`, `actors` and
`atomic=false`. Each Actor row has `class_name`, `update_flags` and `strings`.
Each string has raw lowercase `hex` bytes and an optional uint32 `hash`.
`string_hashes` gives hash availability per slot, including for an empty copy.
Missing hashes are nil in Lua and null in exported JSON; no hash is fabricated.

| Pinned profiles | Stored slots | Hash availability | Raw flag offset |
| --- | --- | --- | --- |
| Both Nordics | One at Actor+0x10, length+0x30 | Opaque stored word+0x34 | +0x18c |
| Daybreak I | Two at+0x10/+0x34, lengths+0x30/+0x54 | Neither slot stores the Nordics hash | +0x1a8 |
| Daybreak II | Two at+0x10/+0x34, lengths+0x30/+0x54 | Neither slot stores the Nordics hash | +0x18c |
| Horizon | Two at+0x10/+0x38, lengths+0x30/+0x58 | Unproved auxiliary words+0x34/+0x5c are omitted | +0x18c |
| Kyoto | Two at+0x10/+0x38, lengths+0x30/+0x58 | Unproved auxiliary words+0x34/+0x5c are omitted | +0x190 |

Each slot has32 bytes of native storage and a maximum copied length of31.
Declared lengths, the exact NUL position and absence of earlier NULs are checked.
Bytes beyond the declared string remain private even when setters leave stale
tails. A destructor clearing a nonempty string without its length causes refusal.
String encoding and the semantic roles of the slots remain unassigned. Nordics
hashes can describe an untruncated setter input and supply no persistent identity.
Flags are opaque; counts and class presence include pools and imply no active,
party, gameplay-ready or loading-success predicate.

Full metadata copies use the [full record limits](scene-inventory.md) of
4,096 stored references, 128 Scenes and depth 16. They require exact executable/type/collection pins,
Framework owner, application/Scene context and parent-first source rereads.
Nordics reuses its own five stored-field body pins. Each Daybreak has four own
complete constructor, initializer and teardown pins. Daybreak I initializer call
sites consume the stored count for byte copying and the NUL index; linked helper
bodies and their callable ABI remain unmodeled. Daybreak II has separately named
length/copy imports. These selected paths do not prove all setters, writers,
exceptional effects or receiver lifetime. The copier invokes none of them.

Horizon pins three complete constructor/reset paths; its constructor inlines
both counted-string initializations with separately named length/copy imports.
Kyoto pins its three registered constructor, initializer and reset paths. Its
unregistered base slot0 accessor is excluded from complete-family pins and is
not a proved deleting destructor. Only the verified counted slots and flags are
copied: auxiliary-word semantics remain unproved and no hash is supplied for
them. Reset string clears do not establish all destruction or ownership paths.

Checked absence returns nil; an available empty Scene retains its slot descriptor
and an empty Actor list. Malformed, unreadable, unknown or observably changing
sources refuse. No receiver survives the query. Readability, owner execution,
worker joins and rereads do not establish atomicity, liveness or ABA exclusion.
Mutating held tables changes only the copy. Other field profiles remain refused.

`runtime_status.py --scene-actor-metadata` uses bounded pages for the complete
copy and includes its cleanup receipt. The independent reader is
`tools/scene_actor_metadata.py`. Shared core/matrix option
`--with-scene-actor-metadata` / `with-scene-actor-metadata` compares two advancing
samples at startup and before/after reload. Saved reports check all six packets,
the exact field build, hash availability, source equality, owner/progress,
transfer byte/page counts, cleanup and matrix declaration.

## Count Actors by stored name

`fdk.scene_actor_name_count(slot, name, class_name)` counts references whose
stored bytes match in the selected one-based slot. The optional class name
restricts the scan to one exact RTTI declaration. `name` is case-sensitive and
accepts up to 31 bytes without NUL. Use the string slots listed for the pinned
game. The result contains `count`, `scene_count`, `slot`, `stored_name`, the
optional `class_name` and `atomic = false`. A verified loaded Scene with zero
matches returns a count of zero. Checked Scene absence returns nil.

```lua
local token = fdk.observe_scene_actor_name_count(1, 'mp_s0001', 0.5,
    function(current, previous, initial)
        if current then print(current.scene_value, current.count) end
    end, '.?AVTerrainActor@field@ysX@@')
-- Cancel with fdk.cancel_timer(token).
```

The observer accepts intervals from 0.01 through 60 seconds. It reports the
first stable sample and later changes in count, Scene count, stored Scene
identity or checked absence. It skips a sample when its bracketing Scene IDs
differ. A new [observed load](scene-loads.md#scene-observer-baselines)
starts a fresh baseline, even with the same stored Scene identity.
An optional sixth argument after `class_name` is an interruption callback.
It receives `scene_changed` or `read_failed` once per gap and enables
recovery after a failed copy. Pass `nil` for an omitted class filter.
The sample callback receives independent Lua tables. Equal-count Actor
substitutions can pass between samples. The native scan reads only the chosen
string field from each candidate and returns scalar counts.

`export_scene_actor_metadata.py` has the same existing-mod, identity, deadline and
token-specific cleanup behavior as [owned-record export](scene-actors.md):

```powershell
python tools/export_scene_actor_metadata.py --game daybreak2 --pid 1234 --mod HelloFDK --output captures/metadata.json
```

The typed `engine.scene_actor_metadata` operation returns Actor count, Scene
count, string-slot count, a hash-availability bitmask and packed212-byte records.
Absence is exactly one nil. Each little-endian record has uint32 flags,128-byte
NUL/zero-padded ASCII class text and two40-byte slots (uint32 length, uint32 hash,
32 name bytes). Unused slots, absent hashes and string tails must be zero. The
Lua wrapper rejects wrong arity, invalid bounds/masks, text or padding. The full
4096-record payload is868352 bytes, below the existing1MiB typed-string bound.
The ordinary console text bound remains16KiB. This does not enable retained
Actor/property/VM/native-call APIs on these games.
