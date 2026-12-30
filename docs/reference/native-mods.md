# Native C++ mods

Native Windows x64 mods use `Mods/<Name>/Native/main.dll` and the same `enabled.txt`
marker as Lua mods. Lua is optional; in a hybrid mod, native startup registers
bindings before `Scripts/main.lua` executes.

`FDKSS_SDK_VERSION` in [api.h](../../include/fdkss/api.h) names the
headers used at compile time. The [Lua runtime version](lua-api.md#runtime-version)
comes from the loaded library, which may be a different release. Keep
using the ABI version and table capacity checks during plugin negotiation.

Native and hybrid mods can [require providers](lua-api.md#require-another-mod)
by exact folder name. The loader checks `fdkss.requires` before loading
`Native/main.dll`. It starts providers first, updates them before their
clients and runs each client's native stop before retiring its providers
on shutdown. A provider can still be replaced while a client runs. Check
the instance on every snapshot read. The native snapshot reader becomes
available after startup and expires before the plugin's stop callback.

Implement [plugin.h](../../include/fdkss/plugin.h), export `FDKssPluginQuery`, and
return a version-1 exports table. Start and stop are required; update/event/filter
are optional. [NativeClock](../../examples/NativeClock/main.cpp) is a complete
example. Plugin callbacks use zero for success and provide an error buffer on
failure. Query negotiation rejects unsupported ABI/capacity.

NativeClock has now been exercised through the shared core runner on all eight
pinned games, including callback-thread comparison, reload and stop. Its
`native.clock` preserves its previous five values; a separate
`native.clock_callback_thread` binding reports the actual callback thread.
The legacy engine-property thread remains zero where that property is
unavailable. This proves the example's core lifecycle, not arbitrary plugins or
engine calls. Use `--native-clock` with its built DLL and an isolated test stage.
For repeated trials, declare `native_clock` in a `core-lifecycle` case of a
[local test matrix](game-tests.md#repeatable-local-matrices) to archive and audit
the exact DLL and Lua script used by each run.

### Build the example against an installed SDK

Use Visual Studio 2022 and CMake 3.24 or newer. From a separate writable
directory, point `$prefix` to an absolute path containing the Windows install:

```powershell
cmake -S "$prefix/examples/NativeClock" -B build-native -G "Visual Studio 17 2022" -A x64 "-DFDKSS_INCLUDE_DIR=$prefix/include"
cmake --build build-native --config Release
```

In an isolated Mods directory, create `NativeClock/enabled.txt`, place
`build-native/Release/main.dll` in `NativeClock/Native`, and copy the
installed `bin/Mods/NativeClock/Scripts` directory into `NativeClock`.
The [standalone host](installation.md#run-the-standalone-host) can load this example
alongside Lua mods and execute its native clock binding without a game process.
See the [release checks](release-definition.md#stage-a-windows-candidate) for
the reproducible installed-package scenario.

### Discover host bindings during native startup

A mod can export `FDKssPluginStartWithBindings` and keep the ordinary ABI 1
start callback for older hosts. Supporting hosts call the extended start once.
Pass `host->context`, an exact binding name, and a `fdkss_binding_info` to the
supplied `describe` function. It returns `FDKSS_OK` for a lookup, with kind
`FDKSS_BINDING_ABSENT`, `FDKSS_BINDING_STRING` or `FDKSS_BINDING_TYPED`.
The lookup covers the same global operations available through `host->invoke`
and `host->call_string`. A plugin's Lua-local registrations have their own scope.

When `has_signature` is set, the caller owns the ordered `parameters` and
`returns` arrays and their counts. Zero counts are valid. A typed binding can
also have a dynamic signature. Inspecting it never executes the operation.
The owner thread can query again through the plugin's stop callback. NativeClock
uses the lookup to select its optional engine thread property at startup.

### Declare a typed binding's signature

After registering typed bindings in `start`, a plugin may export
`FDKssPluginDeclareSignatures` with the declaration in `plugin.h`.
Call its `add` function once for each local binding with a fixed shape.
NativeClock declares zero parameters and one integer result for
`native.clock_callback_thread`. Lua code can inspect this declaration
with `fdk.binding_signature("native.clock_callback_thread")`.

The runtime copies the two ordered type lists, checks the arguments before
calling the binding, and checks all returned values before handing them to
the caller. An invalid return can still follow a callback with side effects.
A failed declaration rejects the candidate and runs its stop callback.
Older hosts ignore this export. A plugin supporting them should keep its
own input checks. Standalone hosts and engine adapters can register the
same contract with `fdkss_register_typed_native_signature`.

### Publish a snapshot for other mods

Export `FDKssPluginBindSnapshotPublisher` to receive a publication function
and the mod's context after startup. On the owner thread, pass the context,
channel, format version, byte buffer, length and result pointer. A successful
publication returns its revision. An empty non-null buffer publishes an empty
value. A null buffer with zero length removes that version and reports whether
it existed. The runtime copies the bytes before the function returns.

NativeClock publishes `update_counts` version 1 on its first update and every
60 updates by default. Any Lua mod can get the four space-separated decimal integers
(frame, pre-update count, post-update count and callback thread ID) with
`fdk.read_mod_snapshot("NativeClock", "update_counts", 1)`. Embedding
applications can use `fdkss_read_mod_snapshot`. Both readers see the active
provider's revision and instance. Failed reloads retain the previous
provider. Unloading releases its publications. Older hosts skip the export.

### Read another mod's snapshot

Export `FDKssPluginBindSnapshotReader` and keep the supplied read function
and context in plugin state. During an owner-thread update, pass the provider
name, channel, version, destination buffer and capacity. The host copies the
bytes and returns their size, provider instance and revision. A missing value
returns three zeros. A short buffer receives no bytes and the returned size
tells you how much space the complete value needs. Pair instance and revision
when checking for changes across provider reloads. Reads become available
once the plugin is loaded and expire before its native stop callback.

Enable the ClockSettings Lua example alongside NativeClock to publish every
ten updates. In the ClockSettings console, `return set_clock_sample_frames(5)`
changes the interval to five updates. Calling the function with no argument
withdraws the setting. NativeClock accepts a single unsigned byte from 1 to
255 in channel `sample_frames`, version 1. It uses its default interval of
60 when the provider unloads, the value is absent or malformed, or the host
does not offer snapshot reads.

### Observe another mod's latest snapshot

Export `FDKssPluginBindSnapshotObserver` to receive `observe` and `cancel`
functions. Supply the mod context, provider, channel, version, callback and
callback state. Register during this export or from a loaded owner-thread
callback. The host returns a token owned by this plugin instance.

The first owner tick delivers the current value, including when the provider
published before the observer registered. Later ticks deliver changed
revisions, publisher replacement and withdrawal. The poll runs before update
callbacks. A missing value has a null byte pointer and zero instance,
revision and length. A published empty value has a nonzero instance and
revision. Copy bytes during the callback if you need them later.

Each plugin instance can hold up to 16 observers. The callback can cancel
its own token or another token owned by the same instance. A subscription
created during delivery starts on the next tick. An error removes that
subscription. The host removes all subscriptions before native stop.

NativeClock observes ClockSettings and applies the sampled interval on the
same owner update. Hosts with the earlier snapshot reader export use the
reader for the same setting.

### Send messages to other mods

Export `FDKssPluginBindEventSender` to receive a send function and context.
A loaded plugin can queue up to 4,096 bytes per message on its owner thread.
A successful send returns a positive sequence. A full queue returns `FDKSS_OK`
and sequence zero so the producer can decide whether to retry. The host copies
the bytes before returning. Empty payloads are allowed.

NativeClock sends each update-count sample on channel `update_counts`, version 1.
With ClockSettings enabled, run `token = watch_clock_counts()` to print each
delivered sample. Use `fdk.off(token)` to stop the display. A compiled consumer
can subscribe to `mod.NativeClock.update_counts.1` through its ordinary event
callback. The three arguments are the bytes, sequence and publisher instance.

### Subscribe to selected events

Export `FDKssPluginSubscribeEvents` to choose which event names reach the
plugin's `event` callback. The host calls the export after `start` succeeds.
For example, NativeClock subscribes to the pre and post update observations.

```cpp
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginSubscribeEvents(
    void *, fdkss_add_event_fn add, void *sink, char *, size_t) {
    return add(sink, "hook.application.update.pre") ||
           add(sink, "hook.application.update.post");
}
```

The host copies exact names during that call. An empty selection suppresses
all observer events. Plugins that omit the export receive the existing
broadcast stream. Update, stop and filter callbacks follow their own
contracts. A rejected subscription calls `stop` on the candidate. A successful
reload installs the new selection with the new plugin state. Older hosts
ignore this optional export, so plugins targeting them must recognize the
events they handle in their callback.

Use the supplied host table for logging, registering bindings and invoking engine
APIs rather than importing a particular loaded `fdkss.dll`. Registration is
startup-only and bindings belong to this mod. Host calls are synchronous on the
runtime owner thread; borrowed arguments, result sinks, host and context must
not outlive their documented callbacks/state. Never start engine work in DllMain.
Stop must release state, join owned threads and tolerate partial startup.

Native reload uses shadow copies so rebuilt source DLLs can be replaced.
Use the exact mod folder name. A hybrid mod can [queue its own replacement](lua-api.md#reload-one-running-mod)
from Lua. Finish writing both components first. If one is absent, the
loader may accept the other as a standalone mod. On failure the previous
mod keeps running. A successful replacement shuts down the old state. Startup
side effects are not automatically rolled back. An update/event
failure disables the affected native component. C++ access does not expand the
verified engine API: arbitrary receivers, lifetimes and signatures remain
unsupported until independently established.

For embedding/runtime adapters use [api.h](../../include/fdkss/api.h). Create,
start, tick, emit and destroy on the owning thread. Cross-thread and reentrant
operations are refused. Engine adapters require independently pinned executable
and dependency contracts; supplying a new hash alone does not enable a game.
