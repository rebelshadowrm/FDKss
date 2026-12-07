---
name: fdk-evidence-inspection
description: Inspect saved FDK native tracer or frozen-function reports using bounded byte-checked summaries; use for original-code triage and selecting an exact next function or callsite. This does not launch games or accept a native API.
---

# Inspect saved native evidence

Frozen reports can include separately anchored straight-line leaf sequences.
The summarizer checks their bounded decoding and call/pointer anchors while
marking `registered_function_family=false`. Do not substitute them for complete
registered families or infer field extent, callable ABI or receiver lifetime
from a short getter. Use the code and consumer evidence appropriate to the claim.

Opt-in frozen `leaf_data` records preserve supported RIP move-read dependencies.
The summarizer rechecks target/width, section claims, byte hashes and complete
recorded read coverage before filtering; source/matched/omitted counts stay
explicit. Data bytes are omitted from summaries. A zero count means no supported
RIP move-read in those leaves, not absence of all dependencies. Original PE flags
and saved hashes do not establish runtime constancy, type or ABI.

Use the [evidence tools](../../docs/reference/tools.md) before writing another
report parser. `tools/summarize_engine_evidence.py REPORT.json` understands
version1 call, reference, member and frozen-function formats, including their
different nested rows. It checks supplied body hashes and instruction bytes.

Start with the compact inventory. Use `--entry 0xPRIMARY --calls` to inspect
selected calls, or `--around 0xSITE --radius 32` for local instructions. Add
`--entry-range 0xSTART:0xEND --site-context` to inspect selected member/reference
sites inside a candidate code region. Check matched counts and truncation before
treating that selection as complete; displacement matches do not identify a receiver.
For low member offsets, `trace_engine_members.py --entry 0xPRIMARY` or bounded
`--entry-range START:END` inspects decoded operands in selected complete families.
This supports disp8/zero without broadening the whole-image disp32 scan. Preserve
requested/rejected/unmatched counts; RBP/indexed matches do not establish the
receiver. The compact summary preserves full source requested/matching/rejected/
unmatched accounting even when its displayed rows are filtered. See the tool
guide for selection/body budgets.
Use `--watch MEMBER:BYTES` on a selected body or entry range when a wider
operand may start before the member. Check the overlapping windows, recorded
operand width and original base/index before assigning an effect. `LEA`
matches its address displacement only. The saved compact summary retains each
selected site's window list and original instruction bytes.
For a whole executable, a watch at offset 128 or higher searches bounded
encoded positive disp32 starts with decoded widths up to 64 bytes. Check
`watch_discovery` and rejected raw candidates. Use selected bodies for low
offsets or alternate encodings. An empty watch result leaves indirect and
unmodeled producers open.
Use `--max-member-offset` to raise the explicit displacement ceiling for a
large object. Keep the raised ceiling with the report and continue to verify
the original receiver and encoded displacement.
Use `--rtti-class <decorated-name>` and optional `--vtable-slot` selectors to
reduce low-offset scans to one original primary table. Keep the primary
table word/slot mapping, deduplicated body counts and rejected entries. Trace
the receiver of each matching instruction independently.
Add `--vtable-rva RVA` to select a specific recovered table for that class.
Keep the original locator bytes, subobject and constructor offsets and all
selected slots in the compact summary. Follow any adjustor code separately.
Use `--follow-fixed-adjustors` for the supported unregistered fixed RCX
subtraction and direct jump. Keep both entry scopes, the raw adjustment and
the target's body disposition. Constructor displacement, indirect adjustments
and receiver lifetime require their own evidence.
For a selected alias question, use `trace_engine_ownership.py --index
ENTRY:edx:VALUES` with an explicit receiver hypothesis and bounded original
index evidence. Inspect the zero-extending write and scale before reusing the
reported offsets. Preserve unknown paths and input assumptions in the receipt.
For a selected straight-line callee, `--leaf-call CALL:ENTRY` projects its
simple RCX-relative moves using the exact original call and copied caller
receiver. Inspect the call anchor, leaf hash, receiver alternatives and width
before using a projected field effect. Keep unknown callers explicit.
`--disassemble` using the documented pinned Capstone dependencies when assembly
helps decide the next original-code question. Keep the new output private with
`--output NEW.json`; preserve its source hash and the full original report.

A `walk-only` caller has no supplied body bytes and no computed body pin. Inspect
that primary entry through `trace_engine_calls.py --entry` before selecting its
body. A rejected or unregistered leaf remains rejected; recover a bounded leaf
separately rather than guessing its end. Empty results and truncated selections
retain their limits. The summary does not reread the executable or supply missing
ABI, receiver lifetime, exception or cancellation proof.

For calls through a normal PE import slot, use `trace_engine_calls.py
--sha256 PIN --import-iat RVA` with the exact recorded executable hash and slot
RVA. Check the DLL and name or ordinal, raw candidates, rejected families and
selected caller entry. The compact reader checks the recorded RIP-relative call
bytes and slot calculation. `--entry` supplies body context for a selected
primary entry. Delay imports, other indirect forms and runtime import targets
require separate evidence.
For an explicitly selected original import jump, use `--sha256 PIN
--import-thunk RVA` to check the decoded instruction, normal IAT slot and
complete incoming rel32 sites. A zero count records the selection without a
complete incoming edge. Keep the jump and runtime import destination distinct.
When a selected entry reaches the supported AMD64 byte-remapped switch, use
`--sha256 PIN --entry ENTRY --switch-case SELECTOR:VALUE`. Record why the
chosen EDX value reaches that block, the exact guard and selected cells, and
any unresolved edges in the ordinary or projected walk.
Add `--with-switch-table-data` to check the bounded full remap and all
referenced dword cells. Inspect unresolved paths that enter the checked
data or reach its boundary. Keep independent proof of any call-return
assumption that could affect those paths.
Use `--stop-call CALL:ENTRY` when the exact direct call and separately
registered original wrapper prove a bounded straight-line path to `INT3`
or `UD2`. Keep the ordinary and table-only reports for comparison and
retain exception, unwind and trap-handler behavior as separate evidence.

Use the selected complete originals and their independent consumers to establish
the actual contract before extending native support. A copied input/result hook
and a retained receiver API require different evidence. Fresh live acceptance
still uses the shared game-test runner and independently checked state.
