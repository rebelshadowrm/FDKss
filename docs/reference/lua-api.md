# Lua mod API

The [editor SDK bundles](copied-api-sdk.md) include common runtime declarations
for all eight pinned games. Generate the bundle for your target build to get
its engine declarations alongside the shared API.

## Mod layout and lifecycle

```text
Mods/MyMod/enabled.txt
Mods/MyMod/Scripts/main.lua
Mods/MyMod/Scripts/helper.lua
```

Mod names use ASCII letters, digits, underscores and hyphens. Before
startup the loader logs and skips invalid names. If it cannot scan the
Mods directory, no mod starts and the host can retry. Use the exact
folder name, including case, even on Windows. With only `MyMod` installed,
`reload mymod` fails before startup. Distinct directories on case-sensitive
filesystems can have names that differ in case. Unload before renaming a mod.
If two case variants link to the same directory, startup loads one copy.
It prefers a real directory to a symlink, then the first name in lexical
order. If a game refresh finds a case-only rename before startup, it keeps
the old mods and asset index. A failed scan or ambiguous rename consumes
pending self-reloads and reports `failed`. Restore the original spelling
and request a fresh scan, or disable the renamed folder, refresh, then
enable and refresh it again. If the enabled names change during startup
or indexing, Sky keeps the previous asset index. Completed mod changes
still stand. Finish editing the folders before refreshing.
The marker enables initial loading. Deleting it leaves a running instance in
place until it is unloaded or the game refreshes the enabled mods. In the
[standalone host](installation.md#run-the-standalone-host), `unload MyMod` stops
the running instance, clears its queued reload and withdraws its published
snapshots. It leaves the marker alone. If the mod is still enabled, start
it again with `reload MyMod`. Unload any clients that require it first.

Each Lua mod has its own state. By default mods start in alphabetical order. A mod
can [require other mods](#require-another-mod) to start first. Shutdown
runs in reverse order.

```lua
local elapsed = 0
fdk.on('start', function()
    print('Loaded', fdk.mod_name, fdk.version)
end)
fdk.on('update', function(dt)
    elapsed = elapsed + dt
end)
fdk.on('stop', function()
    print('Stopping after', elapsed)
end)
```

### Runtime version

`fdk.version` reports the release compiled into the running FDKss
library, including the prerelease suffix, without the leading `v`.
For example, `exec HelloFDK return fdk.version` prints `0.8.0-rc.32`
in the RC32 standalone host. RC31 still reported `0.3.0`.
Check the binding kind and signature before using a feature.
A version string alone cannot identify a game build or prove support.

### Callback registration

Use `fdk.on(event, callback)` during initialization, in a running mod's
console, or inside a callback. Handlers run in registration order. Adding one
during delivery makes it eligible for the next emission. Removing one with
`fdk.off(token)` takes effect immediately, including for a later handler in
the same emission. A late subscription sees future events. An error is logged
and disables the failing callback. `require('helper')` searches this mod's Scripts directory.
Standard Lua libraries are available; mods are trusted local code, not sandboxed.

Reload starts a replacement state before stopping the old one. A failed script or
startup retains the previous state. Globals reset on successful reload; candidate
startup side effects cannot be rolled back automatically. Handle overlap in mod
startup/shutdown. Request a reload explicitly after editing a script.

### Require another mod

To start `AlphaClient` after `ZuluService`, put this line in
`Mods/AlphaClient/fdkss.requires` alongside `enabled.txt`.

```text
ZuluService
```

Enable both mods. If the service publishes a snapshot during startup,
the client can read it at the top of `Scripts/main.lua`.

```lua
local value, revision, instance = fdk.read_mod_snapshot("ZuluService", "ready", 1)
if value == nil then
    print("ZuluService has no ready value for schema 1")
end
```

The declaration guarantees lifecycle order. It cannot guarantee a particular
service version or value. A provider can withdraw a publication or be
replaced. Check the schema, instance and revision on subsequent reads.

Use one exact folder name per line, including case. Spaces and tabs around
names, blank lines and whole lines beginning with `#` are allowed. Use
ASCII text with LF or CRLF. A leading UTF-8 byte order mark is optional.
The file must be a regular file of at most 16,384 bytes with at most
128 distinct names of up to 255 characters each. Duplicate names, paths,
inline comments and symbolic links are rejected. An absent or empty
file declares no requirements. An unreadable declaration blocks startup.
An empty `Scripts/main.lua` is valid. If the loader cannot read the entire
entry script, the attempt fails before it runs any of that script.
Finish edits and release file locks before loading or refreshing mods.

The loader checks declarations before entering mod code. Among mods
whose providers are ready, the first folder in ASCII order starts next.
A missing, disabled, invalid or failed provider blocks its consumers,
including indirect ones. A cycle blocks all its members and their
consumers. Look in the log for the mod name and failed requirement.
Independent mods can still start. Updates follow the resulting order.
During shutdown each client stops before its providers, including native
stop callbacks.

An explicit reload checks the proposed requirements against running
mods. Load any new providers first. If several mods request replacement
on one tick, providers go first. A failed provider attempt also skips its
waiting consumers that tick. Retained instances keep their old requirements
and report `failed` for the skipped request. Replacing only a provider
leaves its consumers running. A successful edit can change the mod list
order, so look up a mod by name again after a change. In the game,
`fdk.decode_json(fdk.call("game.mod_names"))` lists the committed names
in delivery order. During startup this list can still be incomplete.

A full game refresh retires disabled providers and their current
dependents in reverse order. It then tries the enabled set using the
new declarations. Restore the provider and refresh again to start its
clients. A failed replacement keeps its previous instance only while
that instance's required mods are still running. Hosts using `fdkss_unload`
must unload clients first. For splitting or merging folders, finish the
edits before starting a refresh.

### Reload one running mod

Call `fdk.request_self_reload()` in a running mod's console or a callback.
It returns true for a new request and false if the same instance already
has one queued. It takes no arguments. The current callback can finish and
other handlers still run. Startup and stop callbacks cannot queue a reload.

For example, enter these commands in a host with `MyMod` enabled.

```text
exec MyMod return fdk.request_self_reload(), fdk.reload_status()
tick 0.016
exec MyMod return fdk.reload_status()
```

The first command returns `true` and `queued`. At the beginning of the
next valid owner tick, before messages, snapshot watches and updates, the
runtime tries one replacement for that name. On success the new state
reports `idle` if it still has a script and has made no new request.
Old timers, Lua callbacks, pending self-reload requests and undelivered
messages from the old instance do not carry over. Other mods keep running.
The loader uses the files currently present. Finish updating both files
of a hybrid mod before reloading. Removing the DLL can leave a Lua-only
mod, and removing the script can leave a native-only mod.

A missing marker or failed candidate leaves the old instance running.
`fdk.reload_status()` then reports `failed`. Check the log, fix the cause
and request another attempt. There is no automatic retry. The status is
`inactive` during startup and stop. Unloading discards a queued request.
An explicit reload of the same name consumes the request even if it fails.
In a game, `fdk.call("game.request_reload")` refreshes the full enabled
set. The game rejects refresh requests during startup and stop. Stop and
detach take priority over a refresh. A full refresh pending at the tick
boundary takes priority over a self-reload. Requesting both together
causes one refresh. An individual request does not refresh the asset overlay.

`fdk.invoke("game.console_enqueue", name, source)` requires a running
sender and target. If either instance retires before delivery, the
request completes with an error and the source never runs. Check
`fdk.invoke("game.console_result", id)` for phase, status and text.
Commands entered directly in the developer console target the named
mod when they run.

On the next browser update, the Sky adapter cancels pending Lua browser
requests from retired instances, including property writes and getter
calls. It also drops their watches. Each instance owns its watches even
when two mods watch the same field. Watches created directly in the UI
remain separate. Reload cannot undo a write that already ran.

## Calls and values

`fdk.save_new_data(filename, bytes)` publishes a file under the calling mod's
`Data` directory. It returns true for a new file and false when another writer
already created that filename. Readers see a complete file. Use
`fdk.read_data(filename)` to retrieve the bytes, or nil when the file is absent.
Data survives Lua reload and game restarts in the same installed mod directory.
The file limit is 64 KiB. Filenames accept up to 96 ASCII letters, digits,
spaces, underscores, hyphens and periods. Leading or trailing spaces and
periods and reserved Windows device names are refused.

`fdk.decode_json(bytes)` reads a UTF-8 JSON value of up to 64 KiB.
Objects become Lua tables with string keys, arrays use one-based integer
keys, and JSON null becomes `fdk.json_null`. Empty objects and arrays both
produce empty tables. Signed 64-bit integers remain exact. Malformed input,
duplicate member names, out-of-range integers and more than 64 levels of
nesting raise a Lua error.

`fdk.encode_json(value)` returns compact UTF-8 JSON up to 64 KiB and sorts
object keys by byte value. It accepts strings, finite numbers, booleans,
nil, `fdk.json_null` and plain tables. String-keyed tables become objects.
Tables with dense integer keys starting at one become arrays. An empty plain
table becomes an object. Start with `fdk.json_array()` for an array that
should stay an array even when empty. Use `fdk.json_null` for a null array
element. Mixed or sparse keys, cycles, invalid UTF-8 and nesting beyond
64 levels raise a Lua error.

`fdk.list_data()` returns an array of portable regular filenames in bytewise
order. A missing Data directory returns an empty array. The call reads names
without opening files or descending into subdirectories. The limit is
4,096 directory entries, including hidden names and subdirectories.
One scan can see both temporary and final names during publication.
If the count exceeds the limit, the reader rechecks staging names and
discounts only those that have disappeared. An oversized directory
raises an error. The reader also refuses a scan if it encounters an
8,193rd entry. A subsequent read checks the file and its size again.

On Windows, `save_new_data` reserves one entry for the complete write.
At 4,095 entries one new file fits. At 4,096 a new name raises a Lua
error. An existing name still returns false. Concurrent writers in the
same directory can get a busy error for a new name. Use `pcall` and check
the latest state before retrying on a later update. An in-progress
listing may still show the previous revision.

Keep all writers on the same runtime version and machine. The guard
requires a local filesystem with directory identities and a rename
that refuses to replace a file. The Linux standalone host uses directory
locking and `renameat2` with `RENAME_NOREPLACE`. Builds using the hard-link
fallback need two free entries. Earlier runtimes and external tools can
still overfill the directory. Stop writers and back up the directory
before moving any known obsolete files out. An interrupted write can
leave a filtered `.pending-` file that still counts toward the limit.
FDKss never guesses which leftovers are safe to remove.

### Revisioned mod settings

Copy `include/fdkss/configuration.lua` into your mod's `Scripts` directory.
The module uses the Lua Data API and can store settings such as a Details
meter grouping preference or the selected preset for a Quartz loadout.

```lua
local configuration = require('configuration')
local settings, revision = configuration.read('details')
settings = settings or {group_by = 'actor', include_healing = true}
settings.include_healing = false
local ok, saved_revision, reason = pcall(configuration.commit, 'details', revision, settings)
if not ok then
    print('Settings write failed', saved_revision)
elseif not saved_revision then
    print(reason)  -- read again before deciding how to merge the change
end
```

`read(key)` returns the decoded value and its revision. A missing key returns
`nil, 0`. Use the returned revision for `commit(key, revision, value)`. If a
writer publishes first, `commit` returns `nil, "revision conflict"`. Read the
latest revision before reapplying an intended change. Invalid JSON, I/O
errors, busy writers and storage limits raise errors. The caller owns the
settings schema. A successful commit does not guarantee durability after
power loss or make a game action and its record one transaction.

Keys use 1 to 64 lowercase ASCII letters, digits, hyphens or underscores.
Each successful commit creates an immutable revision file in the calling mod's
Data directory. Keep the revision files together across reload or restart.
The normal 64 KiB file and 4,096-entry directory bounds apply. The standalone
`fdk_mod_configuration` CTest exercises the Data and JSON primitives with
settings keyed by all eight game profiles and a synthetic Quartz fixture.

### Keep one journal per save

Use `configuration.for_save(profile, identity)` when the same mod also
stores data specific to a playthrough. Supply a stable label for the
save you mean to address. This example uses two synthetic labels.

```lua
local config = require('configuration')
local a = config.for_save('sky1', 'campaign-a')
local b = config.for_save('sky1', 'campaign-b')
local receipt, revision = a.read('receipt')
if revision == 0 then
    local ok, saved, reason = pcall(a.commit, 'receipt', 0, {received = 17})
    if not ok then
        print('Journal write failed', saved)
    elseif not saved then
        print(reason)  -- another writer won, read again before proceeding
    end
end
local other, other_revision = b.read('receipt')
local shared, shared_revision = config.read('receipt')
```

Each journal exposes the same `read` and `commit` functions as the global
settings module. The profile, identity and key together select the
revision history. With empty storage the first write to A leaves B and
the global key at revision zero. Opening A after reload or restart
reads its saved value.

The eight profile IDs are `sky1`, `sky2`, `ysx`, `ysxpn`, `daybreak1`,
`daybreak2`, `kyoto` and `horizon`. In a game, the profile must match
the [pinned build](installation.md#pinned-game-builds). The standalone
host accepts any of these IDs for testing. Both identity and journal key
use 1 to 32 lowercase ASCII letters, digits, hyphens or underscores.
Missing or invalid profiles, identities and keys raise errors.
As with global settings, omitting the value in a commit stores JSON
`null`. Reading it returns `fdk.json_null` and a positive revision.
Use dot syntax as shown.

The module reserves `fdk-sv1.<profile>.<identity>.<key>.<revision>.cfg`
in the mod's Data directory. Global files keep their existing
`fdk-config-` names and 64-character key limit. Both namespaces share
the directory capacity and each revision consumes one slot. Back up
complete histories together and preserve the exact lowercase filenames.
If a journal revision has changed case, reads and commits for that key
raise an error. Restore the original names from a verified backup before
continuing. After an interrupted write, read again before deciding
whether to retry.

A journal stays bound to the label you supplied. It cannot detect
save loads, distinguish reused slots, or follow a game rollback.
Stop writing when the active identity is uncertain and obtain the
appropriate journal when it is known again. A received command
does not prove its gameplay effect was applied.

### Call native bindings

`fdk.call(name, input_string)` invokes a registered string binding.
`fdk.invoke(name, ...)` invokes a typed binding with nil, booleans, signed 64-bit
integers, finite numbers and binary strings, including multiple results. There
are at most 64 arguments/results and 1 MiB of result string bytes (owned storage allocated only for returned strings). Invalid types,
outputs and native errors raise Lua errors. A failure does not roll back writes.
Engine bindings require a supported game attachment.

Use `fdk.combat_observation_capabilities()` and `fdk.observe_combat()` to
subscribe to [sampled battle activity and selected-character resources](combat-observations.md)
through one interface. The Nordics builds also expose explicit party member HP
subscriptions. Each subscription uses an owner timer that the mod can cancel.

`fdk.on_combat_resource_change()` separately subscribes to copied Sky
[post-setter observations](combat-observations.md#observe-native-resource-setters-on-sky)
when the capability query lists `resource_changes`. A second argument of
`true` requests the copied target status word when `resource_target_status`
is available. Remove the subscription with `fdk.off`.

`fdk.binding_kind(name)` reads the caller's registration table. It returns
`"string"` for `fdk.call`, `"typed"` for `fdk.invoke` or `nil` for an unavailable
binding. The lookup runs no native callback. It includes the calling mod's own
native plugin bindings. A registered engine binding may still require a current
receiver, the right game state or valid arguments.

`fdk.binding_signature(name)` returns a fresh table for a binding with a
declared fixed signature. Its `parameters` and `returns` lists contain
ordered scalar type names. The lookup returns nil for an undeclared or
unavailable name. For example, NativeClock declares five returns for
`native.clock` and takes zero arguments. An `integer` parameter accepts
a Lua integer and a `number` parameter accepts a finite Lua float.

### Share the latest value with another mod

Use `fdk.publish_mod_snapshot(channel, version, bytes)` to publish a copied
string under your mod's name. Channels accept 1 to 64 ASCII letters, digits,
hyphens or underscores. Each mod can publish up to 16 channels with 64 KiB
per channel. A newer publication replaces that channel's previous value.
The return value is the publication revision. Passing nil for the bytes
withdraws a matching channel and version and returns whether it existed.

`fdk.read_mod_snapshot(provider, channel, version)` returns the latest
bytes, revision and provider instance. It returns nil when the named mod
has no current publication of that version. Versions are integers from
1 through 2147483647. The read runs no provider code.

Compare both instance and revision to detect a new observation. A successful
reload replaces the provider's publications and starts its revision counter
again. Failed reloads preserve the previous publications. Unloading the
provider removes them. A subscriber can retain bytes it has already read.
Keep a separate event log when intermediate observations matter.

`fdk.observe_mod_snapshot(provider, channel, version, seconds, callback)`
checks the latest value on an owner timer. On its first sample it calls the
callback with `current, previous, initial`. A present sample contains
`bytes`, `revision` and `instance`. An absent sample is nil. Subsequent
callbacks report sampled changes in publication, withdrawal or provider
instance. The interval is 0.01 to 60 seconds. Cancel using `fdk.cancel_timer`.
Use ordered mod events if the consumer needs intermediate publications
between samples.

### Send ordered messages between mods

Call `fdk.send_mod_event("party_health", 1, bytes)` from a loaded publisher.
The runtime supplies the publisher name and instance. The return value is a
sequence number shared across that instance's channels. Each message carries
up to 4,096 bytes. If the runtime already has 128 pending messages it returns
`nil, "mod event queue full"`. The publisher can record the loss or retry later.

Subscribe with `fdk.on_mod_event("NordicsParty", "party_health", 1, callback)`.
The callback receives the bytes, sequence and publisher instance. Use `fdk.off`
with the returned token to unsubscribe. At the beginning of each owner tick
the runtime delivers the pending batch in send order to current subscribers.
Messages sent during delivery or update wait for the following tick. Replacing
or unloading a publisher discards its undelivered messages. A replacement
starts its own sequence. Subscribing sees future deliveries only. A snapshot
can supply an initial value and a journal can retain history.

### Choose when your Sky mod supplies assets

An enabled mod can call `fdk.set_assets_enabled(false)` to suspend its own
`Assets/` directory, then call `fdk.set_assets_enabled(true)` to restore it.
The Sky owner applies the selection after the Lua update. Existing open
streams finish with their original selection. On subsequent opens the last
active mod folder in lexical order wins. The game resolves the path normally
when every replacement is suspended. Already loaded resources can stay cached.

The game waits until startup completes to index layers with
[required mods](#require-another-mod). It skips blocked owners before
scanning their files. Requirements leave the file priority order
unchanged. A retained mod still owns its layer on a failed reload.
At startup a bad file path excludes that mod's entire layer, and the log
identifies the first invalid layer among running mods. Other valid layers
can still load. Startup suspensions and exclusions take effect after the
first update. A failed full reindex retains the previous file list.
During a full refresh, Sky withdraws disabled mods' layers and those of
their dependent clients before the first stop callback. New opens during
stop and replacement use the remaining layers with their existing
suspensions and exclusions. Files already open keep their selection.

Use `fdk.set_asset_exclusions({"scene/mp4010_11.json"})` to let a lower layer
supply that file while keeping your other replacements active. Each call replaces
your complete exclusion list. Supply up to 64 relative keys or an empty table
to restore them. Case and slash direction are ignored. Suspending the whole mod
takes precedence and preserves its list for when it resumes.

Use `fdk.asset_provider("scene/mp4010_11.json")` to get the effective mod
folder name or nil. Check `fdk.binding_kind("game.asset_provider") == "typed"`
for availability. A failed script reload preserves the previous selection.
A successful reload or unload clears that instance's suspension. An enabled
folder can supply assets even if it contains no Lua script.
The overlay indexes up to 65,536 files across all participating folders,
including lower-priority replacements for the same key.

### Publish status and settings

Copy `include/fdkss/inspector_panel.lua` into your mod's `Scripts` directory.
Use `require('inspector_panel')` to publish one panel per mod. Open it in the
[Windows inspector](tools.md#inspect-a-mod-panel). The Sky text overlay
continues to use [its own controls](#display-mod-text-in-the-sky-overlay).

```lua
local panel = require('inspector_panel')

local function view(compact)
    return {
        title = 'Clock',
        status = os.date(compact and '%H:%M' or '%H:%M:%S'),
        available = true,
        controls = {{id='compact', label='Hide seconds', value=compact}},
    }
end

local compact = false
local function change(id, desired)
    if id ~= 'compact' then return false end
    compact = desired
    return view(compact)
end
panel.publish(view(compact), change)
```

This example samples the clock at startup and on a change. To update
status later, call `panel.publish(view(compact), change)` when the displayed
data changes. The installed `bin/Mods/SceneDisplay/Scripts/main.lua`
samples a game field and saves a [revisioned setting](#revisioned-mod-settings).

- `panel.publish(spec, change)` copies the display and returns its revision.
  Use plain tables. Supply a title (1–96 bytes), status (1–512 bytes),
  `available` (boolean), and `controls` (a dense list of 1–6 settings).
  Each setting has a unique `id`, a `label` (1–96 bytes) and a boolean `value`.
  Keep each ID bound to the same preference across publications so the
  inspector can read it back after an interrupted request.
  Start IDs with an ASCII letter. Use up to 32 ASCII letters, digits,
  underscores or hyphens. Use single-line UTF-8 without ASCII control
  characters. U+FFFD is reserved for transport decoding errors.
- Set `available=false` and explain a missing context in `status`. The
  inspector shows the last supplied values with disabled controls.
  Recheck any live preconditions in the handler before changing state.
- `change(id, desired)` runs in the owning mod on the console dispatch.
  Return `false` to decline without changing anything. To accept, return
  the full replacement display with the requested value. The helper
  publishes it with the same handler. Avoid publishing, withdrawing or
  yielding inside the handler. An error or invalid result withdraws the
  display. Check for side effects before publishing again.
- `panel.withdraw()` removes the current display. Successful replacement
  and unload discard the old panel and handler. A failed replacement keeps
  the previous instance. Configuration changes made by a handler persist
  independently of panel lifetime.

Reserve version 1 of the `fdkss_inspector` snapshot channel. A second mod can
read it with [the snapshot API](#share-the-latest-value-with-another-mod)
and use `fdk.decode_json` to inspect the copied display. A new publication
invalidates outstanding controls even if its text is unchanged. The helper
keeps at most 16 issued views. Older windows may need a refresh. Publish
on meaningful changes so a user has time to act.

### Display mod text in the Sky overlay

A running Sky mod can select its text panel with `fdk.mod_panel("open")`.
Open it from an update, key handler or console action after startup succeeds.
Use `"selected"` to check whether that mod instance still owns the visible
selection. Use `"close"` to dismiss its own panel. Selecting another panel
or unloading the owner ends that selection. The developer console's named
panel command continues to select a provider by name.

Publish one UTF-8 text block with `fdk.set_overlay_text(text)`, then select
your mod's panel. The text can contain line breaks and tabs and may occupy up
to 4096 bytes. Selection opens the existing D3D11 overlay in read-only mode.

```lua
local revision = fdk.set_overlay_text("Field supplies\nHealing items ready")
fdk.call("game.overlay", "panel " .. fdk.mod_name)
```

Updating the text publishes a new revision. Passing nil withdraws it.
`fdk.call("game.overlay", "panel_status")` returns JSON with the selected
provider and the instance and revision most recently submitted for drawing.
Zero identifies an empty submission or a newly selected panel. Use
`fdk.call("game.overlay", "hide")` to close it. In QuartzNotebook,
`show_quartz_loadout_panel(character, name)` displays a named comparison
including inventory shortfalls and returns its publication revision.

`fdk.bindings()` copies all binding names visible to the calling mod into a
fresh Lua table. Values are `"string"` or `"typed"`. Pass a literal prefix,
such as `fdk.bindings('engine.')`, to limit the result. Editing the returned
table affects only that copy. Enumeration does not execute any binding.

```lua
if fdk.binding_kind('engine.current_scene') == 'typed' then
    local scene = fdk.current_scene_snapshot()
    if scene then print(scene.value) end
end
```

`fdk.call('game.capabilities')` returns JSON describing the adapter's registered
API scope: `update_source`, `engine_properties`, `actor_api` and `vm_api`.
These flags describe support, not current object availability. Sky updates run
after the Application update; original and Proud Nordics core updates run after Framework
frame execution on the verified main thread. `game.update_info` reports the
source, owner thread, callback count and observed delta. A frame tick may occur
while gameplay is paused. Check capabilities before using engine APIs in a mod
that targets several games.

```lua
print(fdk.call('game.name'))
print(fdk.engine.scene.map_id)
```

See [engine APIs](engine-api.md) for object access and hooks. Examples for timers,
keybindings, hooks and native bindings are in [examples/Mods](../../examples/Mods).

## Restricted script execution

`fdk.find_scripts(filter)` and `fdk.script(name)` inspect loaded compiled programs.
Use `fdk.script(name):registrations()` to see every current manager entry with
that exact stored name. Each entry contains its zero-based slot, owner key,
group and engine reference count. Multiple entries can use the same short name.
The snapshot is nil if the manager is absent and contains an empty `entries`
array if the name is missing. A changing registry raises an error.
The slot is local to the observation, and the numeric owner key on its own
does not identify an Actor. Enable the ScriptRegistrations example and run
`return show_registrations('ai_default_p')` in its console to inspect it.

`script:registered_variable(owner, group, variable_name)` copies one declared
variable from the unique current registration matching those keys and the
script's exact name. It returns the registration index, declaration index,
metadata, raw VM word and decoded value. A present variable can hold nil.
A missing registration or declaration returns nil for the entire result.
Ambiguous keys and a change detected during the copy raise an error.

Use `script:registered_variable_at(owner, group, index)` to discover the
declaration name, metadata and current value by zero-based index. A missing
registration or past-end index returns nil. Each call resolves the current
registration again. Several calls form a sequence of observations.

`script:registered_variables(owner, group, offset, limit)` returns up to eight
consecutive declarations and their current decoded values from one checked
registration copy. `total` counts all declared variables. Use `next_index`
to request the next page. A missing registration returns nil. A valid page
at or past the end has an empty `entries` array. A declared VM nil still has a
row with its name, raw metadata and raw word. Each page is an owned,
non-atomic copy. ScriptRegistrations' `show_registered_page(script, owner,
group, first)` displays these rows and returns the continuation index.

`script:observe_registrations(seconds, callback, on_interruption)` reports
changes to the registrations of one script. Each callback receives a copied
table with the script name, total row count and three lists. `added` and
`removed` contain owner/group pairs with all their slot indices and reference
counts. A `changed` entry carries the before and after group, including a
move to another slot. The initial sample lists every current group in `added`.
After a missing manager or an inconsistent read, the next stable sample
starts a new comparison. An empty registry is a valid sample. Changes wholly
between samples can go unobserved. Run `watch_script_owners(script_name)`
in ScriptRegistrations and cancel its timer with `fdk.cancel_timer(token)`.

`script:observe_registered_variable(owner, group, name, seconds, callback, on_interruption)`
resolves the named registration and declaration on each timer sample. The callback
receives owned current and previous rows and an `initial` flag. A missing declaration
or registration delivers a nil row. A declaration holding a VM nil still has a row.
An inconsistent read breaks the comparison interval and calls the optional interruption
callback once. The next stable sample is initial. Changes between ticks, including
replacement by an identical registration, can escape observation. Use
`fdk.cancel_timer(token)` to stop. In the ScriptRegistrations console,
`watch_registered_variable(script_name, owner, group, variable)` logs changes.

When several registrations share a script name, select the owner and group
from `script:registrations()` and call
`script:registered_parameters_at(owner, group, function_index)`. It returns
the function name, required count, parameter words, default words and current
registration index. A missing registration or function yields nil. An ambiguous
owner/group or a change detected during inspection raises an error.
ScriptRegistrations displays the result with
`show_registered_parameters(script_name, owner, group, function_index)`.

Use `script:registered_functions(owner, group, offset, limit)` to browse
declarations on that registration. Offset is zero-based and limit is 1 through
16. The result gives the total, registration slot, and each function's index,
stored name, input count and required argument count. Pass `next_index` to
read another page. An absent registration returns nil. An offset beyond the
final function returns an empty page. Each page resolves the registration anew.
In ScriptRegistrations, `show_registered_functions(script_name, owner, group, 0)`
displays the first eight declarations and returns the next offset.

On either Sky adapter, use `script:parameters_at(index)` to copy the parameter
declaration for a zero-based function index. The result gives the function
name, index, required count and ordered parameters. Each parameter has a
zero-based index, its raw metadata word, the VM's by-reference bit and a
`raw_default` word when the declaration supplies a trailing default.
A missing program or index returns nil. Duplicate program names, a wrong
owner thread or invalid tables raise an error. These words describe the
declared arguments. Callable functions remain subject to VM preflight.

```lua
local script = fdk.script('system2')
local fn = script:function_info('Sora_SetSlotQuartz')
if fn then
    local sig = script:parameters_at(fn.index)
    if sig and sig.name == 'Sora_SetSlotQuartz' then
        print(sig.name, sig.required_count, #sig.parameters)
    end
end
```

To predict a bounded calculation on one of several same-name registrations,
use `script:preview_registered_pure(owner, group, function_name, ...)`.
It reads globals from the selected program and returns a copied scalar. The
owner thread checks the registration and descriptor around evaluation. Missing
or ambiguous selections, reference parameters and unsupported commands raise
errors. This operation uses the toolkit's pure evaluator without starting an
engine VM job. In ScriptRegistrations, call
`preview_registered_minimum(script_name, owner, group, left, right)` on
a program that declares the supported `math_min` function.

Use `script:call_registered_pure_async(owner, group, function_name, quantum, ...)`
for a function within the private job subset. FDKss borrows the loaded program
while copying its bytecode and globals, rechecks the registration, then runs
the job from owned storage. The job ID belongs to the calling mod. Its normal
completion event, cancellation, result inspection and discard methods apply.
The job uses its own registers and stack. Gameplay commands and by-reference
parameters remain outside this execution path.

Selected constant/pure calls and owned pure asynchronous jobs are implemented:

```lua
local id = fdk.script('common'):call_pure_async('Abs', 8, -7)
fdk.on_script_job_complete(id, 0.05, function(job)
    if job and job.status == 'complete' then print(job.result, job.slices) end
end)
```

`fdk.script_job_result(id)` returns a copied table with `id`, `status`,
`result`, `slices` and `failure`. Status is `queued`, `running`, `complete`,
`cancelled` or `failed`. A complete job can return a nil value. An unavailable
job returns nil for the whole table, including expired and foreign IDs.

`fdk.on_script_job_finished(callback)` subscribes to terminal results for
the calling mod. The callback receives `id`, `status`, `result`, `slices`
and `failure`. Remove the subscription with `fdk.off(token)`.
Native plugins can subscribe to `script.job.finished` with the same five
ordered arguments. Completion, cancellation and failure are delivered on
the owner thread. A cancelled job discarded before the next service has no
pending notification. Result eviction and mod unload also end delivery.
Results copied for one service pass survive a subscriber discarding them.

The installed CompiledMath example submits a sum, logs its result on the
completion event and releases the retained job. Builds with Python compile
the included assembly source into the example's `math.scp`.

Use `fdk.compiled_functions(bytes, offset, limit)` to browse declarations
from owned compiled script bytes on any FDKss host. A page contains
up to 16 functions with their zero-based indices, names, input counts
and required counts. Use `next_index` to continue.
`fdk.compiled_parameters_at(bytes, index)` copies the parameter and
default words for one function and returns nil for a missing index.
These calls copy declarations from an authored `#scp` program of up to 1 MiB
and 256 functions with no shared variables. The parser works inside the game
and in the standalone host. It leaves engine script registrations untouched.
The Sky job preview and submission check the selected function, arguments and
reachable instructions separately.

The typed `script.compiled_declarations` binding also exposes these copies.
Pass bytes, offset and limit for a page. It returns the total followed by
name, input count and default count for each row. Pass bytes and a function
index for its name and little-endian parameter and default words.

In the CompiledMath console, `return compiled_math_functions(0)` lists
the available functions. In the standalone host, place the example's
`math.scp` in its `Data` directory. On Sky, `return compiled_math_run(2, 7)`
selects the zero-based Sum declaration and submits it as a private job.

`fdk.script_job_ids()` copies the calling mod's active and retained job IDs
in submission order. It returns an empty array when there are no owned jobs.
Pass an ID to `fdk.script_job_result(id)` to read its current state. A result
can expire between calls. Reloaded mods get their own queue identity.

`fdk.on_script_job_complete(id, seconds, callback)` polls on the mod's owner
updates, with an interval of 0.01 to 60 seconds. It delivers one terminal copy
or nil for an unavailable job. `fdk.cancel_timer(token)` stops the callback.
`fdk.cancel_script_job(id)` requests cancellation of an owned queued or
running job and reports whether it took effect.

`fdk.discard_script_job_result(id)` releases a retained terminal result
owned by the calling mod. It returns true once for that result. Active,
foreign, expired and already discarded IDs return false. Previously copied
values remain available to the mod. Later result lookups return nil and the
ID disappears from `fdk.script_job_ids()`.

Availability depends on the loaded program and verified instruction subset.
Jobs copy private execution state and belong to the submitting mod. Cancellation,
reload/unload and detach cleanup apply. `fdk.script_wait(seconds, quantum)` runs
an isolated private-timer wait with duration 0..30 seconds; it does not perform
Actor-bound gameplay. Arbitrary script invocation, real Actor-context action/wait
jobs and the original source-language compiler are not implemented.


Pinned original Nordics additionally provides [copied scene-load completions](scene-loads.md).

Both Nordics builds, Kyoto, Horizon and Daybreak I/II expose `fdk.current_scene_snapshot()` and
`fdk.observe_current_scene(seconds, callback, on_interruption)` for separately verified
[stored scene identifiers](current-scene.md). Pass the optional third function to
[resume after a refused read](current-scene.md#resume-after-a-refused-read)
and start a fresh comparison after an observed load. With two arguments,
a read error cancels the timer. The owned path/name tables include
`atomic=false` and establish no load-success or retained-object guarantee.
These owned path/result observations retain no Scene/Actor reference and do not
approve arbitrary native loading or generic gameplay readiness.

Both pinned Nordics builds expose `fdk.application_timing_snapshot()` through the
`application_timing` capability. The owned counter/step/reported-FPS tuple has
strict arity/types and no native handle. Read [timing semantics](application-timing.md)
for counter wrap, historical FPS and non-atomic sampling limits.

Both pinned Nordics builds additionally expose `fdk.scene_inventory_snapshot()`
under `scene_inventory`. Its owned class/count table describes stored references,
including pools. It exposes no Actor handle or liveness/readiness predicate;
read [Scene class inventory](scene-inventory.md) for bounds and copy semantics.

Pinned Daybreak I/II, Horizon and Kyoto expose `fdk.framework_timing_snapshot()` under the separate
`framework_timing` capability. It returns owned finite float32 step/scale values
and bounded history words, with `atomic=false`. The ring wraps/saturates and is
not a counter or FPS. Read [Framework timing](framework-timing.md) for source
semantics, bit-preserving conversion and independent comparisons.

## Move the current Sky player conditionally

`fdk.set_player_position_if_current(expected, replacement)` takes two XYZ
arrays. The operation resolves the current player on the verified update thread,
checks the complete placement routine, reads the upright pose, and compares all
three coordinates numerically. A mismatch returns `submitted=false` and the
three observed coordinates. A match submits one placement with the existing
yaw and returns `submitted=true`. Coordinates must be finite and within
±1,000,000. The two vectors contain three numbers each.

Submission reports that the original game routine was called. A later update
can change the position. Use fresh player and Scene checks around a saved
selection and read the pose again when the resulting location matters.

The PlayerNudge example moves the current player a small distance in the
horizontal plane. From its console, run `return nudge_player(0.01, -0.01)`.
Then run `return undo_nudge()`. Undo requires the same observed Scene, map,
current player and submitted horizontal coordinates. It preserves the current
height. `forget_nudge()` discards the mod's undo record.
