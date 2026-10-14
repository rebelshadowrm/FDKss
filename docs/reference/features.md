# Feature support and limitations

The comparison follows the workflow categories in the official
[UE4SS feature list](https://github.com/UE4SS-RE/RE-UE4SS). It describes FDKss
implementation boundaries, not an upstream compatibility claim. Full parity is
not yet implemented. Shared engine discovery/adaptation is a core requirement;
all eight pinned games now demonstrate the shared core lifecycle platform.
Richer engine capabilities remain bounded to their accepted per-game packs.

| Workflow | Implemented FDKss capability | Remaining limitation |
| --- | --- | --- |
| Lua scripting | Lua 5.4, isolated mod states, lifecycle, explicit reload, timers and keybindings | General gameplay script execution and unrestricted native calls are not implemented |
| C++ mods | Versioned C ABI, native/hybrid mods and shadow-copy reload | Engine calls remain limited to registered, verified operations |
| Object search | Scene Actor enumeration, class/name filters, RTTI inheritance and current roots | All-engine object discovery and full lifetime/reuse coverage are not implemented |
| Property inspection/editing | 52 schema entries per pinned build; selected coordinates, resources and state edits; inspector and watches | Arbitrary reflected fields and all-object editing are not implemented |
| Native hooks/calls | Application/VM hooks, selected getters/placement/scalars and HP/EP/CP pre/post observation | General gameplay/animation call and observer coverage is not implemented |
| Battle data | Bounded copied roster, level and HP/EP/CP with maxima in both Sky builds | Names, teams, persistent combatant identity, action attribution and outcomes are not provided by this API |
| Application state | Six non-Sky builds copy separately verified native state IDs; cancellable Lua sampled observers; original Nordics also has independent save-load/main-menu observations | IDs are game-specific; other non-Sky gameplay labels, gameplay-ready/save-load predicates and Actor lifetime remain unverified |
| Presentation dimensions | Kyoto copies its [application presentation rectangle](application-viewport.md), with independent startup/reload comparisons | Before renderer scaling; dynamic resize/device-loss and other game adapters remain unverified; no drawing API |
| SDK generation | Verified Sky layout prefixes/annotations/signatures; pinned eight-game metadata-only RTTI/vtable exports | Unknown signatures stay candidates; non-Sky native declarations remain empty; RTTI does not recover arbitrary field reflection |
| Content/script authoring | File overlays, FPAC extraction, JSON bytecode assembly and restricted loaded-function calls | Engine-owned object creation, general Actor-context action/wait jobs and the original source-language compiler are not implemented |
| Scene/model export | Scene transforms, MDL v4 geometry, supported skinning/isolated clips and packed colors | Complete scene reconstruction, native playback/blending, GPU deformation and shader/material fidelity remain incomplete |
| Offline peer assets | Verified copied P3A/FPAC packages, seven table profiles/editing and external v1/v2/v4 model/motion/material workflows | Native loading/rendering/collision and unknown table semantics remain unverified; explicit raw coverage retained |
| Game adaptation | Two independently pinned Sky engine adapters; six other games have independently accepted Framework core and copied-state adapters; eight autonomous lifecycle profiles | Actor/property/VM/content/render packs remain unavailable outside Sky; loaded-gameplay and lifetime-stress acceptance are separate |
| Core diagnostics | RuntimeDiagnostics mod and copied runtime-status CLI across eight games, plus standalone host fallback | Engine delta is not wall-clock FPS; core readiness is not save-menu/gameplay readiness |
| Compatibility | Selected gameplay, transition, reload and cleanup checks | Complete controller/IME/device-loss and all-required-state acceptance remains incomplete |

Pure asynchronous calls and private timer waits exist. They do not supply a
verified Actor-bound gameplay job. Constructor notifications do not create an
engine-owned object. Diagnostic addresses and catalog signatures do not approve
invocation. Non-atomic copied data does not establish persistent object identity.


Pinned original Nordics additionally provides [copied scene-load completions](scene-loads.md).
These owned path/result observations retain no Scene/Actor reference and do not
approve arbitrary native loading or generic gameplay readiness.
