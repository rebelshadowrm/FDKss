# Optional tools for save-driven integration testing

Assessed October 12, 2026. The accepted Sky2 runner uses existing FDKss mechanisms;
none of these tools is a runtime dependency or a substitute for process/save
identity, independent state assertions or restoration.

| Tool | Concrete possible improvement | Verified FDKss reuse in this task | Disposition |
| --- | --- | --- | --- |
| Microsoft TTD | Capture a reproducible failure, then query the exact ordering of memory writes, calls and exceptions offline | Documentation assessed; no trace recorded, debugger attached or timing claim validated | Optional failure investigation; keep separate from normal acceptance timing |
| ReClass.NET | Visually review the already pinned roots/structures and changed memory; export candidate declarations for review | Documentation assessed; no project/layout imported and no process edited | Optional manual layout research; the bounded read-only helper already serves runner assertions |
| Ghidra BSim | Rank candidate matching functions across the independently pinned FDK executables | Documentation assessed; no database populated or function match accepted | Future cross-build research; not needed for one accepted Sky2 build |
| Sky 1st save CRC project | Additional read-only corruption checks for full-size Sky1 fixture copies | Pure checksum externally compared with original Sky1 code/table and copied saves; not incorporated in runner | Useful Sky1-specific research/validator reference; no Sky2 promotion, source integration or fork |

## TTD, ReClass.NET and BSim boundaries

[Microsoft's TTD documentation](https://learn.microsoft.com/en-us/windows-hardware/drivers/debuggercmds/time-travel-debugging-overview)
describes record/replay queries and recording's permission, time and storage
costs. A targeted failing-scenario trace could explain why an update, input or
cleanup occurred. Recording changes timing, so such a trace needs separate
acceptance against an ordinary run. No recording was attempted in this task.

[ReClass.NET](https://github.com/ReClassNET/ReClass.NET) supports RTTI, memory nodes,
changed-memory display, declarations and write/access debugging. Those features
can assist a human reviewing an already pinned layout. Its interactive editing
and process-control features are unnecessary here. A displayed structure or
readable pointer does not prove native receiver ownership or field semantics;
no layout was imported into FDKss.

[Ghidra BSim](https://ghidra.re/ghidra_docs/GhidraClass/BSim/README.html) finds
structurally similar functions. Matching a known checksum/update function to a
contrasting build could prioritize bounded disassembly work. The
[match-evaluation guide](https://ghidra.re/ghidra_docs/GhidraClass/BSim/BSimTutorial_Evaluating_Matches.html)
warns that even perfect similarity does not establish compatible data types.
Each candidate still needs original body, ABI, field and lifetime proof. No
cross-build search, database or accepted match was created here.

## Sky 1st checksum: verified scope

Peer: [CxJuice/Trails-in-the-Sky-1st-Chapter-Save-CRC-FIX](https://github.com/CxJuice/Trails-in-the-Sky-1st-Chapter-Save-CRC-FIX),
inspected revision `c31fcbc19c6831b4cc3c390ad5f9d74b5886ade3`; MIT.
The pinned original Sky1 SHA-256 is
`4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf`.

Independent static inspection found the non-unwinding checksum leaf at RVA
`0x2073a0`, decoded through its return at `0x207412`. It seeds EAX with
`0x1f3ffc`, processes `0x7cfff` groups of four consecutive payload bytes starting
at offset 12, and returns the raw accumulator without a final complement.
The original 256-entry table at RVA `0x7a0d30` matches both the peer and an
independent bitwise generator for the reflected IEEE CRC-32 polynomial
`0xedb88320`. A decoded callsite in a registered caller family has a direct call at `0x3646b2`
and compares EAX with the stored DWORD at buffer offset 8. These facts pin the
checksum contract to this Sky1 executable; they are not inferred from the README.

Three copied Zstandard-compressed Sky1 `user.dat` fixtures (save000..save002)
decompressed to 2,048,008 bytes. Stored checksums matched the peer's pure
function and independently seeded zlib CRC computation in all three cases.
A payload-bit change on a copy produced a mismatch; original and copy file
hashes stayed unchanged. Only pure helpers were invoked, never the repair CLI.
This is static routine/table/caller proof plus copied-file comparison, not native
execution, damaged-save game-load acceptance or general save-semantic validation.

## What can be reused and what remains unverified

The fixed-size payload range, seed, table polynomial and stored-checksum offset
are useful evidence for a future **read-only, exact-build Sky1 fixture validator**.
Such a validator must require the verified size/layout, bound decompression and
reject truncated/unsupported inputs. The peer function's rounded group count
raises IndexError on an incomplete final group; it is not a robust format validator.
Its CLI automatically rewrites mismatches and has no appropriate read-only mode
for this runner. Do not invoke it on original saves or enable automatic repair.

Examined Sky2 saves use a different single `savedata` binary (the selected fixture
is 91,280 bytes), rather than this Sky1 `user.dat` contract. Sky2 checksum ranges,
container/header semantics and checksum callers have not been proven here.
No Sky1 offsets, algorithm or decompression assumptions enter the Sky2 runner.

Restoring an exact known fixture is a byte-identity operation: preserve and
verify its SHA-256 rather than changing its checksum. A valid CRC can still belong
to the wrong state and does not authenticate the complete save/header. Since the
current Sky2 workflow needs neither repair nor a Sky1 parser, no peer source was
incorporated, no fork was created, and no new runtime registration was added.
