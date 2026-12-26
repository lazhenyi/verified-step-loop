# Dispatch Templates, Snapshot & Adjudication Record, Ledger, and Checklist

This file accompanies [SKILL.md](../SKILL.md). Templates use generic roles (main agent / execution agent / OCR review) and apply to any framework; replace bracketed parts.

## Contents

- [1. Execution agent brief (incl. retry delta)](#1-execution-agent-brief-incl-retry-delta)
- [2. Snapshot, OCR review, and adjudication record](#2-snapshot-ocr-review-and-adjudication-record)
- [3. Persistent ledger](#3-persistent-ledger)
- [4. Dispatch and wait checklist](#4-dispatch-and-wait-checklist)

## 1. Execution agent brief (incl. retry delta)

Self-contained; the execution subagent sees none of the main conversation history.

```
You are the "execution agent". You only complete this one step; you do not review your work, commit, or push.

## Task background
<One sentence: project/requirement background and where this step sits in the plan.>

## Original user request (verbatim)
<Quote verbatim; never paraphrase requirements.>

## Step goal
<Concrete, deliverable outcome. This step is business-isolated: it must leave the repo buildable and tests green on its own; other steps must not depend on it being done.>

## Scope
- Allowed to modify: <files / directories>
- Must not touch: <files / directories / unrelated modules>
- Test files / config / fixtures: <only these may change, if any; explain why>
- Must not modify: frozen acceptance harness (outside repo / read-only).
- Preconditions: <prior steps / existing behavior / relevant paths>

## Frozen acceptance criteria (main agent checks each and reviews changes)
1. <Checkable condition>
2. <Checkable condition>

## Verification commands
- `<command>`: expect <output / exit code>

## Previous review failure evidence (retry only; delete on round 1)
Blocking items confirmed by OCR / acceptance checks:
1. <file:line description> — reproduce: <command or steps>

## Deliverables
- Modify and save files (or for no-code steps, deliver conclusions + evidence); leave changes in the working tree.
- Do NOT git commit / git push; do NOT run OCR review; do NOT edit the frozen harness.
- Do not weaken, skip, or delete tests; report any test file changed and why.
- Reply with: change list (file:line), files changed incl. tests, verification commands + real output, remaining risks / not done.
- Never claim unverified conclusions; report failed verification honestly.
```

**Retry delta**:

```
## Previous review FAIL — fix these blocking items
1. <blocking item 1: file:line + expected behavior + reproduction>
2. <blocking item 2>
Fix only these; do not modify anything out of scope; re-run verification commands and report full output.
```

## 2. Snapshot, OCR review, and adjudication record

The main agent does all of this (no verifier subagent). Prefer `scripts/vsl.py`; manual equivalent below.

### 2.1 Immutable candidate snapshot

```bash
STEP_BASE=$(git rev-parse HEAD)                 # step_base_commit, immutable for this step
IDX=$(mktemp)
GIT_INDEX_FILE="$IDX" git read-tree HEAD
GIT_INDEX_FILE="$IDX" git add -A
CANDIDATE_TREE_HASH=$(GIT_INDEX_FILE="$IDX" git write-tree)
rm -f "$IDX"
CANDIDATE_COMMIT=$(git commit-tree "$CANDIDATE_TREE_HASH" -p "$STEP_BASE" -m "vsl candidate: step N")
git worktree add --detach <worktree-path> "$CANDIDATE_COMMIT"
```

- Temporary index captures tracked changes and untracked (non-ignored) files without touching real index.
- `git commit-tree` creates an immutable commit object without moving the branch.
- Detached worktree at `CANDIDATE_COMMIT` is the environment for independent acceptance tests.
- Record `(task_base_commit, step_base_commit, candidate_commit, candidate_tree_hash, review_id)`, report path + sha256.
- Generate `review_id` from OCR report (`review_id`/`session_id`/`run_id`) or a fresh id (e.g. `vsl-<uuid>`).
- `no-code` step: no snapshot; verify deliverable/evidence, record `no-code-change`.
- Code step with empty diff vs `STEP_BASE` → FAIL.

### 2.2 OCR range review (immutable objects, not workspace mode)

```bash
ocr review --audience agent --analysis --format json \
  --from "$STEP_BASE" --to "$CANDIDATE_COMMIT" \
  --output <report.json> --background "<verbatim user request + step goal + frozen criteria>"
```

- Read report in full (no `head`/`tail`). Native provider unavailable/LLM failure → `open-code-review-delegate` with user consent. Record mode, reviewable files, reviewed/skipped reasons, coverage, report sha256.
- **Coverage gate**: every reviewable file reviewed, or skipped files manually reviewed with evidence; otherwise BLOCKED, no PASS.

### 2.3 Verification requirements

1. Every OCR comment is a claim: verify against code / minimal safe reproduction (Critical/High/Medium always).
2. Confirmed issues affecting criteria, invariants, or clear defects → blocking; false positives → discard with counter-evidence.
3. Check each frozen criterion personally; run verification commands and include real output.
4. Run independent harness in the candidate worktree (verify harness hash unchanged).
5. Run baseline tests from `STEP_BASE` against the candidate implementation (overlay extracted baseline tests onto candidate worktree); not in an old checkout alone.
6. Review test/config/fixture changes separately: no skipped/removed/weakened assertions or loosened tolerances; out-of-scope or weakened → FAIL.
7. Check out-of-scope edits, missed requirements, regressions, business isolation; re-verify earlier steps affected by shared code/interfaces/tests.
8. Record verification isolation level (L0–L3). `Verdict: FAIL` if any criterion fails or any verified blocking issue exists.

```
Verdict: PASS | FAIL

## Snapshot binding
- task_base_commit: <sha>            # for reference; final range uses this
- step_base_commit: <sha>
- candidate_commit: <sha>
- candidate_tree_hash: <sha>
- review_id: <id>
- OCR report: <path> (sha256: <hash>)
- Isolation level: L0 | L1 | L2 | L3

## Acceptance criteria check
- [x] <criterion 1> — evidence: <command output / file:line / diff summary>
- [ ] <criterion 2> — evidence: <why it failed>

## Verification run (main agent, in person)
- `<command>` → <exit code and key output>

## Independent acceptance & baseline tests (candidate worktree)
- Independent harness: <path + hash> → <pass/fail>
- Baseline tests from step_base run against candidate: `<command>` → <pass/fail>
- Test changes review: <files changed + conclusion | none>

## Impacted earlier steps re-verification
- <step ids + results | none affected>

## Blocking issues (required on FAIL)
- <file:line> <description> — reproduce: <command / steps> (source: criteria / confirmed by OCR / test / invariant)

## OCR review summary
- Mode / command: <native / delegate; command summary>
- Coverage: total_files=<n>, reviewed=<n>, skipped=<n> (reasons), coverage_rate=<x%> (manual review: <refs or none>)
- Original report: <path> (sha256: <hash>)
- Confirmed issues: <file:line severity description + verification evidence> ("none" if none)
- Excluded false positives: <comment + counter-evidence> ("none" if none)

## Non-blocking suggestions (optional)
- ...
```

Adjudication rules:
- PASS requires all frozen criteria checked, independent + baseline tests pass, test changes acceptable, impacted steps re-verified, coverage gate satisfied, and no blocking issues.
- Any criterion fail, out-of-scope edit, regression, tampered verification, confirmed blocking defect, failed independent test, or unreviewed coverage → FAIL/BLOCKED.
- PASS is valid only for the bound snapshot; any content change invalidates it.
- After PASS: `gac -y` (never `gac --push`); verify `HEAD^{tree} == candidate_tree_hash` and `HEAD^ == step_base_commit`. On mismatch, mark `needs_recovery`, keep `step_base_commit`, no push, review `step_base..HEAD` or soft-reset and re-review.
- Push only if the user explicitly asked, via a separate `git push` after verification.

## 3. Persistent ledger

Stored in `.git/vsl/state.json` (created by `vsl`, never committed; not shared by pushes). On resume run `vsl status` to reconcile Git state with the ledger before continuing. Key fields:

```
task_base_commit, retry_budget, rounds_used, global_invariants[]
steps[]:
  id, name, type(code|no-code), optional, status, step_base_commit,
  criteria_file + criteria_sha256, harness_path + harness_sha256,
  round, candidate_commit, candidate_tree_hash, candidate_worktree,
  review_id, review_report + report_sha256, review_coverage_ok,
  verdict, evidence, commit, commit_tree
final: ocr_report, review_id, head, tree, completed, evidence, checks
```

Status values: `executing` / `reviewing` / `failed` / `ready_to_commit` / `committed` / `skipped` / `blocked` / `needs_recovery`.

Human-readable summary table (optional, kept in sync from state):

```
| Step | Type | Optional | Goal | Criteria hash | Snapshot (base/candidate/tree/review_id) | Verdict | Commit/tree | Evidence | Round | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | code | no | ... | <sha> | a1/b2/c3/rev-1 | PASS | d4/e5 | <OCR + tests> | 1 | committed |
| 2 | code | yes | ... | <sha> | - | - | - | skip reason | 0 | skipped |
| 3 | no-code | no | ... | <sha> | N/A | PASS | N/A | <report path> | 1 | committed |
```

Resume protocol: load state → `vsl status` → reconcile `HEAD`, dirty files, workspace tree hash vs candidate tree; trust Git-reconstructed reality over stale notes; follow the next action hint; never overwrite `task_base_commit` or `step_base_commit` on re-snapshot.

## 4. Dispatch and wait checklist

- [ ] Requirements gate passed: verbatim request, traceability matrix, assumptions confirmed.
- [ ] Criteria, test baseline, Global Invariants, independent harness frozen/hashed; task retry budget set.
- [ ] Brief self-contained, includes test-change restrictions; isolation level noted.
- [ ] Execution agent independent context (Form A/B); Form C noted as L0.
- [ ] Explicit fetch-result action after dispatch (wait tool / result file / one-shot output).
- [ ] Failure/timeout/cancel notification: read produced output first; recover/re-dispatch/report; never count as completion.
- [ ] Clean worktree at step start; only this step's changes in scope.
- [ ] Business-isolated: repo builds/tests green after this step alone; optional skip safe.
- [ ] Immutable snapshot recorded (step_base, candidate_commit, tree hash); no active snapshot overwritten.
- [ ] OCR range review on `step_base..candidate_commit`; coverage gate passed (else BLOCKED).
- [ ] Main agent verified OCR comments; criteria, harness, baseline tests (run against candidate), test-change review, impacted-step re-verification complete.
- [ ] PASS → `gac -y` → verify `HEAD^{tree}` and `HEAD^`; on mismatch `needs_recovery` and no push.
- [ ] Update persistent ledger (`vsl`); push only on explicit user request after verification.
- [ ] After all steps (or SKIPPED optional): mandatory final integration acceptance (`finalize-ocr` + `finalize`).
- [ ] Async frameworks: don't parallelize dependent steps; dispatch next only after current step committed (or skipped/no-code closed).
