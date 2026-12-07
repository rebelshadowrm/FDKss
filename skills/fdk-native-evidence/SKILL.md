---
name: fdk-native-evidence
description: Recover and validate a bounded FDK native field, call, hook or ownership contract from pinned original code. Use for uncertain native semantics before public API promotion.
---

# Prove a native contract

Define the exact build, receiver, representation, execution boundary and observable
effect. Name a falsifying case before adding a profile. Reuse the tools documented
in [the tool guide](../../docs/reference/tools.md); diagnostic candidates do not
approve a callable ABI or engine lifetime.

Pin executable hash and original bytes/RVAs. Complete entry-reachable bodies and
chained unwind families matter; a snippet or next jump-table entry is not a function
boundary. Retain rejected/indirect/exceptional routes. Live detours are not originals.

Recover wrappers/callers, receiver extent/retention, argument/result widths and
dependencies. For asynchronous work, distinguish every producer, completion,
cancellation and teardown; one worker join does not cover other queues. Pointer
readability or a vtable match does not exclude same-address reuse.

Use `trace_engine_ownership.py --root-slot RVA --root-watch OFFSET:BYTES`
with exact entry selections and `--sha256` when a complete body loads a known
original global pointer. Compare the root-derived effects and argument escapes
with the raw instructions. Follow the recipient's separate body to establish
effects through the argument. A root-derived offset gives conditional
provenance. Pointee lifetime, pointer chasing and spill reloads need their own
evidence. Use `--discover-root-readers` when the exact entry inventory is open.
Review rejected candidates and narrow `--entry-range` if more than 64 complete
entries match.

Express a scoped contract with meaningful original/synthetic refusal cases.
Compare expected results independently rather than through the same adapter twice.
Keep field semantics, pure instruction effects, private execution, public API and
natural game acceptance distinct. SDK/inspector/consumer declarations must agree.

Use freeze_engine_evidence.py for selected originals when appropriate. Keep bulky
original dumps local under the [fixture policy](../../tests/fixtures/README.md);
publish the reproducer, identities and limitations. Live changes require fresh
process/build/module identity, original-state baseline and reversible cleanup.
Never overwrite a loaded DLL or treat injection return as owner-thread readiness.

An unregistered leaf can be preserved separately with `--leaf-call SITE:ENTRY`
from a selected complete caller, or `--leaf-word WORD:ENTRY` from an exact
preferred-VA pointer. Only bounded straight-line data code through the first
plain RET is accepted; registered-code overlap and unsupported control flow
refuse. Its sequence/anchor bytes do not approve a callable ABI, field extent,
RTTI receiver, lifetime or registered function-family pin.

For selected leaf RIP move-read dependencies, use `--leaf-data` instead of manual
target arithmetic. It records bounded exact spans from PE-declared read-only
non-code sections, with instruction origins and byte hashes. Other addressing
and complete dependency semantics remain outside its scope. Keep raw data private;
original PE flags do not prove runtime immutability or an initializer's full ABI.

For an SDK/editor consumer of existing owned snapshots, use the
[copied-value API bundle](../../docs/reference/copied-api-sdk.md) before inventing
native field or receiver declarations. The opt-in mode selects accepted
capability/API annotations by separate exact build pins, without RTTI scanning
or live queries. It leaves native properties/methods/calls empty; Sky uses its
existing full SDK. Keep generated stubs as editor inputs, check active runtime
capabilities, and preserve the separate original-code/live acceptance route for
any new native operation.
