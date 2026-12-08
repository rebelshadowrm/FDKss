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
