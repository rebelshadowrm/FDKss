# Copied application state

The pinned **Ys X: Nordics**, **Ys X: Proud Nordics**, **Daybreak I/II**, **Kyoto
Xanadu** and **Beyond the Horizon** builds support
`fdk.application_state_snapshot()`. It returns a new `{state_id = integer}`
table, or `nil` according to the profile's unavailable/sentinel rules.
Check the `application_state` boolean in `game.capabilities` first. Other game
profiles (both Sky builds) currently leave this operation unavailable. Proud
Nordics has separately pinned state publishers and independent loaded-game
comparisons; the accepted labels below are verified for each Ys executable.

| Build family | Copied word and bounds | Accepted live scope |
| --- | --- | --- |
| Both Ys builds | Deque state ID; twelve callback slots | Startup/reload and independently verified loaded Adamas/Main transitions |
| Daybreak I | Last-transitioned ID; eight slots, four inline positions | Two fresh-process startup/reload comparisons |
| Daybreak II | Last-transitioned ID; six slots, four inline positions | Two fresh-process startup/reload comparisons |
| Kyoto | Tracked ID refreshed during pre-update; six slots, sixteen positions | Two fresh-process startup/reload comparisons |
| Horizon | Tracked ID refreshed during worker update; six slots, four positions | Two fresh-process startup/reload comparisons |

Each profile has independent original-code evidence for its fixed application
storage, publication, member offsets, bounds and complete guarded bodies. Horizon's
constructor caller supplies static image storage; its root is required to match
that storage. Similar tables or member shapes alone do not establish this contract.

Daybreak I copies the native manager's **last transitioned state ID**, rather
than a current gameplay mode. It has eight registered callback slots and four
inline state records; stack position zero is valid. A tracked `-1` returns nil,
while out-of-range positions or IDs refuse the copy. Ys instead uses a deque
count and also returns nil for an empty deque. These different rules are kept
in separate build profiles. Daybreak startup/reload copies were independently
verified in fresh processes. Gameplay labels and save-load readiness remain
unverified; no pop/active-state meaning is assigned to a historical tracked ID.

```lua
local state = fdk.application_state_snapshot()
if state and state.state_id == 5 then
    -- Observed main-menu state in original Nordics; keep this policy game-specific.
end
```

The native binding `engine.application_state` takes no arguments and returns one
copied signed integer or nil through `fdk.invoke` and the native plugin host.
Editor annotations are in `include/fdkss/application_state.lua`; they describe
the wrapper and do not grant the operation to unsupported profiles.
Unknown IDs, changed native bodies, wrong thread, invalid application identity
and unstable stack-count observations refuse the operation. The snapshot reads
only fixed words inside static application storage, without following an Actor,
scene, controller or state-record pointer. It does not expose addresses or retain
engine objects. The read is non-atomic and does not provide an ownership lease.

For **original Nordics**, fresh-process comparisons with independent original memory verified state copies
through startup, existing-save loading and main-menu opening/closing. In the
tested Adamas deck fixture, opening Main changed `4 → 5`, and closing it changed
`5 → 4`. State `4` also occurs at the title screen. These IDs are game-specific;
`4` does **not** prove playable readiness, and this API is **not** a safe-save-load
predicate. Short transitions may be missed by polling. No native load routine,
startup skipping, scene lifetime or Actor functionality is accepted here.

Proud Nordics separately passed loaded Adamas/Main transitions `4 → 5 → 4`,
with API values bracketed by independent memory reads, reload lifecycle stops,
frame restoration and unchanged original saves. The `MenuAwareReload` example
uses explicit hash-to-Main-ID profiles to defer a requested mod reload while
outside Main. Evaluate `return menu_reload_request()` in that mod through the
console, then open Main normally. Installation alone requests no reload.
This is a mod policy, not permission to call arbitrary natives inside menus.

The `ApplicationStateObserver` example records copied state transitions and
explicitly reports unavailable profiles. It can support mod policies that suspend
work in observed menus without borrowing gameplay objects.
Kyoto additionally offers a separately verified [presentation rectangle](application-viewport.md).

`runtime_status.py --game GAME --pid PID --application-state` includes this
copied observation alongside core status. Unsupported profiles report
`supported: false` without invoking the unavailable binding; supported profiles
distinguish a nil observation from an available ID. Process creation, executable
and loaded module identities are checked before and after the queries.

`run_game_tests.py --game ysx --scenario core-lifecycle --with-application-state`
brackets owner-thread API copies with independent memory reads before and after
reload. This core scenario alone does not load a gameplay save. Use
`--isolate-saves` for tests that may cause game-written system data or autosaves:
the runner protects the original directory by renaming it on the same volume,
runs against a copy, then restores the originals after verified process exit.
Generated files and a recovery journal remain in the private result directory.
An existing game blocks isolation; failure to exit leaves the originals protected
at the path in the journal. This performs no save repair or checksum mutation.

`fdk.observe_application_state(seconds, callback)` samples this verified copy
using mod timers and returns a token for `fdk.cancel_timer(token)`. The interval
must be finite and in 0.01..60 seconds. The first callback receives
`(current, nil, true)`, including an unavailable nil observation. Subsequent
callbacks receive `(current, previous, false)` only when the sampled ID or nil
status changes. Both tables are independent copies; mutating callback arguments
does not change the observer's comparison baseline. Timer errors cancel the
observer, and reload/stop discard the mod's timers. Check capability availability
before registering. This samples changes and can miss short native transitions;
it supplies no event-completeness or gameplay-readiness guarantee.
