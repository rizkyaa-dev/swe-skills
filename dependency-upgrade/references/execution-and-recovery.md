# Execution and recovery

Read before mutating an upgrade target or resuming interrupted work. Python 3.12+ and the standard library are sufficient for `scripts/upgrade_checkpoint.py`; do not install or upgrade Python merely to use it. If the helper is unavailable, retain the same operation/receipt transitions in an existing durable task record and disclose the missing automated guard. Continue safe work; do not silently drop the recovery or evidence requirements.

## Prepare one durable task record

Use the existing task artifact directory outside the target repository and installed skill. Keep state through pauses and failures; do not reinitialize it to erase unresolved operations, failures, or missing checks. Store only reviewed non-secret file preimages and sanitized receipts. Never copy credential files or raw sensitive output into the record. The helper hashes named files and evidence; it does not archive contents, execute package commands, authenticate, sandbox, restore, or interpret log truthfulness.

Before target mutation, retain:

- Canonical root/worktree identity, revision, requested/resolved versions, relevant runtime and deployment facts. Put stable environment facts in a separate small file; updating unrelated progress notes must not change that fingerprint.
- Original affected files, including current uncommitted user edits, or a faithful disposable working copy. Include nonexistent paths that the task will create. Preserve raw preimages only after checking they contain no secrets; use an approved protected recovery mechanism otherwise. Git HEAD alone is not the user's starting state.
- A short recovery note naming preimage locations, task-owned paths, known hook/data/external effects, recovery procedure, and what was or was not tested. For material uncertainty, exercise recovery in the disposable copy before host mutation. File hashes alone cannot recover missing bytes or reverse external writes.
- Required checks grounded in affected behavior and repository policy. Include relevant observable input/output or failure contracts, not merely an install/build check. Preserve baseline results and limitations separately.

Initialize before a coherent mutation batch; replace placeholders with actual paths and discovered check keys:

```text
python "<skill_dir>/scripts/upgrade_checkpoint.py" init --state "<task_dir>/upgrade-state" --root "<repo>" --watch package.json --watch package-lock.json --watch src/adapter.ts --require consumer-contract --require build --context "<task_dir>/environment.txt" --recovery "<task_dir>/recovery.txt"
```

This is an illustrative file/check set, not a universal JavaScript requirement. The helper accepts explicit repository-relative file paths, rejects escaping paths and links/junctions, and requires at least one meaningful verification check. It uses atomic state writes and a process lock. Existing state cannot be initialized again. It fingerprints only the explicit watch set and supplied environment facts; the working diff and runtime review must identify missing surfaces.

New affected paths/checks discovered later enter the same checkpoint before mutation:

```text
python "<skill_dir>/scripts/upgrade_checkpoint.py" extend --state "<state_dir>" --watch src/new-adapter.ts --require new-adapter-contract --recovery "<task_dir>/updated-recovery.txt" --evidence "<task_dir>/scope-review.txt"
```

Extensions retain history/counters and invalidate prior verification. They cannot remove checks or watched paths. Prepare preimages for the added scope first.

## Execute, observe, reconcile

Use the normal authorized execution tools; the helper never grants command authority. Keep operation/check keys stable and free of secrets. A mutation key identifies a real tactic/target, such as `install-widget-2`; changing a key without changing the tactic cannot evade its failure history.

```text
python "<skill_dir>/scripts/upgrade_checkpoint.py" start --state "<state_dir>" --kind mutation --key install-widget-2
```

Retain the returned operation `id`. Now run the reviewed package-manager command or coherent edit batch. For an asynchronous command, attach the actual tool session identifier:

```text
python "<skill_dir>/scripts/upgrade_checkpoint.py" attach --state "<state_dir>" --operation-id <id> --session <tool-session-id>
```

Wait on that existing session and capture its terminal result. A receipt names the operation/command, relevant environment, actual exit status, observed manifest/lockfile or behavior result, and material limitations. Redact arguments/output before saving; retain enough diagnostic structure to explain the result. Do not invent an exit status for a still-running command or a manual observation. Use supported executed checks for required executable receipts; record supplementary manual evidence separately.

```text
python "<skill_dir>/scripts/upgrade_checkpoint.py" finish --state "<state_dir>" --operation-id <id> --exit-code <actual-exit-code> --evidence "<task_dir>/install-result.txt"
```

The helper returns `0` for an accepted transition, `1` for a recorded failed/changed-subject outcome requiring reconciliation, and `2` for a rejected transition or unavailable state/evidence. A `finish` returning `1` retains the active operation; its ID is still required by `reconcile`. These codes describe checkpoint handling, not the package command's exit status. Inspect the JSON and observed effects; do not replay the mutation because the helper returned nonzero.

| Observed state | Next behavior |
|---|---|
| Tool session still running | Collect its output/exit status. Preserve the operation identity; do not start a replacement install. |
| Session was interrupted or its outcome is unknown | Inspect the original process/session where available, workspace, and external effects. Absence of a remembered session does not establish completion. Stop new mutation until terminal outcome or safe containment is established. |
| Nonzero exit with partial changes | Preserve the diagnostic evidence; classify the failing layer and inspect the resulting state. Zero exit is not required for useful progress, but partial state is not a clean starting point. |
| Resolver/peer conflict | Use actual dependency constraints and release support to select a compatible version/group within scope. Do not force resolution or upgrade the entire stack as a guess. |
| Fetch/cache failure | Distinguish network, registry, integrity, and authentication causes using redacted evidence. Retry only after a relevant precondition changes; never delete shared caches or lockfiles reflexively. |
| Hook/native-build failure | Inspect compiler/platform/runtime/hook requirements in isolation. Identify generated/external effects before retrying or restoring files. |
| Behavioral regression despite successful install/build | Trace the affected consumer and changed contract; adapt within scope or select a supported alternative. Do not weaken assertions to make the upgrade pass. |
| One tactic exhausted or execution unavailable | Preserve its failures and continue useful static tracing, compatibility analysis, or independent checks. Escalate only when no safe path can resolve a material dependency. |

After observing completion/containment and actual state, save a reconciliation receipt: what ran, effects found, failure mechanism and alternatives, preserved user changes, and the next discriminating action. Resolve the pending operation by its ID:

```text
python "<skill_dir>/scripts/upgrade_checkpoint.py" reconcile --state "<state_dir>" --operation-id <pending-id> --evidence "<task_dir>/reconciliation.txt"
```

For external drift with no pending operation, omit `--operation-id`. Reconciliation records the observed file/environment state and discards stale check receipts; it does not undo anything or assert the package graph is healthy. Do not use it to clear a live process, waive an unknown external effect, or erase failure counts. Reconcile a changed/missing recovery record with `--recovery <new-reviewed-note>` after verifying the actual preimages and ownership. A pending mutation without a terminal receipt consumes an attempt when reconciled; losing the result cannot reset its budget. A repeated failed/inconclusive tactic needs fresh evidence explaining the changed precondition via `start --evidence <path>`. After three such attempts for that tactic, the helper rejects a fourth; a genuinely different, supported path may proceed within scope.

## Verify and resume

Run `status --state <state_dir>` on resumption. Read current state and the relevant durable history before acting. Compare the stored root/revision/runtime facts with reality; refresh supplied facts when they changed. If there is a pending operation, collect/reconcile it first. Reuse valid receipts instead of rerunning successful commands by habit. A checkpoint or receipt is supporting evidence, not authority or proof of its own truth.

For each required executable check, `start --kind check --key <required-key>`, execute the real check, then `finish` with its observed exit status and sanitized receipt. A check that changes its watched subject cannot certify that new subject. Any mutation, scope extension, reconciliation, or changed environment requires current verification; after a relevant change, rerun the affected checks and any checkpoint-required checks whose receipts were invalidated.

```text
python "<skill_dir>/scripts/upgrade_checkpoint.py" close --state "<state_dir>" --evidence "<task_dir>/compatibility-and-scope-review.txt"
```

Closure rejects pending/unreconciled operations, file/environment drift, missing checks, and changed/missing check receipts. Later drift revokes the checkpoint's verified status. It does not detect an omitted watch path, a misleading environment description, or an inadequate test oracle. Validate these from the actual diff, consumers, and deployment target before reporting `UPGRADE_VERIFIED`.

When resuming after failure, keep the attempted versions, causal observations, prior checks, and next useful action in the same task record. Do not substitute `UNVERIFIED` for further safe work that can resolve the gap. If an owner decision/environment truly prevents progress, hand off the exact dependency, pending state, scope limits, and the evidence needed to resume; retain existing authorization.
