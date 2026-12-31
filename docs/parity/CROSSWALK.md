# UE4SS 4.0 functional crosswalk

Comparator [v4.0.0 release][upstream] at
[`30afe5fff94a94c2313e220b2002059a080da9a0`][tree]. This is the initial
pillar inventory. The [operation ledger](CAPABILITIES.json) carries specific
game/build claims. All eight profiles remain in scope for each applicable
mod-authoring workflow.

| Pillar | Comparator and modder workflow | FDKss equivalent and acceptance still needed |
| --- | --- | --- |
| P01 Mod platform | [Lua lifecycle][lua], [native lifecycle][native] | [Installed Lua and hybrid authoring](milestones/M01-installed-author-platform.md#rc32-package-checks) passed across eight builds, including failure recovery and peer continuity. Verify new lifecycle resources as operations expand. |
| P02 Discovery | [Live View][live], [UObject API][object] | Copied Scene and Actor queries. Prove practical discovery, disambiguation, pagination and transition across builds. |
| P03 Ownership | [UObject API][object] validity and lifetime | Scoped Sky references and operation-local copies. Prove invalidation, reuse and ownership across relevant roles and transitions. |
| P04 Inspection and edits | [Live View][live] watches and property editing | Declared properties, snapshots and selected setters. The [stored Scene watch](milestones/M03-typed-inspection-and-watches.md#stored-scene-recovery) can restart after a gap or observed load. Prove typed round trips, supported collections and independently checked effects. |
| P05 Invocation | [UObject API][object] calls and arguments | Scoped native bindings and script dispatch. Prove typed calls with error, lifetime and argument handling. |
| P06 Hooks and events | [RegisterHook][hook], [object notifications][objects] | Frame, VM and selected engine observations. Prove positive natural delivery, ordering, supported interception and cleanup. |
| P07 Scheduling | [Lua mod callback implementation][lua] | Owner-thread callbacks, timers and jobs. Prove completion, refusal and cancellation, including reload and transition. |
| P08 Debugger | [Lua debugger][debugger] | FDKss has logs and evaluation. Add and exercise breakpoint, step, inspection and resume workflows across reloads. |
| P09 Inspector and UI | [Live View][live], [Console mods][assets] | Inspector, [console transfer diagnostics](../reference/tools.md#console-transfer-timeouts) and keybindings. [Interactive mod panels](#inspector-mod-panels) passed on all eight builds. [Saved Actor selection](#saved-actor-selection) passed on the same builds. Verify relationship navigation, controller handling and supported edits. |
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

## Installed mod lifecycle

The [eight public build profiles](../reference/installation.md#pinned-game-builds)
share the authoring surface. Host checks cover the offline tools.
The game results below come from the corresponding protected runs.

| Modder workflow in UE4SS 4.0 | FDKss equivalent and evidence | Boundary and follow-up |
| --- | --- | --- |
| [Select mods and control load order][startup-order] | `P01.mod-order.requirements` uses enabled markers and declared providers. [RC30](milestones/M01-installed-author-platform.md#rc30-package-checks) tested startup, replacement, missing requirements and shutdown across eight builds. | Check new resources in dependency order and verify client teardown before provider stop. |
| Start and stop [Lua mods][lua-lifecycle] and [native plugins][native-lifecycle] | `P01.installed-author-workflow` and `P01.native-clock-lifecycle` cover [the Lua client and hybrid service](milestones/M01-installed-author-platform.md#rc32-package-checks) and [the native example](../reference/native-mods.md). | Require the SDK consumer to rebuild, run, fail a replacement and release resources while another mod continues. A passing core lifecycle gives no evidence for new game callbacks. |
| [Restart or remove one mod][single-mod] | `P01.mod-identity.case-alias` covers [replacement by exact name](milestones/M01-installed-author-platform.md#rc29-package-checks). `P01.installed-author-workflow.host-unload` covers the [standalone command](../reference/installation.md#run-the-standalone-host). | In game, [self-reload](../reference/lua-api.md#reload-one-running-mod) and full refresh have different effects. Verify targeted live removal without restarting unrelated mods separately. |
| [Exchange values between mods][shared-values] | `P01.installed-author-workflow` uses [copied snapshots and events](../reference/lua-api.md#share-the-latest-value-with-another-mod). [RC32](milestones/M01-installed-author-platform.md#rc32-package-checks) checked replays, refusals and peer continuity. | Recheck provider identity and revision when the owner changes. A saved receipt does not prove gameplay delivery. |

[startup-order]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/UE4SSProgram.cpp#L1538-L1709
[lua-lifecycle]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/Mod/LuaMod.cpp#L6041-L6174
[native-lifecycle]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/Mod/CppMod.cpp#L52-L97
[single-mod]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/Mod/LuaMod.cpp#L5570-L5635
[shared-values]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/LuaType/LuaModRef.cpp#L61-L235

## Inspector, console and input coverage

Each row applies to the [eight pinned Windows builds](../reference/installation.md#pinned-game-builds).
The checks describe the remaining work. The linked operations retain
their narrower evidence. No profile is exempt.

| Modder workflow in UE4SS 4.0 | FDKss coverage at RC34 | Check on each build |
| --- | --- | --- |
| [Search and navigate][view-search] an object hierarchy | `P02.scene-scoped-slot-inspection` can [reopen a locator](milestones/M02-copied-discovery.md#inspect-an-exported-locator-in-its-scene). The [inspector](#saved-actor-selection) selects one saved record. | Find a type by name, disambiguate two objects, follow a relationship and reacquire after a Scene change. Refuse the old selection. |
| [Watch values and calls][view-watch] and [restore watches][view-restore] | `P04.stored-scene-recovery` covers [selected Scene observers](milestones/M03-typed-inspection-and-watches.md#stored-scene-recovery). The [hook catalog](../reference/engine-api.md#discover-and-observe-native-hooks) is a separate API. | Show a real change and a real call with independently checked arguments. Restore a watch by reacquiring its target. Stop delivery on removal. |
| [Copy, edit and navigate a property][view-edit] | P04 includes a [conditional Sky scale edit](../reference/engine-api.md#conditional-sky-time-scale-edit). Readable state alone gives no write permission. | Display the declared type and access, apply one permitted edit, verify its effect independently, reject stale input and verify restoration. |
| Discover and call a method via the [object API][object] and [Lua call path][object-call] | P05 has [Sky Actor method declarations](../reference/engine-api.md#actor-method-declarations). `P12.typed-call-arguments` describes stored script calls. | Expose a supported signature in the inspector. Verify a live call and result, then reject wrong arguments and a stale receiver. |
| [Export a selected object][view-export] | `P02.protected-direct-slot-export` passed the [installed export](milestones/M02-copied-discovery.md#installed-direct-slot-export) on all eight. | Export from the inspector, match the visible selection and its build and Scene identity, and refuse an expired selection. |
| Dispatch [local][console-local] and [global commands][console-global] with [pre][console-pre] and [post][console-post] handling | The [4.0 handlers][console-code] route named commands. FDKss offers Lua evaluation and `P09.console-wait-diagnostics` [transfer evidence](../reference/tools.md#console-transfer-timeouts). | Route quoted arguments to the intended mod, check output and handler order, resolve a name conflict, test rejection, and remove handlers on unload. |
| [Bind a key][key-api], [check a conflict][key-check] and [unregister on reload][key-cleanup] | FDKss has [modifier-aware subscriptions][fdk-keys] and [focus checks][fdk-focus]. The [4.0 input API][key-code] also registers asynchronous callbacks. | Test a chord, held keys, focus loss, conflicts, reserved keys and cancellation during reload. Verify dispatch timing and no duplicate callbacks. Test controller input separately. |
| Provide a [mod-owned tab][owned-tab] and remove it with the mod | `P09.inspector.mod-panel` passed the [external panel checks](#inspector-mod-panels) with two providers. | Keep the external window distinct from an in-game tab. Verify any new rendering or input path separately. |

[view-search]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/GUI/LiveView.cpp#L1036-L1108
[view-watch]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/GUI/LiveView.cpp#L591-L654
[view-restore]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/GUI/LiveView.cpp#L678-L799
[view-edit]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/GUI/LiveView.cpp#L1376-L1429
[view-export]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/GUI/LiveView.cpp#L2333
[object-call]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/LuaType/LuaUObject.cpp#L92-L285
[console-code]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/Mod/LuaMod.cpp#L3137-L3330
[console-local]: https://docs.ue4ss.com/lua-api/global-functions/registerconsolecommandhandler.html
[console-global]: https://docs.ue4ss.com/lua-api/global-functions/registerconsolecommandglobalhandler.html
[console-pre]: https://docs.ue4ss.com/lua-api/global-functions/registerprocessconsoleexecprehook.html
[console-post]: https://docs.ue4ss.com/lua-api/global-functions/registerprocessconsoleexecposthook.html
[key-api]: https://docs.ue4ss.com/lua-api/global-functions/registerkeybind.html
[key-check]: https://docs.ue4ss.com/lua-api/global-functions/iskeybindregistered.html
[key-code]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/Mod/LuaMod.cpp#L1451-L1750
[key-cleanup]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/UE4SSProgram.cpp#L1516-L1545
[owned-tab]: https://github.com/UE4SS-RE/RE-UE4SS/blob/30afe5fff94a94c2313e220b2002059a080da9a0/UE4SS/src/Mod/CppUserModBase.cpp#L50-L105
[fdk-keys]: https://github.com/rebelshadowrm/FDKss/blob/60745adffa1516777bd557e3b4f990bf2d5d74c4/src/runtime.cpp#L4188-L4199
[fdk-focus]: https://github.com/rebelshadowrm/FDKss/blob/60745adffa1516777bd557e3b4f990bf2d5d74c4/src/windows/attach.cpp#L2241-L2254

## Saved Actor selection

`P09.inspector.copied-slot-selection` passed the
[RC34 installed checks](milestones/M03-typed-inspection-and-watches.md#rc34-package-checks).
The [Windows selector](../reference/tools.md#inspect-a-saved-actor-slot)
and [guarded command](../reference/actor-export-query.md#check-one-record-in-the-windows-inspector)
agreed with independent field samples for two equal names on
every pinned build. Missing results clear the current display.
A failed Scene or slot count check retires the selection.

The [next check](DECISIONS.md#trace-a-saved-actor-to-its-owning-scene)
follows an Actor to its owning Scene and parent in the saved tree.
The export contains the links. The window currently shows only
the Scene number in the table and the current Scene class on a
successful read. Live hierarchy discovery, editing and stable
object identity remain open.

## Inspector mod panels

The [P09 operation](DECISIONS.md#control-a-mod-from-the-installed-inspector)
covers external controls. The [Lua helper](../reference/lua-api.md#publish-status-and-settings)
publishes copied status and up to six boolean controls for the
[installed inspector](../reference/tools.md#inspect-a-mod-panel).
A control binds to a single mod instance, revision and one-use ticket.
A second view must refresh after a change. The inspector leaves an
unconfirmed command for the user to reconcile.

[RC33](milestones/M01-installed-author-platform.md#rc33-package-checks)
verified a display change by mouse and keyboard on all eight pinned
builds. A companion continued updating during primary replacement.
The two mods withdrew their publications on disable. Separate host
checks exercised unavailable context and single-mod removal. Synthetic
tests covered malformed and missing replies.

For changes to this feature, repeat the following checks.

- Use the released API to show meaningful status and a control.
  Show when context is unavailable. Independently verify a visible
  state change and the selected value.
- Keep input inside the focused controls. Check a second provider
  and a separate client. Changing one setting must leave the peer
  advancing with its own values.
- Refuse a stale view after a new publication, reload or replacement.
  Test malformed messages, unsupported builds, transport failure and
  removal of the owner. A missing reply must never trigger an automatic
  repeat of a change.
- Check successful and rejected replacements, disable, cleanup and
  restart in two fresh protected processes on each build. Include an
  [independent author](GOAL.md#144-independent-author-protocol)
  working from the public distribution.

The
[Sky text overlay](../reference/lua-api.md#display-mod-text-in-the-sky-overlay),
in-game rendering, controller input, object edits and method calls
have separate acceptance requirements.
