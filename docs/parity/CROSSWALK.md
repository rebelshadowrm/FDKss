# UE4SS 4.0 functional crosswalk

Comparator [v4.0.0 release][upstream] at
[`30afe5fff94a94c2313e220b2002059a080da9a0`][tree]. This is the initial
pillar inventory. The [operation ledger](CAPABILITIES.json) carries specific
game/build claims. All eight profiles remain in scope for each applicable
mod-authoring workflow.

| Pillar | Comparator and modder workflow | FDKss equivalent and acceptance still needed |
| --- | --- | --- |
| P01 Mod platform | [Lua lifecycle][lua], [native lifecycle][native] | RuntimeDiagnostics and NativeClock. Prove installed authoring, failure recovery and coexistence. |
| P02 Discovery | [Live View][live], [UObject API][object] | Copied Scene and Actor queries. Prove practical discovery, disambiguation, pagination and transition across builds. |
| P03 Ownership | [UObject API][object] validity and lifetime | Scoped Sky references and operation-local copies. Prove invalidation, reuse and ownership across relevant roles and transitions. |
| P04 Inspection and edits | [Live View][live] watches and property editing | Declared properties, snapshots and selected setters. The [stored Scene watch](milestones/M03-typed-inspection-and-watches.md#stored-scene-recovery) can restart after a gap or observed load. Prove typed round trips, supported collections and independently checked effects. |
| P05 Invocation | [UObject API][object] calls and arguments | Scoped native bindings and script dispatch. Prove typed calls with error, lifetime and argument handling. |
| P06 Hooks and events | [RegisterHook][hook], [object notifications][objects] | Frame, VM and selected engine observations. Prove positive natural delivery, ordering, supported interception and cleanup. |
| P07 Scheduling | [Lua mod callback implementation][lua] | Owner-thread callbacks, timers and jobs. Prove completion, refusal and cancellation, including reload and transition. |
| P08 Debugger | [Lua debugger][debugger] | FDKss has logs and evaluation. Add and exercise breakpoint, step, inspection and resume workflows across reloads. |
| P09 Inspector and UI | [Live View][live], [Console mods][assets] | Inspector, [console transfer diagnostics](../reference/tools.md#console-transfer-timeouts) and keybindings. Verify installed interaction, keyboard/controller handling and supported editing controls. |
| P10 Metadata and SDK | [SDK generator][sdk], [v4 release][upstream] | Copied declarations, metadata and verified Sky prefixes. Prove accurate known layouts and opaque regions via independent consumers. |
| P11 Logic and content | [Packaged logic mods][assets], [asset loading][load], [object construction][construct] | Bytecode authoring, overlays and bounded VM work. Prove engine-owned creation, loaded use, failure and release. |
| P12 Assets and scenes | [Dumpers][dumpers], [Actor dumper][assets] | Archive, table, model and scene tooling. The [event index](milestones/M12-offline-assets.md#event-index) joins copied declarations across eight games. The [local call search](milestones/M12-offline-assets.md#local-call-candidates) locates immediate arguments. The [event call search](milestones/M12-offline-assets.md#event-call-search) links exact callers to rows. Both searches [distinguish argument types](milestones/M12-offline-assets.md#typed-call-arguments) and filter stored floats. Prove remaining round trips and scene consumer usage. |
| P13 Mod authoring | [Packaged examples][assets] | Independent bridge, observations, edits and logic/content from the public surface. Verify the charter's practical demonstrations. |
| P14 Compatibility and release | [4.0 installation and support][upstream] | Exact build refusal, game matrices and packaging. Verify usable redistributables, upgrade/recovery and documented compatibility. |

[upstream]: https://github.com/UE4SS-RE/RE-UE4SS/releases/tag/v4.0.0
[tree]: https://github.com/UE4SS-RE/RE-UE4SS/tree/30afe5fff94a94c2313e220b2002059a080da9a0
[lua]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/Mod/LuaMod.cpp
[native]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/Mod/CppMod.cpp
[live]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/GUI/LiveView.cpp
[debugger]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/GUI/LuaDebugger.cpp
[sdk]: https://github.com/UE4SS-RE/RE-UE4SS/tree/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/SDKGenerator
[dumpers]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/GUI/Dumpers.cpp
[assets]: https://github.com/UE4SS-RE/RE-UE4SS/tree/30afe5fff94a94c2313e220b2002059a080da9a0/assets/Mods
[object]: https://docs.ue4ss.com/lua-api/classes/uobject.html
[hook]: https://docs.ue4ss.com/lua-api/global-functions/registerhook.html
[objects]: https://docs.ue4ss.com/lua-api/global-functions/notifyonnewobject.html
[construct]: https://docs.ue4ss.com/lua-api/global-functions/staticconstructobject.html
[load]: https://docs.ue4ss.com/lua-api/global-functions/loadasset.html
