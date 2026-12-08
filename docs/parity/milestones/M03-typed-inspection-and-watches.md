# M03 Typed inspection and watches

Establish public schema discovery, independently checked typed values,
natural observation changes, unavailable and recovery states, and reload
cancellation for declared player and Scene read packs. Keep each game’s
actual fields and numeric types. [Charter](../GOAL.md#m03--establish-typed-reads-schema-driven-inspection-and-watches)

## Kyoto HP and Scene watches

The published RC3 runtime matched the independent selected-HP reader and
stored Scene through the protected Continue route. The title reported HP
unavailable. Scene `scene/d0052.json` returned 530/530 before and after
reload. The test checked all 12 pinned original health bodies in the owned
process. RC3's PlayerResourceJournal and CurrentSceneObserver report skipped
the HP-only binding.

The updated examples display and record the HP pair. Both protected repeats
verified the title-to-field transition, cancellation while the Framework
continued updating, and a fresh baseline after reload. The new journal
begins logging with its first sample. Its previous generation can close
before the new header. Both generations sealed, replayed and produced
HP-only summaries through the installed tools. The runner verified normal
game exit and original profile restoration. Integer HP changes during
combat remain open. [Installed watch and journal](../../reference/combat-observations.md#sample-the-selected-players-resources)

## Daybreak selected resource watches

Two fresh installed trials per build used the protected `c0000` copied
saves. Independent reads matched the selected controller, its Scene slot,
and the build-specific savedata row before and after runtime reload.
Daybreak I reported 756/756 HP, 210/210 EP and 200/200 CP. Daybreak II
reported 1,797/1,797 HP, 320/320 EP and 200/200 CP.

The startup repeats observed unavailable resources while the selected
Actor was absent, then delivered the present baseline. The guarded slot
declared six read-only integers on the selected Actor. A same-name
nonselected Actor withheld those properties, and a wrong stored name
returned a missing slot. Both journal generations sealed and replayed.
Explicit cancellation held while Framework updates advanced. Every owned
process exited normally and restored its original profile and preferences.
Field resource changes during combat remain open.
[Resource watch interface](../../reference/combat-observations.md#sample-the-selected-players-resources)

The Kyoto and Daybreak read/watch slice shipped in [v0.8.0-rc.4](../RELEASES.md#published-v080-rc4).

Verify the installed Sky 1 selected HP, EP and CP watch against independent protected field reads before and after reload.
