# Public and private test evidence

Public fixtures contain synthetic inputs, modeled expected outcomes or numerical
comparisons from controlled cases, not executable/assets/save/raw gameplay dumps.
The modeled actor cleanup outcomes are authored cases, not original function bytes.

Bulky original-byte research fixtures are absent from public tree/history. Their
identities are in ../private_evidence_manifest.json. Affected Python checks report
explicit skips by default; synthetic checks in the same files still run. A public
CTest pass does not establish private original-code coverage, fresh game acceptance
or full parity.

For local research, preserve evidence from the exact authorized game build.
`tools/freeze_engine_evidence.py` freezes selected complete bodies/words, not every
historical fixture format. Reuse your independently preserved fixture set instead
of guessing missing fields. Enable original-code checks with:

```powershell
$env:FDKSS_PRIVATE_EVIDENCE = '1'
ctest --test-dir build -C Release --output-on-failure
```

Every manifest-pinned private fixture must exist and match SHA-256 in that mode.
Missing/changed evidence fails, rather than becoming an accepted synthetic
substitute. Keep reconstructed files in ignored paths. A new evidence revision
requires explicit provenance and a reviewed manifest update.

## Bounded emulation

The original-code checks that use [`bounded_run`](../checked_emulation.py)
need the [model verification dependencies](../../tools/model-verification-requirements.txt).
The helper starts Unicorn once and checks its timeout flag and x86-64
instruction pointer before the test reads the result.

- `emulator timeout` means Unicorn reported that the time limit expired,
  even if the instruction pointer reached the expected address.
- `unexpected stop without timeout` means the instruction pointer missed
  the requested address. Check the instruction budget and the executed path.
- After a successful stop, the test still checks the values, memory writes
  and callbacks relevant to that case.

Keep the start and stop addresses, limits and reported flag with a failure.
The [synthetic checks](../checked_emulation_tests.py) exercise these
diagnostics without installing Unicorn or using private fixtures.
