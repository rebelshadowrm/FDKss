# Copied application timing

The pinned original Nordics build supports `fdk.application_timing_snapshot()`
after checking `game.capabilities.application_timing`. The no-argument binding
`engine.application_timing` returns a copied uint32 update counter, float update
step and float reported FPS. The wrapper returns
`{update_counter, delta_seconds, reported_fps}`. Other builds remain unavailable.

These are Application values, not wall-clock measurements or a gameplay clock.
The counter wraps modulo 2^32; zero is valid after initialization and wrap.
The native publisher refreshes reported FPS only when its incoming float step
exceeds the pinned threshold, approximately 0.0001 seconds. A zero/small step can
therefore retain a historical FPS. The constructor initializes the words to zero.

The copy requires exact build, owner thread, static Application root/table and
complete original publisher/constructor bodies, plus unchanged referenced
threshold/reciprocal constants. Non-finite values and values outside the API's
0..60 step and 0..10000 FPS bounds refuse. No engine objects or pointers are
returned, and no native game routine is called. Reads remain non-atomic.

Independent external sampling compares complete timing tuples while the
owner-thread query runs; it does not freeze the game or substitute another call
through this API as evidence. Synthetic tests cover initialized zero, uint32
boundaries and malformed float values; private original checks cover actual
initializers, publishers and receiver forwarding. Natural loaded-game behavior
and startup acceptance are reported separately.

Two fresh-process startup/reload runs matched complete tuples against independent
memory sampling. The same DLL passed the Sky2 known-save field regression and
original Nordics loaded-field/Main transitions with the MenuAwareReload example.
Those observations do not establish a safe native save-load operation or provide
an Actor lifetime contract.
