# Supports

Documented October 12, 2026. Support is per capability and exact build. This list
summarizes existing acceptance, not a new live test. Build hashes are recorded in
[installation](installation.md).

The shared [game-test orchestrator](game-tests.md) has fresh-process acceptance
for Sky2's known-save field scenario and core lifecycle scenarios on Sky1, both
Ys X builds and Daybreak I/II. Daybreak now has independently pinned/live-accepted
core adapters; their broader engine APIs remain unavailable. Kyoto and Horizon
now also have independently accepted core adapters and lifecycle scenarios. All
eight have core automation; this is not all-game Actor/property/VM support.
Combat logging below is a future application, not the toolkit's primary priority.

| Game | FDKss runtime | Offline asset tooling | Advanced combat logging |
| --- | --- | --- | --- |
| Trails in the Sky 1st Chapter | Pinned core runtime and bounded object/resource APIs | Explicit tables, FPAC and selected model workflows | Shared bridge planned; selected resource observers exist, full action logging unverified |
| Trails in the Sky 2nd Chapter | Pinned core runtime and bounded object/resource APIs | Explicit tables, FPAC and selected model workflows | Partial capture/replay in Details; shared service and complete coverage unverified |
| Ys X: Nordics | Pinned core Framework runtime and [copied application state](application-state.md) | Explicit tables, P3A and selected model workflows | Planned; Actor/VM/combat adapter unavailable |
| Ys X: Proud Nordics | Pinned core Framework runtime and copied application-state ID; startup/reload scope | Explicit tables, P3A and selected model workflows | Planned; worker/receiver lifetime and combat adapter unresolved |
| Trails through Daybreak | Pinned core Framework runtime and copied tracked state ID; startup/reload scope | Explicit tables, P3A and selected model workflows | Planned; Actor/VM/combat adapter unavailable |
| Trails through Daybreak II | Pinned core Framework runtime and copied tracked state ID; startup/reload scope | Explicit tables, P3A and selected model workflows | Planned; Actor/VM/combat adapter unavailable |
| Kyoto Xanadu | Pinned core Framework runtime, copied tracked state ID and presentation rectangle; startup/reload scope | Explicit tables, FPAC and selected model workflows | Planned; Actor/VM/combat adapter unavailable |
| Trails beyond the Horizon | Pinned core Framework runtime and copied tracked state ID; startup/reload scope | No FDKss table profile or asset workflow accepted in this list | Planned; Actor/VM/combat adapter unavailable |

Offline support means the bounded copied workflows in [offline assets](offline-assets.md).
Unknown formats/sections retain raw data or are refused. It does not establish
native loading, every asset or runtime capture. Upstream Ingert compatibility
does not promote the FDKss Horizon row.

Promote logging support only with verified event meaning, identity or declared
absence, ordering, measured loss, replay checks and transition/cleanup acceptance.
List damage, healing, resources, actions, status and encounter boundaries
separately as each becomes accepted. Resource changes alone do not identify an
attacker. Action games may need boundaries different from command battles.

See [direction](direction.md) for staged delivery and [features](features.md) for
broader modding limitations. Complete shared-service combat logging has not been
accepted for any game yet.


Pinned original Nordics additionally provides [copied scene-load completions](scene-loads.md).
These owned path/result observations retain no Scene/Actor reference and do not
approve arbitrary native loading or generic gameplay readiness.
