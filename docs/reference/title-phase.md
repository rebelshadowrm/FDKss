# Copied title phase

The pinned Daybreak I build supports `fdk.title_phase_snapshot()` when
`game.capabilities.title_phase` is true. It returns a fresh Lua table of owned
scalar values, or nil before the observer has captured a valid title update.
Other games do not register the native binding. Extra arguments are refused.

The observation contains `samples`, `stack_position`, `state_id`,
`requested_state_id`, `frame_count`, `age_milliseconds` and `update_thread`.
The phase IDs belong to this game's title controller, independently of the
Application's state IDs. The record index is 0 through 3; states are 0 through
25. The frame counter saturates at 2147483640. `samples` is an observer sequence
and wraps to 1 at the maximum signed 64-bit integer; it is not a scene generation.

An exact-body-checked hook copies the inline record at the incoming native
update boundary, forwards the original receiver and float delta once, then
publishes the owned copy after a normal return. It verifies the pinned caller
and receiver identity before copying. It retains no receiver and performs no
receiver read after forwarding. Exceptions publish nothing. The title update
may run on a different thread from the Framework callback; locked publication
transfers only copied scalars. Lua queries still require the verified owner.

The result is the last completed observation of a pre-dispatch record. It can
remain available after title exit, so consumers must check age and advancing
samples when they need fresh evidence. It is not a universal menu-ready flag,
an input API or permission to invoke native save loading. Native code may have
changed the phase after the observation. No public engine references are exposed.

The [game-test runner](game-tests.md) uses independently bracketed memory copies
to validate this API. For its exact isolated Daybreak save route, stable phase 6
after its entry update identifies the top-menu input loop; stable phase 13
identifies the Continue confirmation loop. Each input requires two fresh,
advancing, independently checked observations and Application state 3. These
route-specific gates do not generalize to another build, fixture or menu path.
The final scene completion remains a separate assertion.

Detach restores and independently verifies the whole 166-byte title update
body before the test-owned process exits. Synthetic tests cover invalid records,
foreign callers, worker-thread publication, native exceptions, disabling during
a call and receiver destruction during forwarding. Private opt-in original-code
tests establish the pinned dispatcher and caller; public tests use synthetic data.

The Daybreak II test route reads its separately recovered, uncached title records
through a read-only diagnostic module. Its dispatcher is inlined into the field
manager and has different storage bounds and ownership. This diagnostic does not
enable `game.capabilities.title_phase` or register a second public native binding.
The test brackets the application-state comparison with native copies and requires
counter progress before input. Its title baseline is application state 4, which
also occurs in gameplay; the separate phase conditions are essential.

## Sky 1 title diagnostic

`sky1_title_state.py` reads the original title controller from one existing
process of the pinned Sky 1 build. It checks the executable and original title
bodies, then reads the same copied values twice around the recognized field
manager, controller, and TopMenu identities.

```powershell
python tools/sky1_title_state.py --pid 1234
```

Supply `--creation-filetime` to require a specific process creation identity.
An observed snapshot has an active `record_index` from 0 through 3, the stored
`state_id` and `requested_state_id`, `frame_count`, a `top_menu` Boolean,
and `atomic: false`. The original dispatcher copies the requested ID to the
current ID, clears the frame count when they differ, and increments the count
after dispatch. The IDs are 0 through 27, with `-1` as the sentinel. The frame
count saturates at 2,147,483,640. Menu presence alone grants no input or gameplay
readiness.

The diagnostic reports a missing manager or controller, unverified layout,
changed sample, or failed read with a null snapshot. The original cleanup can
free the controller before it clears the manager slot. Treat each observation
as a copied sample with no retained receiver.
