# Copied Framework timing

The separately pinned Daybreak I, Daybreak II, Horizon and Kyoto builds implement `fdk.framework_timing_snapshot()` when
`game.capabilities.framework_timing` is true. The no-argument native binding
`engine.framework_timing` returns four finite float32 values and two integers.
The Lua wrapper returns a new owned table with those six fields and `atomic=false`.
Other profiles refuse; the separate Nordics Application counter/FPS API retains
its own supported builds and schema.

| Field | Daybreak I/II offset | Horizon offset | Selected producer behavior |
| --- | --- | --- | --- |
| `clamped_step_seconds` | float32 `+0x34` | float32 `+0x104` | Timer input narrowed to float32, clamped against reciprocal uint32 denominators |
| `scaled_step_seconds` | float32 `+0x38` | float32 `+0x3c` | Clamped step multiplied by the stored scale |
| `smoothed_step_seconds` | float32 `+0x3c` | float32 `+0x40` | The native statistic of populated raw-step entries multiplied by scale. Daybreak uses a sequential mean and Horizon uses a median. |
| `time_scale` | float32 `+0x40` | float32 `+0x44` | Stored multiplier; no writable clock-control contract |
| `history_next` | uint32 `+0x88` | uint32 `+0xc4` | Next slot, wraps from 15 to 0 on Daybreak and from 29 to 0 on Horizon |
| `history_count` | uint32 `+0x8c` | uint32 `+0xc8` | Population, saturates at 16 on Daybreak and at 30 on Horizon |

The initializer sets the step words to zero and scale to one. The selected
Daybreak producer uses a 16-entry ring starting at `+0x44`, with the mean at `+0x84`.
Horizon uses a 30-entry ring at `+0x48`, with the median at `+0xc0`. For an even
population it adds the two middle float32 values and multiplies by one half.
The frame routine consumes the smoothed/scaled word. The ring index wraps and
the population saturates: neither is an update counter or persistent identity.
Copies do not establish FPS, wall-clock accuracy, gameplay time or owner progress.

Each native copy requires the exact build, active verified owner callback,
Framework root/table/thread, complete original constructor/publisher and reciprocal
constant. It re-resolves the root and compares repeated field/history copies,
preserving signed zero. Nonfinite floats, wrong tags/arity, invalid history words,
changed/unreadable sources and extra arguments refuse. Unknown/all-writer paths,
atomicity, retained references and receiver lifetime remain outside the contract.
Native widening and Lua representation checks use integer bit operations so
subnormals and signed zero survive DAZ/FTZ modes. They do not change the game's
floating-point control mode; signaling/nonfinite source words refuse before widening.

`runtime_status.py --framework-timing` adds a capability-gated copied section.
The inspector includes it only when the current attachment advertises it, retaining
compatibility with older attachments. Copied-API SDK exports include the read-only
annotation; they provide no native receiver declaration or callable ABI.

For repeatable live comparisons, use `run_game_tests.py --with-framework-timing`
or matrix option `with-framework-timing`. The maintained independent reader
brackets each API query with bounded memory sampling and checks the complete
float32/integer tuple. The runner separately requires two advancing Framework
observations at startup and on each side of reload. Saved-result replay requires
all three phases, exact definitions, copied values and independent owner progress.
Sampling gaps remain explicit; matching stored tuples alone do not imply progress.

Daybreak original checks use four complete families per build:

| Build | Application constructor | Base constructor | Main loop | Frame |
| --- | --- | --- | --- | --- |
| Daybreak I | `0x31770/866` | `0x3f3df0/2847` | `0x4cddb0/6247` | `0x3ffdb0/1346` |
| Daybreak II | `0x2fc60/828` | `0x57b1d0/2919` | `0x66c3b0/6457` | `0x586e30/1477` |

Each opt-in fixture executes its own selected initialization after allocation and
54 supplied-timer producer cases. Daybreak I separately checks the normal control
flow establishing its root, reciprocal constant and source registers; exceptions
and unknown calls remain outside that proof. The shared numerical model tests
clamps, ring wrap, scaling and special floats. Calls/allocation, full caller ABI,
OS timer accuracy and every writer are not executed or inferred. See the
[fixture policy](../../tests/fixtures/README.md).

Fresh source/full/tools-component Daybreak I field trials and an eight-game core
regression passed11 parents with the extended DLL.44 independently matched
Framework packets cover both Daybreak builds, source/full/component status and
source/full inspector consumers. A separately owned minimized Daybreak I phase
passed23 sampled OS states. Twelve Nordics Application timing packets passed
as an unchanged-operation regression. Normal restoration/owned exit and protected
saves passed separately. Earlier Daybreak II acceptance retains its own scoped
evidence. These scopes do not establish
rendering headless operation, resource/FPS savings, writable clock control or
receiver lifetime. Native FP-mode cases are own-process tests; no game mode was
observed or changed.

Horizon has its own complete constructor, producer, median helper, main caller,
frame consumer and timer families. The timing copy pins the constructor at
`0x670b20`, producer at `0x671cf0`, median helper at `0x671ab0`, main caller at
`0xacfdb0` and reciprocal/median constants. Three private methods passed 71
producer cases and two selected initializer slices. The tests execute the
original median sort with a bounded model for its imported `memmove`. Timer
accuracy, allocator behavior and exceptional paths remain outside that evidence.

Fresh Horizon saved-field and eight-game core trials passed nine parents with
the extended DLL and 29 independently matched Framework timing
packets. Horizon's consumers included three status commands and two inspector
clients. The external tools also passed three Horizon traces without FDKss and
three attached, minimized batches. All parents verified normal restoration,
owned process exit and protected saves. The minimized phase covered
25 sampled OS states. [External reads](memory-state-trace.md)
describe their separate stored-only scope.


Existing Daybreak I, Daybreak II, Horizon and Kyoto attachments can use
[`game_state_trace.py --framework-timing`](game-tests.md#optional-framework-timing-on-existing-attachments)
or [passive timing checks](passive-game-tests.md#optional-framework-timing).
Each version 2 core receipt links the independent packet comparison and its
sample limits. The accepted minimized field runs also required advancing core
owner observations.

## Kyoto post-frame timing

Kyoto reads the latest clamped step from its populated 16-entry ring at
`+0x40`. The scaled step, scaled mean and scale are at `+0x34`, `+0x38`
and `+0x3c`. History next/count are at `+0x84` and `+0x88`. The copy requires
a valid populated slot. The ring wraps and saturation preserves the bounded
population.

The producer is part of the 1075-byte Framework frame routine. The runtime
checks the complete installed frame entry and tail, the copied five-byte
stack store, the continuation to frame+5 and the relay to its exact callback
entry. The independent attached reader reconstructs the complete original body
and verifies the relay reaches the sole loaded FDKss executable image. Both
routes check the constructor, main caller and float32/float64 reciprocal
constants. The active callback and repeated field/root/history checks govern
the native copy. [External startup reads](memory-state-trace.md#kyoto-original-frame-timing)
use the separate complete original-frame guard.

The protected Kyoto field trial passed source, full and tools-only status,
source/full inspector, standalone trace and six reusable passive batches.
The owned minimized phase verified 119 sampled OS states.
The external controls recorded 6 no-module observations and all
three attached original-frame refusals. The copied API SDK exposed the owned
operation. Fresh Kyoto and all-eight core trials passed restoration, save
preservation and normal exit. The native clock copy measures the stored tuple
at the verified callback boundary.
