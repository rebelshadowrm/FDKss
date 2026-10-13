# MenuAwareReload

This Nordics/Proud Nordics example defers an explicit mod reload request until the
verified copied Application state reports Main (`state_id == 5`). It uses the
independently pinned executable hashes and refuses requests on other profiles.

From the named-pipe console, evaluate `return menu_reload_request()` in
`MenuAwareReload`, then open Main normally. `return menu_reload_status()` reports
the pending request and deferred update count. Opening Main queues one runtime
reload; the new Lua state starts with no pending request. Installation alone does
not reload mods automatically.

Fresh-process loaded-game acceptance checked deferred field updates, one reload
in Main, the return to state 4, lifecycle stops and hook/save restoration. State 4
also occurs at the title screen and is not a gameplay-readiness predicate. This
policy does not make arbitrary native operations safe in menus.
