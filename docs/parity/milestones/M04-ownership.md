# M04 Native lifetime and general-object prerequisites

## Guarded Sky 1 reference reads

Two fresh protected runs from the published RC5 package exercised the
selected Sky 1 Actor. The current reference stayed valid while at least
20 owner updates advanced in each generation. Independent reads
matched the stored class, name `chara`, entity ID `0`, XYZ, and the
direct Scene slot. The installed ObjectProbe reopened the same slot
and agreed with the held reference copy. A fresh Lua generation
reacquired the reference after reload.

A control changed only the Scene epoch in the reference. The status
reported `expired` and the property read refused. Each game exited
normally and restored the original saves and settings. Natural Actor
removal, same-address reuse, and general retained ownership remain open.
[Actor reference interface](../../reference/engine-api.md)

## Sky 1 destructor evidence

The 28 opt-in discovery and caller tests passed with the pinned local evidence.
A fresh scan of the pinned Sky 1 executable identified 28 complete static
cleanup caller walks and one incomplete walk. The selected character's
deleting-destructor body decoded completely. The direct-call scan found no
direct caller for that entry and leaves indirect dispatch unresolved.

Verify Sky 1 Actor destruction and address reuse against the pinned destructor callers before widening retained ownership.
Use an ordinary transition on the protected desktop and compare the held
reference, destruction event, independent Scene membership and subsequent
observations at the same address. Record a Scene epoch change separately from
a destructor event.

## Copied Sky inventory

The published RC6 InventoryExport example copied sparse stock and
selected acquisition marks before and after reload. Sky 1 matched 202 held
entries in `mp0000` and Sky 2 matched 906 in `mp2000`. Each run compared
all 5,000 candidate IDs across ordinary and wide storage and 15 selected
records. The original manager and getter bodies matched their pins.

Both trials refused duplicate or out-of-range requests, preserved an existing
filename, and verified the prior JSON bytes across reload. Each game
closed normally and restored its original saves and settings. The runtime
regression covers an empty export and the maximum 5,000-row export.
[Export copied inventory](../../reference/engine-api.md#export-copied-inventory)

## Sky 1 title controller

The pinned field-manager publisher allocates the controller and fills its
callback slots. The original TopMenu creation callback stores the constructed
menu in that controller. Later indirect dispatch remains unresolved.

Two ordinary launches on separate desktops each observed the TopMenu class
and active record index zero in three consecutive samples. The two copied-save
resumes observed an empty controller slot after manager creation. All four
sessions closed normally and restored their original saves and settings.

The installed diagnostic checked the original publisher and dispatcher bodies,
matched the active record and TopMenu against independent process reads, and
reported an empty controller slot on copied-save resume. The maintained
protected title route recorded three advancing samples and replayed both the
foreground and save-restoration checks. The original title cleanup disposes
the controller before clearing the manager slot, so the operation publishes
only copied values. [Sky 1 title diagnostic](../../reference/title-phase.md#sky-1-title-diagnostic)

The RC7 archive repeated the maintained title route and both independent diagnostic comparisons. A separate protected observation matched five menu records with stored command IDs 0 through 4. The original constructor associates command zero with Continue. The settled title sampled that selection in state 5 without input.

## Protected Sky 1 Continue

Two fresh runs used the published RC7 runtime with a staged test helper.
An ordinary launch reached the settled TopMenu with Continue selected.
The first Enter press opened the original Continue confirmation. Its default
choice was index zero in three stable samples. The second Enter press took
that choice through the original load states.

In both runs, three stable independent reads matched the copied `save000`
contract in `mp0000`, including the player's position and an empty battle
roster. The title controller was absent in those reads. Both releases were
verified on the owned window thread. The original input handler was restored
after detach, and each game closed normally with its original saves and
settings restored. The desktop remained separate from the active input
desktop throughout the runs.

The next lifetime test must hold an Actor reference before the field unloads
and compare its status with the destructor event and independent Scene
membership. Address reuse requires its own observation.
