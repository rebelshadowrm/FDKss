# FDKss: one durable goal for functional UE4SS 4.0 parity

**Goal charter, revision 2 — December 29, 2026**

**Intended repository:** https://github.com/rebelshadowrm/FDKss  
**Intended installed path:** docs/parity/GOAL.md  
**Comparator:** UE4SS-RE/RE-UE4SS, tag v4.0.0, resolved to an immutable commit during initialization.  
**Starting reference:** FDKss v0.7.0-rc.1. Reconcile the actual current repository and published releases before acting; do not roll back newer accepted work to this reference.

This is one continuing implementation goal. Its milestones are stages of that goal, not separate work orders requiring renewed permission. The implementation route may change as evidence improves. The required outcomes, eight-game scope, evidence standards, and honest release claims remain binding unless the user changes them.

## 1. Mission and standing authorization

Complete FDKss as a practical, general-purpose modding toolkit with the functional capabilities of UE4SS 4.0, expressed through Falcom-appropriate interfaces. A mod author should be able to discover relevant runtime objects and types, inspect and change supported state, call supported game functions, observe and intercept relevant behavior, author Lua and native mods, load applicable game-native logic and resources, inspect and debug those mods, and generate useful SDKs and exports without repeatedly reverse-engineering the same engine foundations.

Deliver that outcome across all eight declared game profiles:

| Profile ID | Game label used in this charter |
|---|---|
| sky1 | Sky 1 |
| sky2 | Sky 2 |
| ysx | Ys X |
| ysxpn | Ys X: Proud Nordics |
| daybreak1 | Daybreak I |
| daybreak2 | Daybreak II |
| kyoto | Kyoto |
| horizon | Horizon |

Use the repository's actual display names, executable identities, languages, editions, and build fingerprints in generated records. These labels do not assert that every edition or future patch is supported.

The user authorizes the agent carrying out this goal to research the authorized local game installations and copied development data; implement and refactor FDKss; maintain its documentation and tests; use isolated worktrees and parallel agents; run the established protected game-testing procedures; commit and push project changes; prepare and merge ordinary project PRs when existing repository rules permit; and create tags, upload redistributable release artifacts, and publish GitHub releases when this charter's gates pass.

**A completed, verified capability promotion is a release trigger. Publish the appropriate release, verify it on GitHub, then continue the next useful milestone. Do not stop at “ready to release” or ask the user again for routine permission already granted here.**

This authority applies to the FDKss project and necessary local development operations. Existing branch protections, required reviews, credentials, platform permissions, license restrictions, and higher-priority safety requirements still apply. Do not change those controls, force-push shared history, move published tags, erase unrelated work, or publish private game material to achieve a milestone. If a real external approval is required, finish the reviewable work, record the exact unmet requirement, and continue other useful authorized work.

Keep the combat logger, saved loadout applications, and other consumers separate from the shared toolkit. Consumer examples may reveal missing primitives and validate public interfaces. They must not take over this goal.

## 2. What parity means

### 2.1 Freeze the comparator and translate capabilities

Pin UE4SS v4.0.0 and build an auditable crosswalk from its supported user-facing capabilities to FDKss equivalents. Use its versioned release and implementation plus individual API documentation. Do not use an outdated consolidated API list as the only inventory, or silently chase future UE4SS releases.

The comparison is functional. Unreal-specific names, UObject layouts, UHT, Blueprint files, Unreal Editor projects, Unreal console commands, and Unreal networking internals are not requirements by themselves. Their useful modding purposes must receive an applicable Falcom equivalent.

For each comparator feature, record:

1. The versioned upstream source or API supporting the comparison.
2. The modder-visible purpose.
3. The FDKss equivalent and capability IDs.
4. Required game/build rows.
5. Observable acceptance tests.
6. Current evidence and remaining gaps.
7. Any genuine lack of a counterpart, with a specific explanation and an alternative workflow where relevant.

Do not use “Falcom has no reflection” as a blanket exemption. Supply systematic metadata, supported schemas, adapters, and public tooling that achieve the corresponding modder task. Equally, do not promise knowledge of unknown native fields or claim an unverified address is a typed function.

### 2.2 Required parity boundary

The mandatory pillars are:

- Runtime, installation, Lua/native mod lifecycle, configuration, persistence, and coexistence.
- Class/type metadata and live object discovery.
- Explicit object identity, borrow/ownership, and lifetime contracts.
- Typed inspection, property watches, validated mutation, and supported collections.
- Native/VM invocation and useful hooks/events.
- Thread dispatch, scheduling, cancellation, and reload cleanup.
- A real Lua debugger.
- A useful live inspector, console, and mod-facing UI/input facilities.
- Machine-readable metadata, Lua declarations, and useful generated native SDKs.
- Packaged game-native logic/content workflows and supported object/resource creation.
- Applicable asset, schema, object, and scene export/editing workflows.
- Practical independent mod authoring.
- Build compatibility, maintenance, packaging, and reliable publication.

UE4SS 4.0's new SDK and debugger belong in this baseline. The generated SDK comparison concerns verified supported type layouts and explicit opaque regions; it does not imply complete recovery of all native code. The comparator itself limits some capabilities to reflected or loaded objects/functions. Its map tooling is not a promise to reproduce every original asset or render every scene perfectly. See the primary sources in Section 16.

### 2.3 Preserve larger FDK ambitions without making the finish line infinite

Track the following as explicit extension work, and use them as prerequisites when a required capability actually needs them:

- Broader recovery of the original Falcom scripting language and higher-level compilation.
- Additional native function, type, and asset coverage beyond the required supported surface.
- Advanced native animation clocks, blending, GPU deformation, shader/material fidelity, and renderer reconstruction.
- Full game reconstruction or very broad asset round trips.
- Complete Archipelago integrations, combat logging applications, and loadout products.
- Automatic adaptation to untested future executable builds.

Do not silently drop useful extension work. However, full original-source recovery, pixel-perfect rendering, every unknown native method, and every future game update are not prerequisites for the finite UE4SS 4.0 parity completion claim. A concrete public mod-authoring workflow may require some of the underlying primitives; those primitives remain mandatory.

## 3. Starting position and how to establish the actual baseline

The reviewed release is **v0.7.0-rc.1**, an experimental source candidate. Its notes emphasize the shared toolkit and separation of consumer workflows. They report 207 passing Windows CTest groups and an authored eight-profile fixture matrix. These facts establish a useful regression baseline, not full live feature acceptance or binary-release readiness. [F1]

Existing repository material describes eight pinned core adapters; Lua and native lifecycle infrastructure; copied SDKs; bounded object/scene inspection; selected gameplay observations and operations; and substantial offline tooling. The depth and evidence vary by capability and game. Broader summaries can lag behind operation-specific records. For example, selected Horizon mutations must not disappear from the ledger because an older summary says non-Sky property packs are unavailable. [F2–F5]

Initialize the ledger from the current code and the most specific accepted receipts. Preserve distinctions among:

- Core runtime support and a specific gameplay capability.
- An authored synthetic fixture and fresh natural gameplay.
- Copied values and retained game-object references.
- Metadata-only SDK output and verified native layouts/calls.
- Offline preparation and successful native loading.
- A callback observation and an engine-owned creation pathway.
- Archived capture/replay success and new live capture.
- Source publication, an RC, and an accepted installable binary.

Read the current AGENTS.md, CONTRIBUTING.md, ROADMAP.md, release definition, feature/support references, relevant subsystem guides, and applicable local instructions. Read only the relevant deeper evidence during work. Preserve existing public priorities and append this program coherently rather than replacing the repository's guidance with a second contradictory authority.

The repository already has cross-game procedures and portable task skills. Reuse them. In particular, inspect the current skills/fdk-state-testing materials, docs/reference/game-tests.md, docs/reference/isolated-game-tests.md, and tests/fixtures/README.md before designing another launcher, route system, receipt format, or game-test harness. Read ignored local guidance such as .agents/AGENTS.local.md when present; keep it private. [F2, F6–F8]

Bootstrap the minimum records needed to execute the next release. Do not spend multiple sessions polishing planning infrastructure when an existing partial can be completed. If a capability is already established by valid current evidence, import that evidence and move on.

## 4. Completion states and the capability ledger

### 4.1 Track the operation, game, build, and claim

A capability row is scoped to a specific public operation or coherent operation family, its game/build applicability, and its supported states. “Objects,” “VM,” “assets,” and “all games” alone are too broad to be rows.

Use these capability statuses:

| Status | Meaning |
|---|---|
| unknown | Applicability, implementation, or evidence has not been assessed. |
| research | Useful investigation exists; no accepted public operation yet. |
| partial | Some behavior exists, but the declared completion contract is not satisfied. |
| established | All required acceptance conditions for that row's declared scope pass and its public contract is usable. |
| regressed | A previously established contract currently fails or has invalidated evidence. |
| not_applicable | The engine/title genuinely has no corresponding operation; the reason and functional alternative have been reviewed and recorded. |

Keep validation level separate: implemented, synthetic-verified, original-code-verified, live-verified, installed-verified. Keep release state separate: unshipped, candidate, published. Keep blockers separate from capability maturity. A useful partial can be blocked without becoming unknown; an established capability can await packaging without becoming partial.

For an offline-only tool, acceptance is based on the relevant real corpus, validated transforms, usable output, and installed workflow. Do not require irrelevant live execution. A runtime claim does require real runtime evidence. A fixture cannot stand in for that evidence.

“Established in Sky2” and “established across all eight profiles” are different claims. A pillar is established across the suite only when all required rows for all applicable profiles are established. Do not aggregate a few selected operations into broad pillar completion.

### 4.2 Define the denominator before claiming completion

For every milestone, declare the supported surface before implementing its final acceptance:

- Object roles and lifecycle situations.
- Property categories and read/write/collection operations.
- Function and event families, argument directions, and replacement phases.
- Script formats, loading states, and resource lifecycles.
- File format versions and round-trip guarantees.
- Public tools, supported builds, and installation environments.

Use a meaningful surface. A single convenient actor and scalar prove a vertical slice. General discovery must address relevant non-Actor roles, relationships, ambiguity, and lifecycle; general property access must address its declared type system and containers.

Partition broad work into honest independently useful subcapabilities. A release may establish copied scene discovery while retained object references remain partial. Name that release accordingly. Do not rename the incomplete umbrella as complete.

Changes to scope require a recorded reason and retained backlog. Splitting a milestone is allowed. Removing required games or weakening tests merely to pass is not. Only the user may change the overall required outcome.

### 4.3 Evidence required for establishment

Each promotion needs:

- Public operation name, supported states, failure behavior, and limitations.
- Source commit and exact tested artifact identity.
- Game profile and executable/module/build fingerprints, where applicable.
- Reproduction command or bounded manual route, expected result, actual result, and verdict.
- Evidence that the implementation is reached and the claimed behavior occurs.
- An independent oracle appropriate to the operation.
- Relevant negative, stale-state, cleanup, and transition checks.
- Installed public documentation and an example using only public interfaces.
- Regression coverage proportionate to the affected code.
- A traceable receipt or manifest that another session can inspect.

Tests must have a way to fail. “Supported” printed by the same binding being tested is not independent confirmation. A setter followed only by its matching getter can share an offset bug; use original-code validation, independently checked state, a visible game effect, or another justified oracle.

Repeated failure without a useful error is not acceptable unsupported behavior. Explicit refusal is an accepted behavior for out-of-contract inputs, not evidence that an in-contract feature is complete.

## 5. Durable staging and resumption

### 5.1 One goal, small active context, durable repository records

Install this charter as docs/parity/GOAL.md. Integrate a short pointer into the existing AGENTS.md. Maintain a compact state index and living milestone plans. Reuse equivalent existing files when that avoids duplicated authority.

| Record | Required purpose |
|---|---|
| docs/parity/GOAL.md | Stable objective, scope, gates, authority, and final acceptance. |
| docs/parity/STATE.md | Current milestone, symbolic worktree/branch/commit, last verified release, next action, blockers, and sanitized pending-action summaries. |
| docs/parity/CAPABILITIES.json | Canonical operation-by-game/build status and evidence links. A comparable existing machine-readable format is acceptable. |
| docs/parity/milestones/Mxx-name.md | One living execution plan per coherent milestone or major slice. |
| docs/parity/DECISIONS.md | Material discoveries, failed hypotheses, order changes, and return conditions. |
| docs/parity/RELEASES.md | Candidate commit, selected version, gate manifest, publication state, artifacts, and actual release URL. |
| docs/parity/evidence/ | Concise redistributable manifests and summaries, not proprietary game dumps. |
| Existing private ignored evidence locations | Full local logs, game captures, original-code inputs, copied saves, machine paths, sensitive receipts, and a local checkpoint with exact process/save/window/pending-action details. |

Keep public STATE.md small enough to read on every resume. Use repository-relative or symbolic identifiers and sanitized evidence references. Keep absolute machine paths, fresh process pins, and detailed pending game/save/window operations in the linked ignored local checkpoint; do not commit them. Archive completed detail; retain links, capability deltas, and decisions. Do not paste the entire charter or history into AGENTS.md. Treat PLANS.md/ExecPlan-style files as an explicit project workflow, not a magical built-in scheduler.

A milestone plan must identify the user-visible outcome, current evidence, prerequisites, implementation options, exact acceptance routes, the next experiment, known blockers, recovery steps, and release conditions. It must be understandable by a replacement agent without hidden chat context.

### 5.2 Resume protocol

At the start of every resumed session:

1. Read applicable instructions, the charter if new or changed, STATE.md, the active milestone, and relevant capability rows.
2. Inspect actual worktree status and remote state. Preserve user changes and distinguish unrelated edits.
3. Check whether the recorded commit, executable builds, test artifacts, and pending release still match reality.
4. Reconcile incomplete external actions. A tool timeout does not prove a mutation, push, upload, or publication failed.
5. Confirm whether a previous game process, mod, hook, timer, background worker, or test save remains active. Follow existing cleanup procedures before starting conflicting work.
6. Reuse still-valid evidence. Invalidate only evidence affected by changed dependencies, builds, artifacts, or assumptions.
7. Resolve active deferrals and open operations before trusting a saved next action. Apply §6.2 to the parent question, including any private return instruction. Reconcile interrupted cleanup under §9.5 and start the highest-value eligible work. Never let a stale public or private queue entry override a validated deferral.

If the previous thread is unavailable, reconstruct the same state from repository records and private receipts. Do not re-audit every historical subsystem, re-ask whether all games are installed, or start again at Sky2.

Checkpoint after accepted implementation, a meaningful test result, a decision changing direction, a game-state-changing experiment, release preparation/publication, and before a planned pause. Abrupt interruption may happen between writes: record intention before nontrivial external side effects and reconcile afterward.

Write checkpoints atomically where practical. Record explicit pending versus completed operations. Never infer success from a checkbox whose evidence is absent.

### 5.3 Native Goal lifecycle

Use a short native Goal pointing to this charter when the interface supports /goal. Codex's documented CLI objective limit is 4,000 characters; the full program belongs in files. Goal state is associated with a thread, and continuation depends on its lifecycle, available budget, environment, and permissions. A paused or budget-limited goal is not a completed project. [C1–C3]

The user may resume the goal whenever time and resources are available. Do not create scheduled automations, increase budgets, change model access, or reconfigure approval policy merely because this is long-term work.

At activation and after an interruption, inspect the native Goal objective and status when available. Report the observed status separately from project progress. If unavailable, say “Goal status unverified”. A long conversation, successful PR, or checkpoint cannot prove a Goal was active. Keep one coordinator for the project. When changing threads, recover the project from disk and establish the objective in the new thread under user direction. Never silently replace an unrelated Goal or restart a competing worker.

### 5.4 One current decision per unresolved question

Keep the current decision and any superseding decision linked in DECISIONS.md. Keep exactly one primary next action in STATE.md with the decision it depends on. Move superseded instructions to clearly labeled history. Keep detailed paths and execution state private. The active plan and private queue reference the same decision. They cannot independently promote deferred work. Prefer the existing records over a new database.

When records disagree, preserve both, compare their evidence and repair the narrow discrepancy. Treat affected work as deferred until resolved and choose eligible independent work. Neither file order nor a newer timestamp authorizes reactivation. Recheck the current decision immediately before dispatch, including after a worker returns, a branch changes, or an interrupted write is recovered.

## 6. Prioritization, dependencies, and avoiding wasted effort

### 6.1 Select work by what it unlocks

Use this order as a decision rule, not a rigid queue:

1. Correct a regression or unsafe contract that prevents trusting an already advertised feature.
2. Implement a proven prerequisite that unlocks the active release or several important partial pillars.
3. Complete a nearly established, independently useful capability using existing code and evidence.
4. Close missing game coverage for a useful shared capability, especially neglected profiles.
5. Extend the next major parity pillar through a usable vertical slice.
6. Advance optional extension work when it enables a required outcome or all higher-value work is blocked.

Consider user value, dependency fan-out, remaining uncertainty, implementation cost, test readiness, coverage imbalance, and release readiness. Do not invent numerical certainty about schedules. Milestones may take days; a bounded experiment must still have a question and a decisive next step.

Maintain one primary release-focused milestone and, when useful, one prerequisite/unblocking lane. Additional agents may independently analyze a different engine family, validate a package, or review evidence. Assign clear file ownership and use worktrees. Serialize game launches, shared test assets, publication, and other contended resources through one coordinator.

### 6.2 Adapt the route while preserving the result

You may split, reorder, combine, parallelize, or replace implementation approaches when evidence favors doing so. You may ship a coherent subset with accurate claims. You may promote an enabling subsystem ahead of the nominal milestone order.

Before changing direction, record:

- What the current approach cannot establish.
- The evidence for that conclusion.
- The alternative or prerequisite.
- Why it is expected to help.
- The acceptance condition for returning to the blocked work.
- Work and evidence that remain reusable.

#### Count progress against the acceptance question

Give each unresolved question a stable key derived from capability, profile or family, operation and missing observable. Reuse the key across route names, builds, scripts, threads, workers, worktrees, PRs and releases while the question remains the same. Link every supporting task to its parent. Record a distinct acceptance condition if a prerequisite has independent value.

Before a trial, state the competing outcomes, the observation that separates them and what would change the next decision. If the checker returns the same verdict for every possible outcome, reject it as a test of that claim. A narrower test can still be useful under its own contract. For a new acceptance checker, use representative positive and negative fixtures to show that its verdict can change. Keep insufficient evidence separate from evidence against the claim.

Count a result as progress for the parent only if it verifies part of its acceptance condition, rules out a plausible explanation, or resolves a specifically named uncertainty in that condition. Record the before/after difference and evidence. A negative result may qualify. Passing navigation, a diagnostic improvement, a larger sample, a successful prerequisite or a release does not by itself reset the parent's count. Preserve useful child results separately.

| When | Required action |
|---|---|
| Before investigation | Predeclare one bounded block with a question, stop point and evidence expected. At the first meaningful result or within 30–60 minutes of active investigation, whichever comes first, assess the parent. Carry elapsed work and attempts across interruptions. Waiting for CI and routine implementation are outside this investigation clock. |
| Two substantially similar failures **or** one block without discriminating parent evidence, whichever comes first | End the attempt safely. Record the remaining uncertainty, accumulated attempts, reusable evidence, blocker and concrete reopening condition. Defer the route, clear every active return instruction and immediately select an eligible alternative. A renamed experiment or fresh session cannot restart the budget. |
| A prerequisite would help | Name the fact it can establish, its own stopping point and its independent value or direct connection to a reopening condition. Limit it to one bounded investigation before reassessing. Count dependent detours against the parent. Never chain speculative prerequisites to avoid deferral. |
| New evidence is available | Compare it to the recorded reopening condition. Reopen only by a superseding decision linking the new evidence, the now-decisive test, its distinguishable outcomes and a fresh limit. Re-rank it against current work. Time, changed wording and completion of another milestone cannot reopen it. |
| No active candidate qualifies | Check independent coverage gaps, partial capabilities and useful prerequisites across the eight profiles. If all useful work is genuinely blocked, checkpoint the missing external input rather than polling deferred work. |

Keep the outstanding capability partial or blocked until its own gates pass. Scope deferrals narrowly so unrelated work on the same game can proceed. If an operation depends on receiver lifetime, implement the necessary lifetime contract before generalizing calls. If a VM failure depends on cancellation semantics, fix scheduling/cancellation first. If an asset loader depends on unresolved ownership, advance the relevant resource lifecycle instead of repeatedly trying new file inputs.

#### Enforce selection at every handoff

Use the same eligibility check at resume, selection, queue restoration, prerequisite completion, PR integration, release closeout and dispatch. Read the current decision, match the parent by meaning and key, and reject a stale or missing decision reference for affected work. When the decision changes during a write, discard the pending selection and select again. Repeated closeout of the same PR or release must be harmless. Keep release bookkeeping separate from work selection. No unconditional return, stack pop, saved prose or default profile may bypass this check.

Use the existing tooling. Test the real selection and write paths offline with temporary state before trusting a change. Where a handoff is manual, record the equivalent check in the checkpoint. Require all of the following.

- A deferred item remains ineligible after restart, aliasing, a successful child, stale queue restore, duplicate closeout and a late result from another worker. Independent work survives.
- A legacy closeout that attempts to restore an obsolete instruction cannot change the selected item or the decision.
- Missing or contradictory evidence blocks only the affected question. An explicit qualifying decision permits fresh prioritization. Unrelated work on the same game remains eligible.
- A failed or interrupted write leaves a recoverable decision. Reconciliation never repeats an external side effect solely to reconstruct the queue.

### 6.3 Prevent Sky2 from becoming the default

All eight game installations are part of the authorized development scope. Locate them through existing configuration and local procedures. Missing knowledge of a path is a discovery task. An actual absent/unreachable installation is an environment blocker to record precisely.

Sky2 may serve as a comparison or control when its mature path is relevant. It must not be the automatic target, the only example, or the only live proof for a shared feature.

For shared work:

- Select an under-covered non-Sky profile early enough to challenge assumptions.
- Cover every affected engine/layout family, then every advertised game/build.
- Explicitly compare differences; do not propagate support from a shared name, RTTI tree, similar layout, or shared adapter code.
- Include the oldest unverified or currently weakest game rows in planning.
- Use all-eight status reporting so missing coverage remains visible.
- When Sky2-only work is chosen, record the exact capability it advances and the route to other profiles.

Balanced evidence matters more than equal hours. A family-specific task may focus on one title. Repeated Sky2-only releases do not satisfy this program's suite-wide completion requirement.

## 7. Pillar completion contracts

These are required outcomes. Reuse existing implementations that meet them. The agent may choose a different internal architecture, exposed name, or interface when it preserves the capability, explains the choice, and passes the contract.

### P01 — Installed Lua and native mod platform

Provide a documented installed distribution that identifies the game/build, reports capabilities, loads Lua and native/hybrid mods, resolves declared dependencies and ordering, and exposes coherent lifecycle, logging, errors, configuration, and mod-owned storage.

Define start/update/stop, enable/disable, reload, failed replacement, and removal. Reload must release owned timers, hooks, subscriptions, jobs, input registrations, and UI resources according to the declared contract. Distinguish preserving the prior working mod from rolling back game side effects: do not promise transactional rollback unless implemented.

Expose mod-to-mod messaging or versioned service interfaces without leaking another mod's lifetime. Preserve schema/version compatibility and explicit absence. Persistence must support the sample workflows, validate paths and data, survive interrupted writes as promised, and distinguish mod-global settings from save-specific state.

**Acceptance:** From an installed package and published instructions, build/run one Lua mod and one native or hybrid mod on every supported profile. Run two mods together, reload one, exercise an intentional load failure, verify the other still works, disable both, and verify cleanup. Compile the native example against the installed SDK. Confirm a bad mod produces actionable diagnostics. The examples must not depend on Sky2 assets or a source checkout.

### P02 — Class, object, and relationship discovery

Supply systematic discovery of supported types/classes, inheritance, names/identities, live instances, roots, and relationships. Cover the relevant gameplay, scene, controller/component, UI, inventory/progression, and resource roles available in each title, with a documented supported inventory.

Provide bounded enumeration, filtering, pagination, ambiguity reporting, and reproducible locators. Differentiate class metadata from instances, loaded from unloaded objects, copied records from retained handles, and observed names/slots from durable identity. Expose unsupported or unknown metadata honestly.

Provide arrival/departure or change observation with accurate semantics: polling observations may be useful, but must not be called complete constructor/destructor interception.

**Acceptance:** Starting from the documented discovery interface, without private object addresses, undocumented Scene paths, or unpublished per-title lookup data, a public example finds meaningful objects, follows relationships, filters inherited classes, handles duplicates, exports a manifest, and reacquires objects after scene/save transitions. Documented query names and metadata obtained through the public discovery API are allowed. A missing query and expired locator return defined results. Demonstrate structurally different object roles, not only the player Actor.

A copied Scene/Actor browser may be established as an early subset. The wider discovery pillar stays partial until the supported non-Actor roles and lifecycle requirements are covered.

### P03 — Receiver lifetime, handles, and ownership

For each exposed operation, define what keeps its receiver, returned reference, backing container, and descriptors valid, on which thread, and for how long. Use copied values, scoped borrows, re-resolution, generation/epoch handles, engine ownership, or another justified mechanism suited to that operation.

Do not treat readable memory, class-name equality, an idle worker, a joined thread, or an unchanged address as proof of identity or lifetime. Account for teardown, replacement, address reuse, scene changes, mod reload, nested calls, and queued operations.

Support safe reacquisition and explicit stale/unavailable results. Prevent a delayed request from acting on a different object that happens to occupy the same address. For owned resources, state creation, registration, transfer, release, and failure cleanup rules. Document whether reclamation occurs immediately, at a game-owned boundary, or on restart.

**Acceptance:** Use targeted controlled tests for stale generations and address reuse plus natural transition/reload tests on each relevant implementation. Prove each operation either executes within its validated lifetime or refuses before dereferencing invalid state. Exercise cancellation and exception paths.

Universal lifetime proof is not a prerequisite for independent copied-value APIs or offline tools. Each operation that uses retained or borrowed native state does require its own sufficient lifetime contract. Returning owned copies removes post-return reference lifetime requirements; the traversal and copy itself still need an operation-specific validity, thread, and concurrent-teardown contract. Repeated matching reads do not establish that contract.

### P04 — Typed reads, watches, properties, and mutation

Expose a coherent type model covering the supported scalar, integer, floating-point, enum/flags, string/name, reference, struct/vector/quaternion, and container kinds. State units, coordinate conventions, numeric precision, nullability, ownership, mutability, and bounds.

Provide discoverable schemas and inherited members. Explicitly inventory applicable sequences/arrays, dictionaries/maps, sets, and named data-table/record operations in the pinned comparator crosswalk. Cover their supported read, write, lookup, iteration, insertion, removal, clearing, and function-parameter/result conversions; sample mods must not narrow away a required category. Inspect nested structures. Handle empty collections, invalid indices/keys, growth/reallocation, and iteration invalidation. Unknown members remain opaque or unavailable.

Keep read/watch establishment separate from write establishment. Watches must identify baseline, change, unavailable/interrupted, and resumed states; define sampling, loss/coalescing, owner cleanup, and whether multi-field values are atomic. Never claim event completeness for sampled observations.

Writes must use validated setters or an independently justified mutation pathway, preserve game invariants, expose valid states and failure, and refresh derived state when required. Generic container edits require ownership/allocation rules; a raw memory patch does not establish that API.

**Acceptance:** Compare representative live reads with an independent oracle; observe a natural state change; exercise nested/empty/non-empty data and unavailable cases. For writes, produce the intended game effect, verify it independently, restore the test state where applicable, and test invalid type/range/receiver requests. Preserve unrelated fields. Cover every advertised type operation with meaningful tests, using shared fixtures where appropriate and real title examples for each implementation family.

### P05 — Declared native and gameplay invocation

Make verified functions/methods/actions discoverable and callable through stable public interfaces. Record calling convention, parameter types, directions, defaults where real, return values, receiver rules, owning thread, valid game states, and error behavior.

Support the callable categories needed for ordinary mods: useful queries, state-changing actions, resource/item or progression operations, object/resource helpers, and applicable game-script/event entry points. Handle supported out/ref values and structured results. Keep value-only native math calls distinct from receiver-bound gameplay actions.

A registered set of vetted calls is useful. Full pillar establishment additionally requires a systematic extensible registration/binding mechanism, usable metadata, applicable static/global and instance call coverage, and sufficient per-title coverage for the benchmark mods. It does not require arbitrary calls to unknown addresses.

**Acceptance:** An independent mod author discovers and calls a meaningful action without private offsets. Verify its effect and return behavior. Exercise bad arguments, missing receiver, invalid state, nested/reentrant contexts, and failure cleanup. For asynchronous work, distinguish accepted, running, completed, failed, cancelled, and indeterminate states.

### P06 — Hooks, game events, and controlled interception

Provide discoverable pre/post or equivalent hooks for the supported function/event families, with reliable parameter/result representation and clear limits on argument or return replacement. Support registration, ordered coexistence where promised, unregistration, reload cleanup, error handling, reentrancy, and foreign-thread behavior.

Cover enough lifecycle, scene/player, gameplay/resource, inventory/progression, UI/input, and game-script events for general mod authoring. Title-native equivalents are acceptable. Record events that are sampled, filtered, suppressed, or lossy. Source/target/ability identifiers must be verified before being advertised as attribution.

Inventory applicable delegate/event-binding inspection, add/remove/clear, and broadcast/dispatch operations separately from function hooks. Map them to game-native equivalents where present; a mod-only message bus does not automatically satisfy engine-event binding. A genuinely missing counterpart needs the crosswalk's specific rationale.

Observation and interception are separate capabilities. A resource observer that preserves original behavior can be established without supporting replacement; advertise that boundary. A limited hook catalog must not be called arbitrary-native interception.

**Acceptance:** Trigger positive natural events, independently verify their identity/parameters and order, register two subscribers, remove one, reload the owner, and prove no duplicate or stale callback persists. For replacement support, show the intended changed behavior and unchanged behavior when disabled. Exercise reentrant/error paths. Zero events, an empty enemy list, or an idle battle flag is not positive acceptance.

### P07 — Thread dispatch, scheduling, and cancellable work

Expose owner/game-thread execution and the supported delayed, repeating, frame-based, and retriggerable work patterns needed by the comparator and real mods. Make cancellation, pause/resume, completion, queue bounds, and reload ownership explicit. A wrapper may implement equivalent behavior; native API names are not required.

Distinguish engine delta, wall time, simulation time, paused time, and frame counts. Do not derive FPS or universal timing guarantees from a convenient update counter.

Jobs that hold or reacquire native context must use P03. Cancellation must prevent future use of released state, with a defined rule for a callback already executing. Do not leave orphan workers or callbacks after a failed reload.

**Acceptance:** Schedule from relevant thread contexts, verify actual callback thread independently, exercise delay/retrigger/repeat/frame semantics, cancel pending work, pause/resume where supported, reload its owner, and cross a relevant scene transition. Measure any claimed timing bounds. Demonstrate bounded cleanup of running work.

### P08 — Lua debugging and iteration

Provide a usable Lua debugging workflow: source breakpoint creation/removal/enabling and hit counts, stepping into/over/out of calls, continuation, call-stack navigation, local/upvalue/global inspection, interactive evaluation with command history, source access/editing, loaded-module visibility, and individual mod controls. Enumerate mod creation, start, restart, disable, and removal across P01/P08/P09 so each has an owner and acceptance test.

This is Lua debugging. Native C++ source debugging and a complete original Falcom VM debugger are separate capabilities unless specifically implemented.

Define pause behavior: which Lua state is stopped, what happens to game-thread callbacks, how the UI remains responsive, and how reload/stop exits a paused state. Errors must include useful source/stack information. Edits must use the declared reload semantics.

**Acceptance:** An unfamiliar agent debugs a nested sample function, inspects a changed value, evaluates an expression, steps through control flow, continues, edits/reloads one mod, and repeats without restarting unrelated mods. Exercise an error and a breakpoint during teardown/reload. A visible debugger tab or REPL alone does not establish the pillar.

### P09 — Live inspector, console, input, and mod UI

Expose a practical public inspector: object/type search, relationship navigation, property schemas, supported value views, watches, controlled edits, callable discovery/invocation, selection export, and clear stale/unsupported/error states.

Provide console/command dispatch, configurable foreground input bindings, and useful mod UI panels or controls. Input ownership, focus behavior, conflicts, and unload cleanup must be explicit. A short text overlay is a valid subset, not a full mod UI framework.

The UI may be external, in-game, or a coherent combination. Its API/data model must agree with Lua/native tools; avoid a privileged inspector that succeeds only through private offsets unavailable to mods.

**Acceptance:** Using released tools, locate an object, watch a real change, perform a permitted edit, invoke a supported function, export a selection, and survive a scene transition. Build a small interactive configuration/status panel, test input focus and two-mod coexistence, and remove its registrations on unload. Validate applicable rendering/window modes on the supported development setup.

### P10 — Metadata, Lua declarations, and generated native SDKs

Generate machine-readable capabilities/types/functions, useful Lua declarations, and compilable native interfaces from recorded inputs. Include game/build provenance, API/schema versions, supported operation flags, valid states, nullability, thread/lifetime contracts, and unknown regions.

For supported native layouts, explicitly inventory size, alignment, inherited/nested layouts, static arrays, bitfields, leading/inter-member/trailing padding, relevant base-class layout interactions, fields, and container/ABI assumptions. Emit opaque gaps for unknown storage. Do not generate a callable method from an unverified vtable slot or expose a writable typed field without its contract.

Support regeneration and compatibility diffs. Detect when a consumer's metadata or executable build disagrees with the runtime. A stable copied API is a legitimate part of the SDK; metadata-only output must be labeled separately from a native layout SDK.

**Acceptance:** Regenerate deterministically where inputs permit, compile the entire declared supported header set and an independent native mod without manual header fixes, run the mod against the intended installed build, and validate real data/actions. Include compile/runtime assertions for claimed verified layouts and a deliberately mismatched fixture/build rejection. Use independent ABI/layout evidence; constants generated from the same unverified schema are not independent proof. Verify Lua declarations and inspector metadata match the actual runtime.

### P11 — Game-native logic, object/resource creation, and content loading

Provide the functional equivalent of packaged native-engine mods using appropriate Falcom scripts, events, resources, and creation pathways. A clear alternative authoring format is acceptable; recovering the original source language is not inherently required.

For executable logic, cover registration/lookup, naming conflicts, parameters/returns, supported variables, execution context, asynchronous waits/actions, cancellation, unload, and diagnostics. Separate pure private evaluation from execution that performs actual actor/gameplay behavior. Establish mutable variables or by-reference operations only when their scope and descriptor lifetimes are proven.

For objects/resources, support the relevant create/load, register/attach, use/update, detach/release lifecycle through game-owned pathways. State which classes and asset kinds are supported. Correct failure/unavailable behavior is essential. Merely observing construction or allocating memory does not establish creation.

For content packages, define dependencies, load order, conflicts, overlays/overrides, path rules, resource cache behavior, reload/restart requirements, and removal. File-open overlays must not imply cache invalidation or successful engine loading.

**Acceptance:** Author a minimal package through public tools, load it, execute a meaningful game-side behavior, use a supported created object/resource, change/reload where promised, remove it, and verify cleanup across the relevant transition. Test conflicting packages, malformed content, missing dependencies, failed creation, cancellation, and an unloaded owner. Cover each advertised format/path on each applicable game.

A restart-required workflow can satisfy a loading use case when it is documented and functional. It does not count as hot reload.

### P12 — Asset, schema, object, and scene tooling

Provide applicable inventory, extraction, decoding, structured editing, validation, and export workflows for the resource families needed by the parity crosswalk and public examples. Use the existing peer/tool registry and license/pin process before rebuilding external tooling.

Preserve unresolved fields and unsupported chunks when round trips promise that behavior. State exact format/version coverage. Distinguish decoded geometry from complete models, static poses from animation, individual clips from blending, and exported placement from complete rendering.

Scene/object export must capture supported loaded hierarchy, transforms, relevant metadata, and asset references with clear omissions and coordinate conventions. Provide a documented consuming workflow using suitable open tooling or an independent reader. Tool usability and reference integrity matter more than an impressive screenshot.

**Acceptance:** Test representative real inputs from every claimed profile/format, malformed/truncated inputs, and declared round trips. Compare exports against independently known source/runtime facts. Open the output through the documented consumer; verify hierarchy, placement, and references. Where the capability claims in-game edited content, load and exercise that edit through P11. Offline success alone establishes only the offline tool.

### P13 — Practical mod authoring and gameplay primitives

Expose the title-appropriate player/controller, inventory/item, progression/location, scene/state, event, UI, and persistence operations needed by ordinary mods. Recover reusable primitives in FDKss; keep game-specific consumer logic in examples or consumer repositories.

Provide templates, minimal examples, searchable API documentation, errors, capability checks, and a clear supported workflow from install to working mod.

**Acceptance:** An agent unfamiliar with internals uses only the released package, SDK, examples, and public documentation to build three distinct mods on each profile:

1. A quality-of-life or interactive UI/configuration mod.
2. An event-driven gameplay adjustment.
3. A local randomizer/Archipelago-style primitive demonstration as specified in Section 14.

No private offsets, unpublished bootstrap scripts, manual generated-header patches, or new reverse engineering are allowed inside this authoring test. Any needed intervention becomes a toolkit/documentation defect, then the benchmark is rerun.

Measure elapsed authoring effort and friction. Roughly three hours for a modest mod is a useful usability target, not a guarantee for a full multiworld integration or arbitrary design. Passing the workflow without engine research is mandatory.

### P14 — Compatibility, distribution, maintenance, and reliability

Maintain exact supported executable/build identities and refusal for unverified contracts. A shared family profile may reuse code, but every claimed build needs its own validation. Provide a documented process for assessing an updated executable, collecting evidence, updating profiles, and regenerating SDKs.

Ship reproducible project-owned artifacts, installation/uninstallation guidance, troubleshooting, version/API compatibility notes, and a machine-readable support report. Preserve unrelated mods and saves. Distinguish installation failures, unsupported builds, unavailable game states, and feature defects.

Define reasonable performance/memory/queue budgets before acceptance for active features. Compare representative workloads with a matched baseline and record hardware/state. Investigate material regressions; do not move thresholds after a failed run merely to pass.

**Acceptance:** Clean install, update, rollback to a prior compatible package, disable/uninstall, and fresh-process operation work as documented. Test unknown/mismatched build handling, packaging completeness, example compilation, relevant stress/longer-run cleanup, and published artifact integrity. Verify all advertised game rows and preserve a reproducible evidence summary.

## 8. Milestone program and release opportunities

The IDs below provide durable references. They do not prescribe version numbers or require a waterfall. Split each milestone into meaningful operation/game slices when that helps shipping. Record remaining slices under the same parent milestone.

The first four feature candidates are grounded in existing work: installed mod authoring, portable copied discovery, typed inspection/watches, and useful bounded native/resource operations. Confirm their current gaps rather than assuming they need a rewrite.

### 8.1 Dependency map

| Milestone | Main outcome | Prerequisites and useful parallel work |
|---|---|---|
| M00 | Baseline, durable state, and publication workflow | Reuse current repository guidance and runners. Do only the bootstrap needed for execution. |
| M01 | Installed cross-game mod platform | Existing core lifecycle and packaging; close rather than rebuild. |
| M02 | Portable copied Scene/Actor discovery | Existing safe query contracts and basic tooling; does not wait for universal retained ownership. |
| M03 | Typed inspection and watches | Declared schemas, copied reads, M02 where discovery is needed. |
| M04 | General object binding and lifetime foundations | Operation-specific research; may preempt M02/M03 when their contracts require it. |
| M05 | Useful validated writes and native gameplay calls | Relevant P03 lifetimes, typed marshalling, accepted game states. |
| M06 | Hooks, semantic events, and scheduler completion | Relevant receiver/event contracts; P07 can proceed in parallel. |
| M07 | Rich metadata and verified generated SDKs | Grow alongside M02–M06; finish against their accepted contracts. |
| M08 | Full inspector, command, input, and UI workflow | Read-only parts can ship early; editing/calling requires M05/M06. |
| M09 | Lua debugger and iteration tools | Mod-state/lifecycle foundation; largely independent of gameplay breadth. |
| M10 | Contextual gameplay logic and script execution | Required calls, lifetime, event, scheduling, and cancellation contracts. |
| M11 | Owned objects/resources and native content loading | Relevant creation/destruction/registration and resource pathways. |
| M12 | Asset/schema/scene authoring and export | Offline work can proceed early; in-game claims depend on M11. |
| M13 | Independent practical mod-authoring acceptance | Start examples early; final coverage uses the relevant completed pillars. |
| M14 | Suite-wide compatibility, packaging, and reliability closure | Continuous throughout; final integrated release validation. |
| M15 | Final parity audit and published completion release | All mandatory crosswalk and per-game contracts established. |

A dependency only blocks the operations that need it. For example, unresolved Proud Nordics worker ownership must not prevent an unrelated offline format release, and a difficult Daybreak lifetime question must not force every task back to Sky2.

### M00 — Reconcile once and make releases executable

**Outcome:** The agent knows what is already proven, where the next closure lies, and how to publish it reproducibly.

Resolve the current FDKss source/release and the pinned comparator. Import valid existing evidence. Reconcile stale summary statements with specific operation contracts. Identify actual game builds, existing routes, tools, private evidence locations, and availability.

Create the compact state index, capability ledger, initial crosswalk, and first milestone plan. Add the minimum AGENTS/ROADMAP pointers. Inventory the current release workflow: the reviewed source-preview workflow builds/tests/installs and does not publish releases. Extend or add a focused publication path with exact-commit inputs, gate-manifest verification, artifact hashes, and resumable state. [F9]

**Exit:** The next concrete implementation/validation task is underway, release preparation can be rehearsed without publishing an empty milestone, and no existing accepted capability has been downgraded merely because it was not re-read.

Do not treat the planning documents alone as a major parity release. Do not require an elaborate dashboard or scheduler before doing feature work.

### M01 — Finish the installed cross-game mod-author platform

**Outcome:** A user can create and run useful baseline Lua/native mods from a release package across the eight profiles.

Close the remaining P01 installation, lifecycle, dependency, configuration, persistence, diagnostics, SDK consumption, and coexistence gaps. Reuse RuntimeDiagnostics, NativeClock, existing SDK packages, and current lifecycle scenarios where valid. Add only the missing representative examples and checks.

**Exit:** Clean installed-package Lua and native/hybrid author workflows pass; failed reload and owner cleanup are proven; source-free consumers work as advertised; capability reports accurately expose unavailable gameplay APIs.

**Release claim:** “Installed Lua/native mod platform established” for the proven game/build rows and declared scope. Explicitly preserve remaining platform and advanced gameplay gaps. If already established in current evidence, recognize it and move directly to the next closure.

If dependency management or expanded persistence needs substantial new work, first ship an honestly scoped installed-platform slice using existing accepted contracts. Keep the enhancements as explicit unfinished P01 rows. They must not block unrelated discovery, inspection, or existing-operation closures.

### M02 — Complete portable copied discovery

**Outcome:** All eight games have a usable documented Scene/Actor discovery and browsing path.

Start from existing Scene-path, class, name, inheritance, bounded query, spatial, and exact-slot copy APIs. Eliminate undocumented preparation and schema discrepancies. Use the same metadata in the browser, Lua declarations, native SDK, and command tools.

**Exit:** Discover without hardcoded Sky2 locators; filter, page, distinguish duplicates, select, inspect, export, and repeat after meaningful scene/reload transitions. Complete independent live validation for every advertised profile.

**Release claim:** “Portable Scene/Actor discovery established” at the exact supported boundary. Do not call it complete dynamic reflection or persistent universal object identity. Carry broader P02 discovery roles into M04/M07 and the practical workflows.

### M03 — Establish typed reads, schema-driven inspection, and watches

**Outcome:** Mod authors can discover, inspect, and watch the supported state through one coherent public model.

Finish the existing copied schemas, selected-character resources, units, float/integer semantics, uncertainty/error states, and observer cleanup. Cover each profile's real resource/state meanings; do not manufacture missing fields to force a uniform model.

**Exit:** Public schema discovery, independent positive reads, natural observed changes, unavailable/recovery states, reload cancellation, and installed inspector/SDK agreement pass. Read-only values are clearly read-only. Known non-atomic snapshots are labeled.

**Release claim:** Name the established read/watch packs and their games. Writes remain separately gated. A coherent player-state plus scene-watch workflow is preferable to a release containing one more isolated getter.

### M04 — Close the native lifetime and general-object prerequisites

**Outcome:** A reusable object-binding/lifetime foundation unlocks richer discovery, calls, writes, hooks, and creation.

Choose the contracts blocking the most valuable operations. Extend beyond Scene Actors to the required controller/component, resource, inventory/progression, and UI roles. Use correct per-family mechanisms instead of importing Sky assumptions.

**Exit:** The relevant P03 contracts and P02 role coverage pass for declared families/profiles; stale/reused/replaced receivers refuse or reacquire correctly; downstream operations can use the public binding mechanism.

**Release claim:** Ship useful new handle/binding/discovery capabilities when they are independently consumable. Pure research may be valuable without constituting a public capability release. Record which downstream milestones it unblocks.

### M05 — Complete useful writes and native action packs

**Outcome:** Mods can perform meaningful, validated gameplay changes through public APIs.

First audit existing bounded operations: selected resources, vector/quaternion value calls, and already implemented conditional edits. Preserve accepted work, including operation-specific non-Sky exceptions. Close live/installed gaps before adding many new functions.

Then generalize the registration/marshalling mechanism and add the operations needed by the authoring benchmarks: game-state-safe actions, item/reward or progression equivalents, and relevant object/resource helpers.

**Exit:** Each advertised operation passes its positive effect, independent verification, argument/state refusal, lifetime, cleanup, and restoration checks. Per-game semantics are documented. The mechanism supports consumer authoring without new private patches.

**Release claim:** Initially a bounded supported operation pack; general invocation/mutation is established only when the broader P04/P05 contracts and practical coverage pass.

### M06 — Finish hooks, natural events, and scheduling semantics

**Outcome:** Event-driven mods respond to real gameplay and control supported behavior reliably.

Complete existing observers' natural-event evidence, then extend the relevant semantic event families. Add or finish missing delay/frame/retrigger/pause/cancel behavior required by P07. Establish replaceable arguments/results only for phases whose contracts permit it.

**Exit:** Real positive deliveries, independent values, subscriber coexistence, ordering/loss semantics, stop/reload, foreign-thread/reentrant behavior, and cancellation pass. Verify actual battle/scene/progression transitions when those events are claimed.

**Release claim:** Identify observation, interception, event attribution, and scheduling separately. A complete combat logger is not required to establish reusable event APIs.

### M07 — Finish the metadata and generated SDK experience

**Outcome:** The supported engine surface is discoverable and usable through reliable generated artifacts.

Expand the existing copied SDK and metadata tooling as accepted contracts grow. Close typed member, callable, inheritance, container, unknown-region, provenance, and compatibility-diff gaps. Provide verified native layouts for the supported types required by the parity crosswalk.

**Exit:** Independent native/Lua samples build and run without hand-fixed output; layout assertions and mismatch refusal pass; metadata agrees with runtime and inspector; regeneration is reproducible from recorded inputs.

**Release claim:** Distinguish copied API SDK, metadata-only inventory, and native layout/call SDK. Do not label all three “complete SDK” based on one successful dump.

### M08 — Complete the public live inspector and mod controls

**Outcome:** Exploration, controlled editing, calling, watching, and basic mod UI are available through released tools.

Improve the existing inspector and overlay rather than introducing a parallel private tool. Share schemas and capability checks with the SDK. Add missing editor controls, commands, relationship navigation, useful mod panel APIs, and focus/input behavior.

**Exit:** The P09 workflow succeeds using only installed public interfaces across applicable profiles, including transitions, error states, two-mod coexistence, and cleanup.

**Release claim:** Name full inspector/UI capabilities only after their actual interactive workflow works. Read-only browser or text-overlay releases remain valid subsets.

### M09 — Deliver Lua debugging parity

**Outcome:** A mod author can diagnose and iterate on Lua code using real debugging controls.

Reuse existing VM state/lifecycle infrastructure. Implement or integrate a maintained debugger architecture, and address thread/pause/reload interaction before declaring it usable. Use suitable existing tools if they satisfy the required workflow and licensing; implementation from scratch is not a requirement.

**Exit:** The full P08 debugging exercise passes on the installed package. Test multiple mod states and paused-stop/reload behavior. Include an unfamiliar-author usability check.

**Release claim:** Lua debugger established; distinguish any unimplemented native or game-VM debugging extensions.

### M10 — Establish contextual game-side logic execution

**Outcome:** Mod logic can perform supported actor/game actions, waits, events, and clean cancellation in the correct context.

Advance beyond private pure previews and result polling. Integrate the verified Falcom script/VM registry and execution pathways where appropriate, or provide an engine-integrated equivalent that passes the same meaningful action/wait/lifecycle workflow. Do not make complete original-language reconstruction a prerequisite when a documented supported authoring route achieves the task.

Resolve the relevant descriptor, variable, parameter, owner, and cancellation lifetimes. Expose execution status and actionable errors. Keep game-specific logic outside generic host internals.

**Exit:** A public sample executes meaningful game-side behavior, crosses an actual asynchronous boundary, returns/records results, handles missing owner/context, cancels safely, and unloads without stale work. Registration conflicts and unsupported variable/ref behavior are explicit.

**Release claim:** State exactly which contexts, script kinds, operations, and games are established. Pure arithmetic evaluation does not establish contextual execution.

### M11 — Complete native content and object/resource lifecycle

**Outcome:** Authors can load and use supported custom/modified content and instantiate relevant engine objects through valid ownership pathways.

Build on existing overlays and native resource investigation. Implement the missing create/register/attach/use/detach/release operations for coherent mod use cases. Establish loader/cache behavior and error cleanup. Add package dependency/conflict management where missing.

**Exit:** The complete P11 package and lifecycle tests pass per advertised game/format/class. Actual native consumption must be demonstrated. Corrupt content and failed construction leave the environment recoverable.

**Release claim:** A precise content pack or class/resource family may ship before all creation pathways are complete. Overlay support alone is not a native asset-loader promotion.

### M12 — Finish useful asset, schema, and scene workflows

**Outcome:** Authors can inspect, edit, export, and consume supported game data without a collection of undocumented research scripts.

Prioritize partially working archive/table/model/scene workflows with clear consumers. Reuse reviewed peer tooling, preserve version pins, and add adapters or validation only where needed. Keep unsupported format components explicit.

**Exit:** The relevant P12 corpus, malformed-input, preservation/round-trip, independent-export, and consumer-opening tests pass. In-game use is separately accepted when advertised.

**Release claim:** Release coherent offline tools independently if a runtime loader remains blocked. Do not hold them for pixel-perfect rendering, or advertise rendering fidelity from geometry-only output.

### M13 — Prove ordinary mod authoring on all eight games

**Outcome:** FDKss supports practical mod creation without another reverse-engineering project.

Run the three independent-author tasks in P13 using a released candidate. Rotate the initial development/reference title; use non-Sky profiles early. Run the local progression/item prototype from Section 14 on every profile using title-appropriate semantics.

**Exit:** Every required profile passes the public-API-only tasks. Missing primitive, SDK, documentation, or installation steps become prioritized defects in their owning milestones, then are retested. Record authoring effort and remaining friction.

**Release claim:** Publish public examples/templates with the toolkit changes that made them possible. The benchmark validates the platform; it does not absorb the full combat logger or Archipelago product into FDKss.

### M14 — Close cross-game reliability and distribution gaps

**Outcome:** The combined feature set is installable, compatible, maintainable, and reproducibly tested.

Audit shared changes, oldest evidence, game-specific fallbacks, package composition, dependency versions, API compatibility, unknown-build refusal, relevant resource/performance trends, and required transitions. Address contradictions between code, generated schemas, docs, and release notes.

**Exit:** P14 and the final release gates pass for the current declared matrix. A required skipped or inaccessible test stays blocked. No unsupported row is silently removed to obtain a green summary.

**Release claim:** Normal maintenance or compatibility releases are appropriate when they contain a real user-visible improvement or repair. Do not wait for M15 to ship a regression fix.

### M15 — Audit, release, and complete the one goal

**Outcome:** The pinned functional parity objective is proven and published.

Have an agent that did not implement the active changes review the comparator crosswalk, capability ledger, representative evidence, package, documentation, and independent-author results. Resolve material gaps. The review is an engineering check, not an invented human approval requirement.

**Exit:** Every requirement in Section 13 passes; the actual GitHub release, tags, assets, notes, checksums, and documentation are verified; the final state records the evidence and remaining optional extensions.

**Release claim:** Functional UE4SS 4.0 parity for the explicitly listed games/builds and supported contracts. Do not imply universal compatibility, total engine reconstruction, or equivalence to later UE4SS releases.

## 9. Testing and evidence strategy

### 9.1 Reuse the existing machinery

Use the current documented commands and schemas. At the reviewed baseline the reusable tools include:

~~~text
tools/run_game_tests.py
tools/run_game_matrix.py
tools/game_test_coverage.py
tools/game_test_inputs.py
tools/prepare_passive_game_tests.py
tools/passive_game_tests.py
tools/live_actor_query.py
tools/game_state_trace.py
tools/memory_state_trace.py
tools/memory_state_batch.py
~~~

Confirm current help and local instructions before execution. Do not copy these names into a new private launcher with slightly different cleanup behavior.

The existing matrix can plan trials, repeat fresh processes, checkpoint results, preserve failures, and halt further launches on unresolved cleanup. Use its documented STOP mechanism between cleaned trials. Existing passive/read-only routes have different claims from owned launch/lifecycle routes. Preserve that distinction. [F6–F8]

Protect original saves and unrelated mods. Use isolated copied test saves and task-owned outputs. Pin fresh PID/creation identity, executable/module hashes, and the actual loaded toolkit/mod. Never overwrite a loaded DLL. Agent termination does not prove Lua stop, detach, game exit, or save restoration.

### 9.2 Testing layers

| Layer | What it establishes | What it does not establish |
|---|---|---|
| Synthetic/unit/contract | Schema behavior, algorithms, state machines, error paths, controlled invariants | Correct offsets or behavior in a real game by itself |
| Private original-code/corpus | Pinned ABI/layout/format facts and real-input handling | Successful live execution or ownership by itself |
| Natural live | Actual behavior on a specific process/build/state | Other games, other states, or every execution path |
| Independent comparison | Agreement with an oracle appropriate to the contract | Untested fields or unsupported attribution |
| Installed-package | Released artifacts, dependencies, examples, and docs work together | A feature not actually exercised |
| Transition/stress/cleanup | Defined lifecycle and workload boundaries | Unlimited uptime or all possible states |
| Saved-receipt audit | Integrity and meaning of recorded evidence | A new live trial |

Use the cheapest layer that answers the current question, then reach the layers required by the claim. Add meaningful tests for real failure modes. Avoid tests that merely repeat the implementation, giant unrelated suites on every edit, or hundreds of redundant live launches.

### 9.3 Scope the regression work

During development, run affected checks and focused experiments. At a release candidate, run the clean documented Release configure/build/test/install flow and required public regression suite.

For shared runtime or adapter-infrastructure changes, run all-eight core/lifecycle smoke coverage and deeper tests for affected features. For a title-specific change, run that title's relevant capability/transition checks and shared compatibility checks justified by the dependency impact. For an offline-only or documentation change, reuse valid runtime evidence when its contracts and artifacts are unaffected.

For a newly established live capability pack, require at least two independent fresh-process passes on each advertised game/build, including the relevant transition/reload/cleanup scenarios. These may be efficient batched scenarios. Do not rerun every historical experiment or every getter separately.

Keep failed attempts and diagnosed fixes. A fresh corrected pass does not erase a failed trial. A required test skipped due to unavailable environment remains an unmet gate.

### 9.4 Freeze expectations before validation

Calibrate fixture state and independent expectations separately from the candidate being tested. Record hashes and route/state requirements. Do not alter an expected value, tolerance, comparison projection, or readiness predicate after a failure merely to obtain a pass.

A better comparison method is allowed when the old one is invalid. Explain the defect, preserve the old result, define the new claim accurately, and run new trials. For example, a selected-row comparison may be valid when unrelated objects are moving, but it is not full-snapshot agreement.

Treat “not present,” “not ready,” “zero,” “stale,” “unsupported,” “interrupted,” and “failed” as different outcomes. Idle values and missing controllers must not masquerade as gameplay readiness or successful hooks.

### 9.5 Development storage and retention

Keep development storage bounded through its lifecycle. Separate this from game restoration, process cleanup and release integrity. Those gates still apply independently. Use the installed maintenance workflow after inspecting its actual code, roots, dry run and receipts. Extend it in place if it misses the rules below. Do not infer execution from installation. Keep private paths and inventories outside published artifacts and Git.

#### Measure the same scope

At recovery establish a baseline across the known project-owned cache, temporary test outputs, staging, builds and worktree outputs. Record the owning checkout, roots, timestamp, free space by volume, counts and bytes. Resolve overlapping roots once. Report logical bytes and allocated bytes separately when supported, with consistent GiB units. Count shared file identities once for space accounting where possible. Label estimates and unknowns. Show cache alone and project-wide totals separately. Compare like scopes and report newly visible or newly inaccessible paths separately.

Group by producer, run or PR, purpose, age, extension and retention reason. Show the largest directories and PNG-producing runs first, plus bytes in each category. Verify the denominator before stating a percentage. For inaccessible entries, keep the private path, exact operation, error code/message, last success and a specific retry condition. Distinguish a link deliberately skipped from an access denial, missing path, lock or enumeration failure only when supported by the observed result. Unknown bytes stay unknown. Skip affected subtrees. Never force access or change permissions for a cleanup.

#### Classify by ownership and evidence

| Class | Policy |
|---|---|
| Protected | Preserve user files, dirty or untracked work of uncertain origin, Git data, installations, games, saves and backups, unrelated mods, active or interrupted jobs, rollback material, unpublished artifacts, required private inputs, sole copies, and anything linked by retained evidence or necessary to reproduce or audit it. Include local scripts, checkpoints, decisions, receipts and their dependencies. |
| Required evidence | Preserve complete private matrix trees required by the test guides, including snapshots, stages, generation probes and referenced captures. A hash, contact sheet or summary cannot replace required files. Preserve unresolved failures and their necessary context. Never prune inside a protected tree. |
| Temporary retention | Name the consumer, exact reason, size and release condition for each retained group. Recheck when that event occurs. A generic “under review” must lead to a bounded reference check and a specific result or named uncertainty at the next handoff. An expired hold prompts review only. |
| Disposable | Only positively identified, project-generated, closed and unreferenced scratch within approved project-owned output roots. Examples include superseded build intermediates, spent staging copies after verification and optional captures whose consumers have finished. Verify reproducibility or redundancy as appropriate, ownership, and the absence of evidence and recovery needs. Ignored status, age, extension, size and duplicate content alone grant no authority. |
| Unknown | Preserve and record exactly what prevents classification and which change would resolve it. If the evidence index is incomplete, hold any outputs it could reference. Continue independently safe work. |

**Capture at the source.** For optional images, prefer a bounded rolling buffer or change-triggered capture. Keep necessary before/after frames, transitions, failures and distinct diagnostic states. Set a per-run byte or frame limit for optional captures before launch and report truncation. Stop optional recording at that limit. Preserve required evidence at full fidelity. If required capture cannot fit, defer that run before starting and switch to useful lower-storage work. Avoid saving identical idle frames repeatedly. Identify which producer needs changing when storage grows after each pass.

#### When to run

- Before switching branches, checking out a PR or retiring a worktree, reconcile ownership and pending jobs, save recovery state, and sweep only the exiting task's eligible outputs. Use Git's worktree checks. Never force-remove a worktree. Preserve dirty, locked, shared and unresolved lanes.
- At task end, after push, after merge and following release verification, process only newly eligible groups. A push alone never proves merge, package integrity or rollback readiness. Keep pending CI and release inputs pinned until their consumers finish. At pause or resume reconcile incomplete cleanup. Coalesce duplicate triggers using the worktree, job and commit or release identity.
- Reuse incremental inventories between checkpoints. At each release reconcile the full scoped totals. If comparable retained size grows across two releases or a large category remains unexplained across two handoffs, spend one bounded review on the largest producer and adjust its output policy when safe. Record the resulting change or specific constraint. No repeated scan without a changed input. Never delete to reach an arbitrary quota.

#### Safe execution and verification

1. Build a private dry-run manifest from the retention rules and current references. Include root, file identity, size, modification time, owning run, eligibility reason and excluded groups. Require positive ownership. Serialize against concurrent writers. Exclude links, junctions, reparse points, unexpected volume crossings, shared hard links and path escapes. Avoid wildcard tree deletion, broad Git cleaning and shared caches.
2. Apply only the proven disposable subset under the standing cleanup request. Revalidate containment, identity, references and inactive ownership immediately before removal. Skip changed, ambiguous or locked entries. If reliable checks are unavailable, leave those items in place. Journal progress and recover by checking actual state. A failed delete is never a saving.
3. Rescan the same scope. Verify relevant saved-evidence and rollback checks still pass. Halt suspect cleanup if an audit regresses. Record before and after, verified removed files and bytes, newly generated bytes where known, net change, free-space change, retained bytes by reason, unknowns and the next release condition. Distinguish gross deletions from net change and physical space reclaimed. If scope or concurrent writes obscure attribution, say so.
4. Test revisions on disposable fixtures first. Cover a stale build, optional PNG burst, referenced PNG, complete protected matrix, untracked user file, active output, stale identity, inaccessible folder, link escape, interrupted pass and repeat pass. Verify exact survivors and totals. The unchanged second pass removes nothing. Run a real dry run, then verify the first safe application and report what was actually measured.

Keep one compact private receipt per meaningful sweep or coalesced checkpoint. Retain necessary audit history. Never make completion of an unrelated storage investigation a release gate. Missing required evidence, unresolved game cleanup or an unsafe working environment still blocks the affected operation.

## 10. Release policy: finish, verify, publish, continue

### 10.1 Release states and triggers

Use distinct states:

~~~text
work in progress
→ candidate scope frozen
→ candidate gates passed
→ RC published, if useful
→ established-scope gates passed
→ completed capability release published and verified
→ next milestone
~~~

An RC is appropriate when a coherent, usable candidate passes the candidate gates but some declared establishment evidence remains outstanding. It must say which work is partial and which is already established. An RC is not an escape hatch for failed mandatory safety, corruption, cleanup, packaging, or build checks.

When all establishment gates already pass, publish the completed scoped release directly or promote through the repository's normal RC process. Do not invent a human sign-off, waiting period, or indefinite “soak” requirement. If a measured soak/stress test is necessary for a specific risk, define its duration, workload, and success condition before running it.

Every completed meaningful predeclared capability slice should produce a release at the next verified cut. Closures completed together may share a release. Do not delay a ready capability for speculative unrelated additions or wait for an entire engine family to become perfect.

If a gate fails, fix it or change to a prerequisite that resolves it. If the problem is genuinely independent, keep the failed scope partial and release another complete coherent slice with accurate claims. Do not remove failing advertised behavior from a release quietly.

### 10.2 Candidate gates

Before publishing an RC, require all of the following:

| Gate | Required result |
|---|---|
| Scope | Capability IDs, game/build rows, supported states, remaining gaps, and planned establishment tests are explicit. |
| Source | Intended changes are integrated according to repository policy; the exact candidate commit and version are fixed. |
| Build | Clean documented Release configure/build and required public checks pass for that commit. |
| Specialized checks | Relevant private original-code/corpus and ABI/layout checks pass where required by the operation. |
| Positive behavior | New runtime behavior has meaningful positive live evidence on each game/build the RC says supports it; offline claims have real-input/consumer evidence. |
| Regression | Shared-runtime changes have all-eight core smoke coverage; affected features receive deeper checks. Valid unaffected evidence is linked rather than blindly rerun. |
| Installation | The actual candidate package is installed and its relevant CLI/SDK/examples work from the documented environment. |
| Lifecycle | Required state/refusal/cleanup cases pass; unresolved mutations or cleanup are not accepted. |
| Documentation | Support matrix, limitations, migration notes, commands, and examples describe the candidate accurately. |
| Distribution | Assets contain only intended redistributable material, with versions, dependency notices, and hashes. |
| Recovery | Tag/release/artifact identity and pending publication state are recorded so interruption can be reconciled. |

An RC may omit an unfinished game from the new feature claim while continuing to ship its existing core support. It must list that game as partial/unsupported for that new capability. The overall eight-game obligation remains.

### 10.3 Established-scope release gates

In addition to the candidate gates:

1. Every required acceptance test for every promoted operation/game/build row passes.
2. Newly promoted runtime packs have the required independent fresh-process repeats and relevant transitions, errors, reload, cancellation, and cleanup.
3. Hooks have positive real deliveries; writes have verified effects and appropriate restoration; jobs have completion and cancellation; loaders have actual use and release; exports have a working consumer.
4. Public APIs, generated declarations, examples, inspector behavior, and docs agree.
5. The actual distributable artifacts are tied to the tested source and checked after packaging.
6. No required check is skipped, ambiguous, or silently waived.
7. The release notes distinguish newly established scope, improved partial scope, remaining limitations, and supported builds.
8. The capability ledger and release record point to the evidence and intended version.
9. An independent review checks substantial ABI/lifetime/concurrency or other high-impact changes. Use a separate agent when available; do not impose ceremonial review on trivial changes.
10. Any known release-blocking defect is resolved. Non-blocking limitations remain explicit and do not contradict the promoted contract.

The entire toolkit need not be at parity to ship a completed 0.x capability release. A stable release label means its declared supported contract is accepted; it does not imply all pillars are complete.

### 10.4 Source previews versus binaries

The reviewed release definition treats source publication and binary readiness separately. Preserve that technical distinction. This goal supplies the user's standing authorization to publish project-owned binary packages when the packaging, installation, compatibility, and redistribution gates pass. Update stale “source only” policy wording coherently as readiness is established; do not use an old planning restriction to demand redundant user approval. [F10]

A source-only research/RC release must identify itself as source-only. Do not imply that it is an installable distribution or that the installed-package milestone is complete. Normal completed platform releases should include usable artifacts for their declared audience once that gate is established.

### 10.5 Versioning

Inspect actual tags, releases, and the project's version policy at every cut.

- A meaningful new capability normally warrants the next appropriate minor version.
- A compatible repair to released behavior normally warrants a patch version.
- Breaking API changes need explicit compatibility/migration treatment under the project's policy.
- Use standard explicit prerelease labels for RCs.
- Do not assign release numbers to every milestone in advance.
- If v0.7.x is still the actual starting line, v0.8.0-rc.1 or v0.8.0 may be an appropriate next feature release; this is an example, not a reservation.
- Do not assume 1.0.0 automatically means parity or reserve parity for 1.0.0 without the project's actual version decision.

### 10.6 Publication procedure

Use a maintained script or workflow where practical, with a rehearsed dry-run and explicit failure handling. Use the smallest required publication permissions. A trusted release path must validate the candidate and evidence; an arbitrary untrusted PR must not be able to publish a release by writing “passed” in a file.

Perform these steps:

1. Reconcile remote branch, tags, releases, CI, and current release record. Confirm there is no conflicting version or unfinished prior publication.
2. Select the next unused appropriate version, record the planned publication, and finalize version-bearing files.
3. Commit/push the intended changes, satisfy necessary pre-integration checks and normal branch/PR rules, and integrate through the repository's authorized path. Do not force protections.
4. Resolve and freeze the exact final publication commit after integration/version changes. Record its intended tag, scope, gate manifest, artifact plan, and publication state.
5. Build/package and run or verify all required gates for that exact final commit and its actual distributable bytes before tagging. Earlier candidate evidence is reusable only with an explicit unchanged-dependency/provenance justification and required checks of the final package. A merge, squash, conflict resolution, version change, or other code change invalidates affected evidence.
6. Create the intended immutable tag at the verified commit. Do not tag “whatever main points to now.”
7. Create or update the intended unpublished draft during preparation if needed, attach validated assets, and publish with the correct prerelease/stable status.
8. Read back GitHub state. Verify tag target, release URL/ID, release status, notes, asset names/sizes/hashes or equivalent downloaded integrity checks.
9. Mark publication complete only after that verification. Record first-shipped versions in the capability ledger.
10. Report the release URL, exact improvements, supported game/build scope, and remaining partials. Reconcile post-release storage under §9.5. Apply §6.2 to select fresh eligible work. Proceed immediately. A ledger-only PR, private cleanup or workflow correction by itself does not require a new RC.

Keep the tested code/artifact identity clear if the post-publication ledger is committed afterward. A bookkeeping commit must not retroactively change which source was built or tagged.

If a timeout occurs after creating a tag or release, inspect the remote before retrying. If it already exists with the correct identity, continue from that point. If a version exists with different content, stop that publication path, preserve evidence, and choose a new appropriate version or resolve the conflict under repository policy. Never silently move a published tag or replace published bytes with different content.

If credentials, required reviewers, workflow settings, or a real permission gate block publication, retain the prepared release and exact reason. Continue useful independent work. Report “publication blocked,” not “released.”

## 11. Blockers, interruptions, and the reported access false positive

### 11.1 Classify the situation before acting

| Situation | Required response |
|---|---|
| Implementation defect | Preserve failure, form a discriminating hypothesis, fix and rerun affected checks. |
| Missing technical knowledge | Investigate a bounded question; prefer a prerequisite or higher-information experiment over repeated guesses. |
| Game state or preparation mismatch | Use the existing title-specific route and diagnostics; do not substitute Sky2 or weaken readiness checks. |
| Environment/resource unavailable | Record the actual missing executable/process/tool/access/budget and continue independent feasible work. |
| Uncertain mutation or external action | Reconcile actual state before replay, inverse action, cleanup, or publication. |
| Explicit tool or automatic-review denial | Preserve the exact action and stated reason. Use a materially safer permitted alternative or independent work; do not obtain the denied result indirectly. |
| Opaque host cancellation/interruption | Record only the last completed/pending work and available notice. Do not invent a cause the agent was not told. |
| All useful paths blocked | Leave a complete checkpoint and ask only for the smallest actual user action that unblocks progress. |

The project concerns authorized local analysis and modding of the user's installed games and development data. Describe each investigation accurately: its target, input, operation, and intended modding result. Offline analysis should be described as offline analysis; a live process operation should not be mislabeled as offline.

The user's report of a “Daybreak access” or security-related interruption does not establish its cause. Do not infer missing ownership, missing game access, missing special account access, or a required upgrade from an unexplained cancellation. Check the actual available notice and environment.

No charter can guarantee prevention of a false positive. Official guidance acknowledges that legitimate or unrelated work can trigger safeguards and suggests preserving notices/logs and using /feedback where available. A user may report a suspected false positive through that supported channel. [C6]

Do not repeatedly resubmit a denied action, disguise its purpose, route it through another agent, or change access controls to bypass a denial. A genuinely different permitted offline task or independent milestone may continue. An explicit automatic-review denial and an unexplained host interruption are different cases. [C7]

### 11.2 Recovery after interruption

On resume, the agent must recover from facts:

- Was the source change written, committed, or pushed?
- Is the test process still running, stopped, or unknown?
- Were saves, windows, loaded mods, or pending native requests changed?
- Did a mutation complete before a timeout?
- Was a receipt atomically finalized, partial, or absent?
- Did GitHub already create the tag/release/asset?
- Which evidence is still valid for the current executable and package?
- What is the next permitted useful step?

Use existing cleanup and receipt audits. Preserve unresolved process/save state until it can be safely resolved. A blank final message, cancelled thread, or exhausted budget is not a feature failure or a success; it is a continuity event.

## 12. Visible progress and efficient use of context

Keep progress visible through user-facing session updates, committed concise status, actual evidence, and releases. Do not leave days of active work represented only by “still investigating.”

For each meaningful work block, report:

- Active milestone and why it was selected.
- Capability and game/build rows affected.
- What changed from partial toward established.
- Evidence gained or a blocker eliminated.
- Release gates still outstanding.
- Any dependency/order change and its reason.
- The next eligible action, its parent decision and what it can establish.
- At handoff, the last storage result, net change, largest retained categories and unresolved exclusions. At recovery, include observable native Goal status.

Give concise conversational progress updates at the cadence required by the active host, including its shorter update interval when specified. In addition, write a durable work-block summary after a meaningful result or roughly 30–60 minutes of sustained investigation. State what was learned or why the current approach is being changed. These are active-session responsibilities, not scheduled notifications while the goal is paused.

At a release, report the public URL, version, tested commit, newly established contracts, validated games, known limits, and next milestone.

At a pause/resource boundary, update STATE.md with unfinished changes, symbolic worktree ID, branch/commit, sanitized pending-operation summaries, last accepted evidence, blocked hypotheses, and the next command or experiment. Keep exact machine paths and detailed process/save/window/pending-action state in the linked ignored private checkpoint, as required by Section 5. If the agent cannot checkpoint because of abrupt termination, the resume protocol must reconcile the gap.

Use outcome measures:

- Capability rows promoted with evidence.
- Additional game/build rows accepted.
- Required operations unlocked.
- Independent mod-author tasks passed.
- Completed release gates and actual published versions.
- Regressions fixed and blockers removed.

Test counts, changed lines, elapsed compute, and commits are supporting detail. Do not translate them into a parity percentage. Do not report activity without its result.

Keep the active context small: current state, active plan, relevant contracts, relevant evidence. Retrieve archived details only to answer a concrete question. Do not repeatedly reread every source file, regenerate unchanged inventories, or rewrite the whole charter after each small advance.

## 13. Final completion audit

Mark the single goal complete only when all of the following are true:

1. **Comparator coverage:** The pinned UE4SS v4.0.0 inventory has a complete functional crosswalk. Every required feature has an established FDKss equivalent or a justified genuine non-applicability determination.
2. **Eight-game coverage:** All required operation/game/build rows are established. An inaccessible game, unfinished adapter, or untested natural event is blocked/partial, not not_applicable.
3. **Pillar coverage:** P01–P14 pass their declared contracts, including real discovery, lifetime rules, typed reads/writes, useful invocation/hooks, scheduling, debugger, inspector/UI, SDKs, game-native content/logic, and relevant asset/scene tooling.
4. **Practical usefulness:** The independent-author tests pass on all eight profiles with only the released public surface. No hidden engine research is required to reproduce them.
5. **Integrated validation:** The final package passes the clean build, regression, installed, positive-live/offline, transition, negative/refusal, cleanup, and applicable reliability gates.
6. **Documentation agreement:** The support matrix, generated APIs, examples, release notes, and actual behavior agree. Unknowns are explicit.
7. **Publication:** The final accepted release is published on GitHub and verified, with intended redistributable artifacts, exact source identity, and evidence summary.
8. **Honest limits:** No blocking defects or missing mandatory checks are disguised as limitations. Optional extensions are clearly distinguished.
9. **Handoff:** A concise final report explains how to install/use the toolkit, what parity means, supported builds, evidence, remaining optional work, and the next maintenance process.
10. **No unresolved side effects:** Required test cleanup, save restoration, uncertain mutations, temporary modifications, and publication actions are resolved. A deliberately retained, known-safe process or environment may be handed off only when it is not an unmet acceptance gate and its ownership/state are explicit.

Then mark the Goal complete using the available supported lifecycle mechanism. Do not mark it complete because one release shipped, all tasks in the current plan were checked, the budget ran out, or the agent reached the end of this document.

If a mandatory capability appears infeasible, preserve the evidence and report the specific incompatibility with a proposed equivalent. Continue other useful work. Do not silently lower the target. A change to the required outcome belongs to the user.

## 14. Required practical demonstrations

These tests convert “general-purpose toolkit” into observable work. Start simplified versions early to expose missing prerequisites; run full public-package versions for final acceptance.

### 14.1 Local progression/item bridge

For each game, build a small example using only public FDKss APIs and documented title-specific data:

1. Discover the current player/game context without private offsets.
2. Observe one real location/progression completion or a verified title-native equivalent.
3. Read relevant current progression and inventory/state.
4. Accept a local test command carrying an item/reward ID and unique sequence/command ID.
5. Validate the command and resolve the item/reward through a supported catalog.
6. Apply an existing item, ability, or meaningful unlock through a verified native/gameplay pathway.
7. Defer application while the game is in an invalid state and resume when it becomes valid.
8. Persist the mod's own received/applied state with explicit save identity.
9. Survive mod restart and save/load without duplicating a previously accepted command.
10. Reconnect the local command source and reconcile already received work.
11. Handle an unknown reward, full/invalid inventory where relevant, unavailable player, cancelled operation, and interrupted persistence.
12. Produce useful diagnostic information and clean up on disable/unload.

A local fixture stream, console, or small local test transport is sufficient. A public network service, complete Archipelago client, server deployment, or multiworld integration is not required for this test.

Define failure semantics carefully. A crash between granting a reward and recording it can cause duplication; a mod-global ledger can disagree with a rolled-back save. Implement a valid idempotency/reconciliation strategy for the promised behavior, or keep that behavior partial. Do not claim exactly-once delivery merely because a JSON file stores the last sequence.

Use copied test saves and the established restoration procedure. Demonstrate actual game effects and saved-state behavior where promised. Writing fake inventory entries to the example's own memory does not satisfy the test.

### 14.2 Quality-of-life / UI mod

Create a useful title-appropriate example such as a configurable status panel, a context-aware action shortcut, or a small accessibility/interaction improvement.

The author must discover supported state, expose a setting or control, handle unavailable context, avoid stealing unrelated input, preserve another mod's operation, and remove callbacks/UI/input on disable or reload. At least one real gameplay or UI state change must be reflected.

This must use released panel/input/configuration APIs and public documentation. A hardcoded developer-only overlay is insufficient.

### 14.3 Event-driven gameplay adjustment

Create a modest mod that observes a natural event and changes a supported gameplay outcome or triggers a meaningful supported action.

Verify event identity, call timing, original behavior when disabled, enabled behavior, and coexistence with another subscriber. Handle scene/player replacement and mod reload. Avoid inventing damage/source/ability attribution from unrelated numeric deltas.

The example should demonstrate reusable toolkit primitives, not reintroduce a complete combat-logging application as the platform's main objective.

### 14.4 Independent author protocol

Give a separate agent the desired mod behavior, the installed release, and the public documentation. Do not provide implementation-only knowledge.

The author may use public source to understand an exposed contract if that is part of the documented developer experience. It may not reverse-engineer a new engine address, add a private binding, patch the runtime, or alter generated headers to get the sample working.

Record start/end time, environment, package version, steps, errors, undocumented interventions, and output. Any toolkit fix returns to its owning milestone and receives normal validation. Rerun the affected task on the corrected release candidate.

The purpose is practical capability and low friction. Do not game the time measurement by prewriting the entire mod, hiding setup effort, or choosing a trivial print-only task.

## 15. Templates and first execution steps

Adapt these templates to the repository's existing formats. They are examples, not claims about current status. Initialize actual values from evidence; do not copy placeholder statuses over established work.

### 15.1 Compact resume state

~~~markdown
# FDKss parity state

Updated: <UTC timestamp>
Charter revision: <revision or commit>
Repository/worktree: <relative or symbolic ID; exact path in private checkpoint>
Branch and working commit: <branch / SHA>
Uncommitted work: <owned changes / unrelated changes to preserve>
Last verified release: <tag / URL / exact source SHA>
Current milestone: <ID and coherent slice>
Reason selected: <dependency or near-complete user workflow>

## Verified progress since last checkpoint
- <capability ID, game/build, result, evidence link>

## Next executable action
<one eligible action, parent key, decision reference and distinct outcomes>
<attempts and block used, last parent evidence, stop point and fallback>

## Deferred work and storage
<current deferrals, latest evidence and reopening conditions, no queued returns>
<private sweep reference, comparable net change, holds and next trigger>

## Pending external state
Private local checkpoint: <symbolic reference; do not publish its machine path>
- Game process/mod/worker: <sanitized status; exact identity private, or none>
- Saves/restoration: <sanitized pending/completed status; detailed receipt private>
- Mutation/request: <sanitized known/unknown outcome; exact request private>
- Publication: <version / commit / stage / remote identifiers, or none>

## Blockers and alternatives
- <blocker; evidence; next permitted alternative; return condition>

## Acceptance still required
- <specific gate / game / command or route>

## Relevant records
<active plan, capability rows, decisions, evidence, release record>
~~~

### 15.2 Capability record

Use one build row per supported executable contract. A profile can have more than one build only when those builds are actually declared and validated.

~~~yaml
id: discovery.copied_scene
title: Portable copied Scene/Actor discovery
pillar: P02
scope_revision: 1
contract:
  workflow: Discover, filter, page, select, and inspect copied Scene/Actor records
  public_api: []
  examples: []
  supported_states: []
  exclusions:
    - Does not by itself promise persistent retained object identity
  acceptance:
    - Discover through public queries without unpublished lookup data
    - Handle duplicates and unavailable data
    - Validate independent positive results
    - Repeat across relevant transitions and reload
dependencies: []
games:
  sky1: {builds: []}
  sky2: {builds: []}
  ysx: {builds: []}
  ysxpn: {builds: []}
  daybreak1: {builds: []}
  daybreak2: {builds: []}
  kyoto: {builds: []}
  horizon: {builds: []}
~~~

Each actual build entry should contain:

~~~yaml
build_id: "<actual identifier>"
executable_sha256: "<actual hash>"
status: unknown
validation:
  implementation: unknown
  synthetic: not_run
  original_code_or_corpus: not_run
  live_positive: not_run
  independent_comparison: not_run
  transitions_and_cleanup: not_run
  installed_package: not_run
evidence: []
blockers: []
remaining_work: []
next_discriminating_experiment: null
release:
  state: unshipped
  first_candidate: null
  first_established_release: null
~~~

A validator may enforce required fields and prohibit established status with missing required evidence. It must not promote statuses based only on a test-count threshold. Equivalent existing schema formats are acceptable.

### 15.3 Milestone execution plan

~~~markdown
# Mxx — <user-visible outcome>

## Contract
Capability IDs, games/builds, supported states, exclusions, release claim.

## Current evidence
Already accepted behavior and exact remaining gaps.

## Dependencies and choices
What must precede this work; alternatives; reason for chosen route.

## Implementation plan
Small concrete changes, ownership, integration order.

## Experiments
Question, input/identity, expected discriminating result, failure meaning,
cleanup/recovery, output location.

## Acceptance
Exact positive, negative, transition, installed, and regression checks.
Define the denominator and performance bounds before validation.

## Progress
Timestamped accepted work, evidence links, failures preserved.

## Decisions and discoveries
Changed assumptions, failed approaches, prerequisite switches and return condition.

## Release
Candidate SHA/version, gates passed/pending, artifacts, publication state.

## Next action
One eligible step under §6.2, parent decision, stop point and fallback.
~~~

### 15.4 Evidence manifest

Store full private outputs in the existing private locations. Public manifests should contain enough information to understand and reproduce the claim without exposing game assets, saves, credentials, or machine-specific private data.

~~~yaml
capability_id: "<ID>"
scope_revision: 1
candidate_commit: "<SHA>"
artifact:
  name: "<package>"
  sha256: "<hash>"
profile: "<one of the eight IDs>"
build_id: "<actual build>"
scenario: "<existing or new declared scenario>"
run_kind: "<synthetic | original-code | live | installed | audit>"
expectation_frozen_at: "<timestamp or fixture revision>"
result: "<pass | fail | blocked | interrupted>"
positive_behavior: "<what actually occurred>"
independent_oracle: "<validated comparison used>"
negative_and_transition_checks: []
cleanup_result: "<verified | incomplete | not-applicable with reason>"
receipt_hashes: []
known_limits: []
supersedes_or_explains: []
~~~

Keep absent evidence absent. A report may link private evidence identities/hashes without publishing private filesystem paths or full dumps. Saved-output audits retain their own run kind.

### 15.5 Release record

~~~yaml
version: "<next appropriate unused version>"
state: "<planned | validating | gates-passed | publishing | published | blocked>"
candidate_commit: "<exact SHA>"
tag: "<intended immutable tag>"
kind: "<source-preview | prerelease | completed-capability-release>"
promotions: []
improved_partials: []
supported_build_rows: []
required_gate_manifest: "<path/hash>"
gate_results: []
artifacts: []
remote:
  tag_target: null
  release_id: null
  release_url: null
  published_at: null
  assets_verified: false
pending_action: null
blocker: null
~~~

A release record is not proof by itself. Link actual CI, receipts, artifacts, and remote state.

### 15.6 Release note outline

~~~markdown
# FDKss <version> — <concrete capability outcome>

## Newly established
Exact operations and supported game/build rows.

## Improved but still partial
What improved; what remains required.

## What mod authors can now do
A short working example or link to an installed workflow.

## Support matrix
All eight profile IDs with precise status for this release's capability.
List tested executable/build identities in the appropriate linked manifest.

## Validation
Candidate commit, public CI, relevant original-code/corpus checks,
positive live or offline-consumer evidence, installed-package checks,
transition/cleanup scope, and any explicitly non-required omissions.

## Compatibility and installation
Artifacts, hashes, dependencies, API changes, migration, known limitations.

## Next milestone
The next highest-value closure and its enabling dependencies.
~~~

Do not expose private evidence in release notes. Do not fill them with passing test counts while omitting what actually became usable.

### 15.7 First active session

Perform this concrete sequence, adapting paths and commands to the actual repository:

1. Install the charter and merge a concise pointer into existing guidance.
2. Read the current repository/local instructions and inspect working/remote state.
3. Resolve the actual release and eight installed build profiles. Preserve newer work.
4. Reuse existing capability and evidence records to create a compact current index.
5. Freeze the v4.0.0 functional crosswalk and identify major omissions; populate detailed rows as each milestone becomes active.
6. Select the nearest useful partial-to-established closure, considering prerequisites and under-covered games.
7. Write only that milestone's immediate execution plan and begin implementing/validating it.
8. Establish publication mechanics before the first qualifying release is ready, without turning pipeline work into a long detour.
9. Carry the chosen slice through its gates and actual GitHub publication.
10. Continue the next valid milestone and keep the one overall goal active.

If M01 is already established, do not reimplement it. If M02's evidence gap can be closed before a difficult M04 contract, ship M02 honestly. If M04 unlocks M05, M06, and M10, prioritize that specific prerequisite. If a runtime blocker cannot currently be resolved, advance an independent useful M09 or M12 slice while retaining a clear return condition.

## 16. Primary sources and research notes

This charter is an engineering plan derived from the user's stated objective and the following primary references. It is not a claim that its proposed milestones have been implemented or that new game tests were run while writing it. The repository inspection was read-only.

### FDKss baseline

| ID | Source |
|---|---|
| F1 | [FDKss v0.7.0-rc.1 release](https://github.com/rebelshadowrm/FDKss/releases/tag/v0.7.0-rc.1) |
| F2 | [Tagged contributor/agent guidance](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/AGENTS.md) |
| F3 | [Feature reference](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/features.md) |
| F4 | [Operation-specific support/evidence reference](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/supports.md) |
| F5 | [Scene/Actor spatial contracts](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/scene-actor-spatial.md) |
| F6 | [Shared game tests](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/game-tests.md) |
| F7 | [Isolated game tests](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/isolated-game-tests.md) |
| F8 | [State-testing skill](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/skills/fdk-state-testing/SKILL.md) and [fixture policy](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/tests/fixtures/README.md) |
| F9 | [Source-preview workflow](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/.github/workflows/source-preview.yml) |
| F10 | [Feature-based release definition](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/release-definition.md) |
| F11 | [Roadmap](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/ROADMAP.md) and [direction](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/direction.md) |
| F12 | [Engine API](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/engine-api.md) |
| F13 | [Lua API](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/lua-api.md), [native mods](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/native-mods.md), and [copied API SDK](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/copied-api-sdk.md) |
| F14 | [Tools reference](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/tools.md) and [offline assets](https://github.com/rebelshadowrm/FDKss/blob/v0.7.0-rc.1/docs/reference/offline-assets.md) |

Use current equivalents at execution time and retain links to the actual accepted commit. Specific operation evidence takes precedence over stale broad descriptions when the source/receipt supports it; document the reconciliation.

### UE4SS comparator

| ID | Source and relevance |
|---|---|
| U1 | [Versioned v4.0.0 release](https://github.com/UE4SS-RE/RE-UE4SS/releases/tag/v4.0.0): pin the baseline; includes the debugger and new verified-layout SDK generation. |
| U2 | [Live View](https://docs.ue4ss.com/feature-overview/live-view.html): discovery/inspection/editor workflow and reflected-data boundary. |
| U3 | [RegisterHook](https://docs.ue4ss.com/lua-api/global-functions/registerhook.html): documented target and pre/post/replacement limits. |
| U4 | [UObject API](https://docs.ue4ss.com/lua-api/classes/uobject.html): object properties, class/relationship queries, and calls. |
| U5 | [StaticConstructObject](https://docs.ue4ss.com/lua-api/global-functions/staticconstructobject.html): construction with explicit invalid/failure outcomes. |
| U6 | [LoadAsset](https://docs.ue4ss.com/lua-api/global-functions/loadasset.html): game-thread asset loading. |
| U7 | [NotifyOnNewObject](https://docs.ue4ss.com/lua-api/global-functions/notifyonnewobject.html): class/inheritance notifications and unregistration. |
| U8 | [Dumpers](https://docs.ue4ss.com/feature-overview/dumpers.html): metadata, headers, and scene/map tooling boundaries. |
| U9 | [Native mod guide](https://docs.ue4ss.com/guides/creating-a-c%2B%2B-mod.html): native mod authoring and lifecycle. |
| U10 | [Pinned UE4SS source tree](https://github.com/UE4SS-RE/RE-UE4SS/tree/v4.0.0): resolve moving documentation and inspect packaged mod functionality. |
| U11 | [Lua API overview](https://docs.ue4ss.com/lua-api.html): heed its warning that the consolidated listing is older; use individual pages and versioned source for coverage. |

The online documentation can evolve. At initialization, pin relevant source paths to v4.0.0 and use that snapshot to prevent the goal's finish line from moving.

### Codex goal and continuity research

| ID | Official reference |
|---|---|
| C1 | [Developer commands](https://learn.chatgpt.com/docs/developer-commands?surface=cli): Goal commands, objective length, and session recovery. |
| C2 | [Using Goals in Codex](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex): persisted thread objective, continuation, budgets, and evidence-based completion. |
| C3 | [Long-running work](https://learn.chatgpt.com/docs/long-running-work): desktop/CLI/IDE versus web Work, constraints, permissions, and worktrees. |
| C4 | [AGENTS.md guidance](https://learn.chatgpt.com/docs/agent-configuration/agents-md) and [best practices](https://learn.chatgpt.com/guides/best-practices): durable concise guidance and contextual planning. |
| C5 | [PLANS.md / ExecPlans recipe](https://developers.openai.com/cookbook/articles/codex_exec_plans): living execution-plan pattern; the recipe is archived, so do not adopt its old model recommendations as current requirements. |
| C6 | [False-positive guidance](https://learn.chatgpt.com/docs/cyber-safety): retain available notices/logs and use supported feedback. |
| C7 | [Auto-review](https://learn.chatgpt.com/docs/sandboxing/auto-review): real permission/denial boundaries and supported handling. |

Native Goal support is documented. The capability ledger, milestone dependency policy, gate manifests, and release orchestration in this charter are the recommended project design; they are not a claim that Codex supplies an automatic built-in milestone scheduler.

**Operating instruction:** Continue from verified state, choose the most useful dependency-aware closure, prove its contract across its declared games, publish when its gates pass, and repeat until the complete parity audit succeeds.
