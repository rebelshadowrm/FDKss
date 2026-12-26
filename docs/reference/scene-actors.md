# Copied stored Actor records

Both pinned Nordics builds provide `scene_actors` and
`fdk.scene_actors_snapshot()`. This returns owned data for the same bounded main
Scene tree as [Scene class inventory](scene-inventory.md):

```lua
local copy = fdk.scene_actors_snapshot()
if copy then
    for _, actor in ipairs(copy.actors) do
        print(actor.class_name, actor.name_hex, actor.update_flags)
    end
end
```

The result contains `actor_count`, `scene_count`, `actors` and `atomic=false`.
Each row has a decorated `class_name`, lowercase `name_hex`, uint32 `name_hash`
and uint32 `update_flags`. Names preserve up to31 raw non-NUL bytes. Encoding
is unspecified; a truncated multibyte sequence remains byte data. Empty names,
duplicate names and duplicate copied rows are allowed. Array order describes this
copy's breadth-first Scene traversal and each primary array's order. It is not
an instance ID and must not be used to match objects across copies or reload.

The hash is copied separately. The original setter hashes its input after copying
at most31 bytes into storage; it may therefore describe more than the stored
name. A constructor writes hash0 and an empty setter input writes0xffffffff.
Neither value supplies persistent identity. Flags are opaque: a selected update
path tests some bits, but this API supplies no general active, visible, alive,
party or gameplay predicate. Stored references include inactive pools.

A checked absent Scene returns nil; an available empty Scene returns an empty
array and `actor_count=0`. Unknown builds/classes, malformed data, unreadable
memory and observed changes refuse. The copier checks length at Actor+0x30,
name bytes at+0x10, hash at+0x34 and flags at+0x18c. It requires a NUL exactly
at the declared length and none before it. Bytes after that NUL remain private;
setters can leave stale tail bytes. Selected destructors clear the first name
byte without resetting the length, so inconsistent teardown storage refuses.

The existing inventory bounds, metadata/collection pins, Framework owner and
application/scene guards apply. Five additional complete constructor, string
initializer/setter and destructor bodies are pinned for each build. Selected
paths do not prove all writers or exceptional callees. Parent-first rereads
include name storage and flags, and detect observed changes only. These are
non-atomic copies; readability, owner execution, worker joins and rereads do not
establish liveness, all-writer exclusion or same-address reuse safety. No game
method is called and no receiver/address/handle is returned or retained.

`runtime_status.py --scene-actors` returns the validated copy. The shared core
runner and matrix option `--with-scene-actors` / `with-scene-actors` require two
advancing independent/API comparisons at startup and on both sides of reload.
The report auditor checks all six packets, owner/progress and case declaration.
The independent reader is `tools/scene_actors.py`. The console retains its16KiB
text-result bound: a large status serialization refuses rather than truncating.
Full Lua Actor copies support up to 4,096 references. For larger trees, use
[inventory counts and direct pages](scene-inventory.md). Live acceptance
uses the recorded title and selected save states; recursive paths also have
original-code and synthetic coverage, not every live Scene layout.

`tools/export_scene_actors.py` transfers one owned copy in bounded pages and
writes the validated records to a JSON file. It supports the two independently
accepted Nordics field profiles. Inventory support on other games does not
approve their name/hash/flag layouts. Use an already loaded mod:

```powershell
python tools/export_scene_actors.py --game ysx --pid 1234 --mod HelloFDK --output captures/actors.json
```

The native snapshot is called once. Later pages read only its serialized owned
data, with8192-byte pages, a2MiB total bound and an overall deadline. Every live
query is bounded and bracketed by process/build identity checks. The ordinary
console result limit stays16KiB. Nil and available-empty copies remain distinct;
reloads, malformed metadata/pages/records and identity changes refuse transfer.
The file records the copied snapshot, process identity and transfer cleanup.
CLI output gives bounded counts and transfer details, not all records.

A unique cache key/token prevents deletion of unrelated Lua data. Cleanup is
attempted after success, errors and interruption. A lost begin reply is never
replayed: the serialized console must finish that request before accepting the
cleanup connection. A failed transfer writes a failure receipt; unconfirmed
cleanup remains explicit. Reconcile its cache without another snapshot:

```powershell
python tools/export_scene_actors.py --game ysx --pid 1234 --mod HelloFDK --cleanup captures/failed.json --output captures/cleanup.json
```

The original process/build/mod identity must still match. A missing cache or a
foreign token is preserved/reported; this operation never reloads a mod or
restarts a game. Pages preserve one copied value, not a live or atomic view.

The typed `engine.scene_actors` binding takes no arguments and returns exactly
Actor count, Scene count and packed172-byte records. Each little-endian record
contains uint32 length/hash/flags, a128-byte NUL/zero-padded class name and32
name bytes padded with zero after the declared name. Absence is exactly one nil.
The Lua wrapper validates arity, types, counts, lengths, class text and padding
before producing owned tables. Typed result string storage is bounded at1MiB,
allocated only for returned strings. The SDK annotation is
`include/fdkss/scene_actors.lua`. This does not enable Sky object handles or
Actor property/VM/native-call APIs on Nordics.
