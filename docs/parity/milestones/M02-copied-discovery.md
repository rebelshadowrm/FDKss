# M02 Portable copied Scene and Actor discovery

Reuse the current Scene-path and Actor copy APIs, schema declarations,
[live query projections](../../reference/live-actor-query.md), and
[exact-slot browsing](../../reference/scene-actor-spatial.md#inspect-an-actor-by-its-direct-scene-slot).
Start with the [per-build support matrix](../../reference/supports.md) and
preserve existing profile and operation boundaries.

Compare the installed query's copied results with independent observations.
Use the established discovery surfaces to close per-build gaps in filtering,
duplicate disambiguation, pagination, selection, inspection and export. Repeat
across a relevant transition or reload on each promoted build. Record
unsupported operations explicitly in the capability ledger.

## Protected field evidence

Horizon passed the installed [spatial projection](../../reference/live-actor-query.md)
twice from fresh private-desktop processes with `v0.8.0-rc.1`. Both runs matched
3,721 stored references and selected two copy-local rows before and after
reload. They verified query-to-process linkage, hook restoration, and original
profile and preference data. Reuse this runner and query pairing for the
remaining supported fields.

The maintained [protected Actor query option](../../reference/isolated-game-tests.md#verify-nativeclock-in-a-protected-field)
verified records on both Nordics builds, metadata on Daybreak II, and spatial
and metadata rows on Horizon. Daybreak I spatial passed an installed trial
and refused on a fresh repeat using the same fixture.
The Daybreak II metadata reference count changed between the two lifecycle
phases. Each phase verified its own two advancing samples. Daybreak I metadata
refused in the protected field. Daybreak II spatial made one positive comparison
before transitions and a native refusal. All three refused trials verified cleanup.
A Daybreak I follow-up observed the scene inventory changing during complete
independent metadata and spatial copies. The native metadata reader later
returned 1,970 references after reload.

The optional inventory readiness count verified Daybreak I metadata and
spatial and Daybreak II spatial in multiple fresh private-desktop processes
using a local install. Both phases matched the known complete inventory, at
1,970 references for Daybreak I and 2,730 for Daybreak II. A wrong-count
control reached the readiness deadline without running the query and verified
owned exit and data restoration.

Kyoto's pinned copied-save fixture reached an advancing enabled Continue
command on the private desktop. Its window and Framework owner shared one
thread. A private probe verified raw and processed Enter press and release,
and the physical query returned corresponding press and release bits. A
read-only follow-up confirmed that the logical Accept action includes Enter
in this fixture. The confirmation dialog remained unopened with the physical
input alone. The sampled menu receiver had no optional input precheck.

A private diagnostic passed the exact title Continue and confirmation
selections through the pinned menu methods on the Framework owner thread.
It checked the enabled selection before each input and verified key release.
Two fresh processes reached `scene/d0052.json`. The stored scene and application
state were observed independently, and the native scene-load receipt matched
the Lua journal. The installed metadata and spatial queries each verified 404
references and two selected rows before and after runtime reload. Both trials
verified Framework and scene-loader restoration, normal process exit, and the
original profile.

The [installed Kyoto copied-save route](../../reference/isolated-game-tests.md#verify-kyoto-in-the-copied-save-field)
verified the same three actions through the existing title gates. A fresh
spatial run and a fresh metadata run each matched 404 references and two
rows in both runtime generations. The core report binds the staged driver
and copied route to the independently verified field and clean game exit.

## Paginated browsing in the RC2 install

The exact Windows package passed two advancing samples before reload and two
after reload on all eight pinned builds. Each matched an independent Scene
hierarchy and two consecutive eight-slot pages, checked the terminal cursor,
and matched guarded class and position reads. Wrong class and name returned
missing. A valid absent path returned no page and a malformed path refused.

Exact locators distinguished equal-name slots on all eight builds. The six
copied Scene adapters also returned all matching locators for a sampled
ambiguous name. The trials checked one Scene's pages per field.
[Verified RC2 package](../RELEASES.md#published-v080-rc2)

## Installed direct-slot export

The [direct-slot export and saved query](../../reference/actor-export-query.md#export-and-filter-direct-actor-slots)
passed before and after runtime reload in eight protected copied-save fields.
Independent field reads matched the full exported hierarchy, each copied
locator, and physical and skipped slot counts in each phase. The saved query
verified complete class matches and combined Scene-path and stored-name byte
matches, preserving ordering and duplicate names. Ordinary game exit and the
original profile and preference data were verified for all eight trials.

| Profile | Locators in each phase |
| --- | ---: |
| `sky1` | 109 |
| `sky2` | 4,133 |
| `ysx` | 49 |
| `ysxpn` | 50 |
| `daybreak1` | 1,970 |
| `daybreak2` | 2,730 |
| `kyoto` | 404 |
| `horizon` | 3,721 |

Sky2's saved class query retained all 2,711 matches. Synthetic coverage also
verified continuation through an empty page, the physical-slot cap, copied
name bytes, and refusal when a traversal changes. This capability awaits
packaging in an exact-commit release.

Verify guarded Actor locator inspection across a natural Scene change, including stale Scene paths.
