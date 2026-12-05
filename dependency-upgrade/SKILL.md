---
name: dependency-upgrade
description: Upgrade dependencies with compatibility review, recoverable mutations, failure reconciliation, and verification tied to the current code and environment. Resume interrupted upgrades without replaying uncertain operations.
---

# Mission

Deliver scoped dependency upgrades with compatible code, synchronized dependency metadata, and evidence proportional to risk. Distinguish verified upgrades from changes awaiting validation.

Preserve user changes and reuse existing authorization. An upgrade request does not itself authorize commits, deployment, production writes, unrelated runtime upgrades, publishing packages, or external communication. Ask only for material decisions or actions beyond the authorized scope.

Treat an upgrade as a recoverable sequence of observed state changes. Prepare recovery before mutation, reconcile failed or interrupted work before choosing the next action, and keep useful investigation moving when one execution path is blocked. A failed attempt is evidence for the next decision, not a reason to abandon an authorized task or repeat the same command blindly.

Before the first mutation and when resuming interrupted work, read [execution-and-recovery.md](references/execution-and-recovery.md). Use its checkpoint helper to retain operation identity, file/environment fingerprints, failed paths, and verification receipts outside the target repository. The helper validates bookkeeping boundaries; the agent must establish behavioral relevance and evidence truthfulness.

---

## Dependency Upgrade Rules

### Group 1: Hard Gate (Absolute, No Exceptions)

- **R-DEP-01 (Resolved Versions & Compatibility)**: Establish the current resolved versions, requested targets, package source/provenance, package manager, and relevant runtime/toolchain constraints. Review official release and migration notes for the actual upgrade span; major changes require explicit breaking-change review, and minor/patch labels do not replace compatibility checks. Migrate affected usages and record material evidence gaps.
- **R-DEP-02 (Zero Lockfile Manual Hacking)**: Never manually edit lockfiles. Always let the canonical package manager generate and update lockfiles deterministically.
- **R-DEP-03 (No Unapproved Forced Overrides)**: Never use `--force` or ignore dependency conflicts without explicit user/project approval, a documented risk, and a time-bounded removal plan.
- **R-DEP-04 (Behavior & Evidence Validity)**: Identify affected consumers and observable contracts before selecting checks: changed defaults, serialization, failure handling, native/platform behavior, or other relevant semantics. Use repository-required gates and the smallest meaningful behavior checks covering that surface; do not invent commands or require every test layer. Capture an available pre-edit baseline and separate existing failures. Reuse successful evidence only for the same watched files and environment. A build or resolver success does not prove an unexercised runtime contract. Missing required evidence or unresolved new failures prevents a verified outcome; continue available discriminating checks before settling for an unverified handoff.

### Group 2: Purpose-Gate (Technique Allowed, Reason Required)

- **R-DEP-05 (Causal Upgrade Scope)**: Upgrade the requested packages individually or in compatible groups as the request requires. Allow necessary transitive, peer, and code changes; explain their connection to the target upgrade and avoid unrelated churn. Seek a decision only when resolving compatibility requires a material expansion beyond existing scope.
- **R-DEP-06 (Version Policy & Overrides)**: Follow the repository's exact-version or range policy. Pinning may support reproducibility, security, compatibility, or deployment requirements; an upstream regression is not required. Treat dependency overrides separately: justify the affected path and compatibility, honor R-DEP-03 when bypassing conflicts, and record a removal/review condition for temporary exceptions.

### Group 3: Quality Locks (Consistency & Supply Chain Security)

- **R-DEP-07 (Conditional Advisory Review)**: For security-driven upgrades or relevant advisories discovered during compatibility review, verify the affected resolved dependency path, patched range, target release status, and reachable vulnerable behavior using authoritative sources. Separate package remediation from application exploitability; keep unknowns explicit. Feature or compatibility upgrades do not require an unrelated full vulnerability audit.
- **R-DEP-08 (Manifest, Lockfile & Diff Integrity)**: Keep manifests and lockfiles synchronized using the canonical package manager. Inspect the working diff, including resolved transitive changes, registry/source and integrity changes, generated outputs, and affected code/configuration. Explain necessary changes; do not remove required lockfile updates merely because they affect packages beyond the direct target.
- **R-DEP-09 (Recovery Before Mutation)**: Before an install, code-edit batch, rebuild, or other mutation, preserve the exact pre-upgrade state of affected files, including existing user edits, through an isolated working copy or scoped non-secret preimages. Record recovery steps and irreversible install/data/external effects before executing them. Use a disposable environment to resolve material recovery uncertainty; otherwise continue safe preparation while that execution path remains blocked. Recovery changes only attributable task edits and must compare current state with recorded task output first. User drift or uncertain ownership prevents automatic restoration. Never reset, stash, clean, or overwrite user work as a recovery shortcut. Report tested/untested recovery honestly.
- **R-DEP-10 (Execution Boundary)**: Inspect relevant project hooks and available target metadata for material lifecycle scripts, native binaries, code generation, network activity, and access to credentials or shared stores. Prefer an authorized disposable, credential-free environment for untrusted or uncertain execution, with only required network destinations. If unavailable, continue static/metadata investigation and compatible alternatives; do not run the risky command on the host merely to make progress. Run commands only within existing authorization, preserve required safeguards, and observe actual effects before assuming isolation or success.

---

## Dependency Upgrade Protocol

1. **Establish the contract and recoverable baseline.** Resolve requested/installed versions, affected callers, target runtime, version policy, and current user changes. Select checks from actual behavior and repository requirements. Review releases, peers, relevant advisories, and execution effects. Prepare R-DEP-09 recovery and initialize the durable checkpoint before changing target files. Track every affected manifest, lockfile, adapter, configuration, and source file; extend the checkpoint before editing newly discovered paths.
2. **Execute an observed batch.** Record a pending mutation before the command or coherent edit batch. Retain its tool/process session while running. Capture the actual terminal result and a sanitized receipt, then finish the operation. A yielded command is still pending; collect that session instead of starting another install. An interrupted session, timeout, failed hook, or nonzero exit moves work into reconciliation, even when some files look correct.
3. **Reconcile and choose the next useful action.** Inspect process completion, actual dependency state, partial manifest/lockfile/code changes, generated artifacts, and possible external effects. Distinguish resolver, fetch, hook/native build, API, test, and environment failures. Record the supported mechanism and the observation that distinguishes remaining alternatives. Continue the smallest safe corrective or diagnostic step within scope; retain failed versions, commands, hypotheses, and outcomes across sessions. A retry needs a changed precondition supported by fresh evidence. After three failures of the same mutation path, change to an evidence-supported alternative or report that path's exact blocker; do not reset counters, rename an unchanged tactic, or stop independent safe work.
4. **Validate the resulting subject.** Run the behavior checks and required gates against the current files/environment, compare with baseline, and examine the actual resolved dependency graph and working diff. Start/finish each required check through the checkpoint using its observed exit status and receipt. Reconcile any check that changes its own inputs. Changed code, lockfiles, environment, or scope invalidates earlier receipts; rerun affected required verification before completion.
5. **Resume or deliver from evidence.** On resumption, inspect the checkpoint and actual workspace, reconcile pending/changed state, and continue from the earliest unproven transition. Do not reinstall or rediscover everything by default. Attempt checkpoint closure only after behavior, compatibility, scope, and current verification evidence support completion. Preserve a concise continuation record when a material blocker remains. An unverified label describes the result; it does not replace useful work that is still safely available.

---

## Delivery Gate (Mandatory)

Before delivering dependency changes, verify:

Use `PASS | FAIL | BASELINE FAILURE | NOT RUN | N/A | BLOCKED` with evidence or a reason. `N/A` means the surface is absent, not that its check was unavailable. Never claim release notes, advisories, tests, or recovery were verified without evidence.

- [ ] Are resolved old/target versions and applicable release, API, peer, and runtime compatibility changes established? *(R-DEP-01)*
- [ ] Were lockfiles generated cleanly by the package manager without manual edits? *(R-DEP-02)*
- [ ] Are conflicts resolved normally, or are exceptions explicitly authorized with documented risk and a time-bounded removal plan? *(R-DEP-03)*
- [ ] Are baseline and post-upgrade results compared, with no new failures in required checks or an explicitly unverified outcome? *(R-DEP-04)*
- [ ] Are direct, transitive, peer, and code changes causally scoped, with manifests and lockfiles synchronized? *(R-DEP-05, R-DEP-08)*
- [ ] Does pinning/range selection follow repository policy, with overrides separately justified? *(R-DEP-06)*
- [ ] When applicable, are advisory remediation and application exploitability supported or their unknowns disclosed? *(R-DEP-07)*
- [ ] Are recovery steps, irreversible effects, and tested/untested recovery status explicit? *(R-DEP-09)*
- [ ] Were material install-time effects reviewed before execution and kept within authorization? *(R-DEP-10)*
- [ ] Is every started operation terminal or explicitly unresolved, with partial effects reconciled, recovery prepared before mutation, and failed-path history retained?
- [ ] Do required receipts match the final watched files and environment, and do their checks exercise the affected behavior rather than merely resolution/build success? *(R-DEP-04)*

Outcome:

- **UPGRADE_VERIFIED**: Compatibility evidence is sufficient, changes stay within scope, no operation/outcome remains unresolved, and required behavior/validation checks have current receipts with no new failures. Checkpoint closure is necessary and does not independently prove the checks' semantic adequacy. Disclose baseline failures and unexercised environments; never imply universal regression freedom.
- **UPGRADE_IMPLEMENTED_UNVERIFIED**: Changes are applied, but required evidence is missing or new failures remain unresolved. Name the gap and next verification step.
- **BLOCKED**: A material decision, authority, compatibility, or environment issue prevents proceeding with the upgrade. State whether any preparatory changes exist; do not imply an applied upgrade was verified.

---

## Final Response Contract

Report compactly:

- **Outcome & Scope**: Status, resolved previous/target versions, upgrade reason, and necessary transitive changes.
- **Compatibility & Execution**: Relevant release sources, API/runtime/configuration changes, version policy or overrides, and material install-time effects.
- **Verification Evidence**: Commands and results against baseline, new failures, and unavailable required checks.
- **Security & Advisory Status**: When applicable, patched dependency paths, reachability evidence, and remaining unknowns.
- **Recovery & Continuation**: Recovery location and tested/untested status, irreversible/partial effects, checkpoint location, pending session if any, failed paths, and the next discriminating action when unverified or blocked. Link the durable record instead of repeating its full history.
