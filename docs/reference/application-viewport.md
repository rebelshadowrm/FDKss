# Copied presentation rectangle

The pinned Kyoto build supports `fdk.application_viewport_snapshot()` after
checking `game.capabilities.application_viewport`. Other builds leave this
operation unavailable. The no-argument wrapper returns a new table with integer
`x`, `y`, `width` and `height`, or nil while both dimensions are zero.

This is the application's aspect-clamped presentation rectangle, before the
renderer applies its separate scale. It is not the desktop window rectangle,
physical display size or final render-target dimensions. Mods can use it to
observe presentation changes and choose their own layout policy; this operation
does not provide a drawing API or renderer access.

The native binding `engine.application_viewport` returns four copied integers
or one nil. It refuses arguments, the wrong thread/build/storage/table, changed
complete native bodies, unreadable words, changing sampled dimensions/offsets,
partially zero dimensions and values outside the API's 0..65535 coordinate and
1..65535 dimension bounds. These bounds are a refusal policy, not an engine limit.
Copies are non-atomic; no borrowed pointers, native game calls or ownership leases
are exposed. Similar fields in another game do not enable the operation there.

Complete original initialization, aspect-clamping publishers and renderer
consumers establish the field meaning. Two fresh-process startup/reload tests
matched independent original-memory reads. The accepted fixture observed
`{x=0,y=0,width=2560,height=1440}`. Dynamic resize, aspect-ratio changes and device
loss have not yet been accepted; startup observations do not prove those paths.

`ViewportObserver` polls copied rectangles and reports unsupported profiles.
`run_game_tests.py --game kyoto --scenario core-lifecycle
--with-application-state --with-application-viewport` additionally checks API
arity, independent copies and observer stop across reload. Supply the normal
executable/save/bin/output arguments and `--isolate-saves` as described in
[game tests](game-tests.md). Editor metadata is in
`include/fdkss/application_viewport.lua`.

`fdk.observe_application_viewport(seconds, callback)` follows the same sampled,
cancellable copied-value contract as [state observation](application-state.md).
It compares x/y/width/height and delivers independent current/previous tables.
The example uses this helper. Its observation counter counts delivered changes,
including the initial sample, rather than polling iterations.
