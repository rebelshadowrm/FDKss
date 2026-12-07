# Copied application timing

Both pinned Nordics builds support `fdk.application_timing_snapshot()` after
checking `game.capabilities.application_timing`. The no-argument binding
`engine.application_timing` returns exactly three copied values: a uint32 update
counter, float update step and float reported FPS. The Lua wrapper returns
`{update_counter, delta_seconds, reported_fps}`. Other builds remain unavailable.

These are Application values. The counter wraps modulo 2^32; zero is valid after
initialization and wrap. The publisher refreshes reported FPS only when its
incoming step exceeds the pinned threshold, approximately 0.0001 seconds.
A zero or small step can therefore retain a historical FPS. Constructors
initialize the words to zero. Neither these values nor Framework update deltas
supply a wall-clock FPS measurement, gameplay clock or readiness predicate.

| Pinned profile | CApp counter | Reported FPS / step | Constructor / publisher |
| --- | --- | --- | --- |
| Original Nordics | `+0x30d8` | `+0x30e0` / `+0x30e4` | `0x1c8280` / `0x1ce0e0` |
| Proud Nordics | `+0x3798` | `+0x37a0` / `+0x37a4` | `0x21eff0` / `0x224b30` |

Each copy requires the exact build, owner thread, own static Application root
and table, original publisher/constructor bodies and unchanged referenced
threshold/reciprocal constants. The two profiles have separate original evidence;
their similar layouts do not enable another build. Non-finite values and values
outside the API's 0..60 step and 0..10000 FPS bounds refuse. No engine pointer or
object is returned and no native game method is called. Reads remain non-atomic;
counter bracketing does not prove every word belongs to one update or exclude
all concurrent writers. Extra arguments and malformed result arity/types refuse.

`runtime_status.py --application-timing` adds the copied section where supported;
unsupported profiles do not query the binding. For repeatable acceptance, add
`--with-application-timing` to the shared core runner, or `with-application-timing`
to a [matrix case](game-tests.md). It requires two advancing Framework observations
at startup and on both sides of reload. Each complete API timing tuple must match
an independently read native tuple from the bounded sampling window. Application
counter wrap is separate from Framework owner/progress checks. Save isolation and
known-scene acceptance remain separate options and assertions.

The sampler checks the exact process profile and static root/table, brackets
counter reads, bounds stored samples and joins its reader before returning.
It uses short sleeps instead of a coarsely quantized event wait. A missed tuple
remains an observation gap: the runner resets consecutive matches and records
up to eight distinct nearby native tuples and the API tuple. It does not accept
a partial tuple or relax numeric equality. A sampling window can still miss a
rapidly changing value; a bounded timeout preserves the failed receipt.

The saved-result auditor validates all six comparison packets, capability and
availability flags, owned copies, owner/progress and matrix declarations. This
is historical consistency, not a fresh observation. Public synthetic checks,
actual Lua-host tests and opt-in original-code checks establish different layers;
fresh title and isolated known-save runs supply runtime acceptance. None of them
establishes a retained Actor lifetime or a callable native save-loading API.

## External stored observations

`memory_state_trace.py --application-timing` selects the three stored words on
either pinned Nordics build. The external reader verifies the exact original
constructor, publisher and constants around two immediate copies on one
process handle. Each copy checks the original typed Application source and
counter, alongside the stored application state and scene. Exact float32
bits, including signed zero, are preserved in matching pairs. The external
reader can observe the words without an FDKss module or an owner callback.

Use `memory_state_batch.py prepare --application-timing` for a repeatable
check. Version 3 child receipts explicitly record the mode and replay through
the existing read-only report. See [external stored observations](memory-state-trace.md).
