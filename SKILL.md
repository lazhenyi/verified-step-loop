---
name: verified-step-loop
description: Framework-agnostic looped execution and verification workflow (pi, Claude Code, Codex, any agent framework). Break work into business-isolated steps; each step runs "main agent plans and dispatches -> execution agent implements -> immutable candidate snapshot (candidate commit + detached worktree) -> OCR range review -> main agent verifies and adjudicates", with acceptance criteria and test baselines frozen up front. PASS binds step_base_commit, candidate_commit, candidate_tree_hash, and review_id; the committed Git tree must equal the reviewed tree, and any change invalidates PASS. After PASS, use gac to commit (pushing is optional, never required). End with mandatory final integration acceptance covering Global Invariants and cumulative regression. Use for stepwise delivery with per-step verification; trigger on "looped execution verification", "step-by-step verification", "step by step verify", or multi-stage tasks with subagent support.
---

# Looped Execution & Verification (Main → Execute → Snapshot → OCR Review → Adjudicate → PASS)

**Core mechanism**: Every step runs a closed loop: main agent plans and dispatches → execution agent implements → main agent freezes an **immutable candidate snapshot** (a candidate commit object built from a temporary index, plus a detached worktree) → OCR reviews the fixed commit range `step_base_commit..candidate_commit` → main agent verifies and adjudicates. Acceptance criteria and test baselines are frozen before execution. **PASS is bound to `(step_base_commit, candidate_commit, candidate_tree_hash, review_id)`**; the commit created after PASS must have the same tree and parent, and any content change invalidates PASS. OCR is the independent reviewer (separate model / provider, no execution context) and replaces a verification subagent. After PASS, the main agent commits with `gac -y` (pushing is optional and never a condition for the next step). On FAIL, evidence returns to the executor, then a new snapshot and a new OCR review. After all steps, **mandatory final integration acceptance** validates Global Invariants and cumulative regression.

## Programmatic gate (preferred)

This skill ships `scripts/vsl.py` (Python 3 stdlib + git) — a state machine and evidence gate:

```bash
py scripts/vsl.py init --task-base HEAD --retry-budget 12
py scripts/vsl.py freeze --step 1 --criteria <criteria.md> --type code --harness <external_harness> [--optional]
py scripts/vsl.py snapshot --step 1        # temp-index tree -> candidate commit -> detached worktree
py scripts/vsl.py review   --step 1        # OCR range review step_base..candidate_commit
py scripts/vsl.py verify   --step 1 --pass --evidence <ev.md> --ocr-verified --criteria-passed \
    --tests-passed --test-changes-reviewed --impact-reverified --coverage-ok --invariants-ok
py scripts/vsl.py commit   --step 1        # gac -y, then verifies HEAD^{tree} and HEAD^
py scripts/vsl.py skip --step <id> --reason ...      # optional steps only
py scripts/vsl.py block --step <id> --reason ...
py scripts/vsl.py finalize-ocr && py scripts/vsl.py finalize --evidence <ev.md> \
    --ocr-verified --invariants-ok --regression-ok --requirement-checked --isolation-checked
py scripts/vsl.py status [--json]          # persistent ledger + Git reconciliation + next action
py scripts/vsl.py recover --step <id> --soft-reset   # after tree/parent mismatch (never push first)
```

When Python is available, **use this CLI for every state transition**; do not hand-edit `.git/vsl/state.json`. The CLI enforces ordering, snapshot binding, coverage/verification flags, tree/parent equality, retry budget, and persistence. The model does judgment (requirements, code, reviewing findings); the CLI does discipline. If Python is unavailable, follow the manual protocol below with the same rules and record the same fields.

## Iron Rules

1. **One loop per step, business-isolated**: Every step passes Execute → Snapshot → OCR Review → Adjudication → PASS before the next. Steps are coherent, independently deliverable slices; each leaves the repo buildable and tests green on its own; skipping an optional step must not break other steps (no step relies on a later step to compile/pass tests/behave). Unavoidable dependencies stay atomic in one step with explicit order. Optional steps may end as `SKIPPED` (legal terminal state) with a reason.
2. **Separation of responsibilities**: Main agent plans, confirms requirements, freezes criteria/baseline, dispatches, snapshots, runs OCR, verifies, adjudicates, keeps the ledger, and commits. Execution agent implements only — never self-reviews, commits, or pushes. OCR is an independent reviewer (not a subagent) whose output is claims to verify.
3. **Requirements gate + frozen criteria**: Before dispatch, restate the user request verbatim, build a requirement → step → criterion traceability matrix, confirm assumptions/ambiguities with the user, and freeze acceptance criteria (text + hash). If the main agent misunderstands at the start, downstream rigor produces a complete but wrong result — this gate and the final verbatim check prevent it. Criteria changes need an explicit user change + recorded reason.
4. **Evidence-based adjudication**: PASS/FAIL rests on verifiable evidence (OCR comment verification, command/test output, diff, file:line, snapshot hashes). "Looks fine" is not PASS.
5. **Independent context**: Execution subagents do not see the main conversation; briefs must be self-contained.
6. **No progress without PASS; bounded retries**: FAIL blocks the next step. Use a **task-level retry budget** (default 12 snapshot rounds; configurable) covering per-step rounds and the final integration fix loop. Exhaustion → `BLOCKED` report to the user; never loosen criteria to escape.
7. **Review via OCR**: Review must run OCR (`open-code-review`, native `ocr review`; with user consent switch to `open-code-review-delegate` if native provider unavailable) on the frozen candidate commit range. Verify every comment by code reading or minimal safe reproduction. Never skip OCR silently. **Coverage gate**: every reviewable file must be reviewed or manually reviewed (skipped files affecting acceptance require manual diff review recorded as reviewed); uncovered files mean **BLOCKED / no PASS**.
8. **True immutable candidate snapshot**: Record `step_base_commit`, build `candidate_tree_hash` with a temporary index, create a **candidate commit object** (`git commit-tree`, no branch move), and check it out in a **detached worktree**. OCR reviews `step_base_commit..candidate_commit` (range mode, immutable Git objects — not workspace mode, avoiding ABA races and file-set mismatches). Acceptance tests run in the candidate worktree. Bind `review_id` (OCR report id or generated) to `(step_base_commit, candidate_commit, candidate_tree_hash, report sha256)`. Any content change after PASS invalidates it; re-snapshot and re-review with a new `review_id`.
9. **Commit after PASS; push is optional**: Only after PASS does the main agent commit with `gac -y` (never `gac -y --push`). Verify `git rev-parse HEAD^{tree}` == `candidate_tree_hash` and `git rev-parse HEAD^` == `step_base_commit`. Only then is the step closed. Push only if the user explicitly asked, and only with a separate `git push` after verification. A failed commit or tree/parent mismatch does not close the step.
10. **No-code-change steps must not deadlock**: Steps that produce no workspace changes (investigation, analysis, decision) are declared `no-code` in Step 0; skip snapshot/OCR/commit as N/A, verify the deliverable/evidence directly, record `no-code-change`, close normally. A code step with an empty diff is FAIL.
11. **Frozen test baseline and independent acceptance**: Freeze the test baseline at `step_base_commit` (record commands/results) and place acceptance harnesses outside the workspace (record paths/hashes; the executor must not modify them). The main agent runs harnesses against the **candidate worktree**, and runs baseline tests **extracted from `step_base_commit` against the candidate implementation** (not in an old checkout) to prove no regression. Any test/config/fixture change is reviewed separately; skipped/weakened/deleted assertions → FAIL. Record the **verification isolation level (L0–L3)** — same-agent role switch, identical permissions, restricted write, or sandboxed read-only — and do not treat these as equally reliable; L0/L1 results are attested, not enforced.
12. **Mandatory final integration acceptance**: After all steps PASS/SKIPPED, run final acceptance: check Global Invariants, run cumulative regression, run OCR range review `task_base_commit..HEAD`, re-verify steps affected by later changes, and check against the user's verbatim request. When a later step touches shared code/interfaces/tests of accepted steps, identify and re-verify affected steps before closing it. Final fixes consume the same task retry budget; when exhausted → BLOCKED.
13. **Persistent ledger & resume**: Keep state in `.git/vsl/state.json` (written by `vsl`, never committed). On resume, reconcile with Git (`vsl status`): compare HEAD, workspace tree, and recorded hashes; trust reconstructed Git state over stale notes. `task_base_commit` (whole task) and `step_base_commit` (per step) are distinct and must never be overwritten by a re-snapshot.

## Execution Form Adaptation & Verification Isolation

Probe: Can the framework spawn an independent-context execution subagent with write/exec tools? How are results returned? Can the main agent run commands/tests outside the workspace? Is `ocr` CLI + provider available (native/delegate)? Is `gac` available? (Remote only needed if the user asks to push.)

| Form | Criteria | Execution approach |
|---|---|---|
| **A. Execution subagent** | Independent-context subagent with write+exec tools | Dispatch executor → main agent snapshots, OCR-reviews, verifies, adjudicates → `gac -y` commit |
| **B. Independent session / one-shot** | Clean context available, not role-scoped | Independent session as executor; main agent snapshots/OCR/verifies/commits |
| **C. Single-agent execution** | Neither available | Main agent executes, then switches to reviewer perspective: snapshot, OCR, verify, self-adjudicate; note reduced independence |

Verification isolation levels (record in ledger and final report; lower levels are weaker evidence):

| Level | Acceptance environment | Meaning |
|---|---|---|
| **L0** | Same agent, role switch only | Self-attested (Form C); credibility limited — suitable only for low-risk tasks |
| **L1** | Independent context, shared filesystem permissions | Independent judgment, but harness/files could be modified by the executor; verify hashes |
| **L2** | Independent context, restricted write permissions | Executor cannot alter harness/verification paths |
| **L3** | Sandboxed execution, isolated read-only acceptance environment | Strongest isolation; run harness/verification from a separate sandbox or read-only mount |

Framework mapping (examples; rely on actual available tools):

| Framework | Execution agent | Snapshot / OCR / commit | Notes |
|---|---|---|---|
| pi | `acp_delegate`: `worker` (investigation: `researcher`) | Main agent: `vsl` or manual snapshot + `ocr` + `gac -y` | Wait with `acp_delegate_wait`; failed runs can `resumeFrom` |
| Claude Code | Execution subagent (Task/Agent or `.claude/agents`) | Main agent: snapshot + `ocr` + `gac -y` | No subagent → session or single-agent |
| Codex | Subagent if available; else independent session / one-shot | Main agent: snapshot + `ocr` + `gac -y` | Check `codex --help` |
| Others | Write-capable subagent; else session; else self | Main agent: snapshot + `ocr` + `gac -y` | Else Form C (L0) |

When subagents exist, forbid the executor from running OCR / self-approving or touching the frozen harness. A failure notification is not completion: read output, then recover/re-dispatch/report. See [references/framework-adapters.md](references/framework-adapters.md).

## Workflow

### Step 0 — Probe + Requirements gate + Freeze + Business-isolated breakdown

- **Probe**: execution form (A/B/C), verification isolation level (L0–L3), OCR mode (native/delegate), gac availability, Python availability for `vsl`.
- **Requirements gate**: restate goal, assumptions, out-of-scope; build verbatim requirement → step → criterion matrix; confirm ambiguities/inferences with the user; keep verbatim request for review backgrounds and final acceptance.
- **Workspace preflight**: clean tree; record `task_base_commit = git rev-parse HEAD` (never overwritten); current branch. `step_base_commit` is recorded when each step is frozen.
- **Global Invariants**: e.g. build/typecheck passes, full test suite green, public API compatibility, no secrets/artifacts, no out-of-scope edits. Store in plan/ledger.
- **Freeze acceptance criteria + test baseline**: criteria text + hash; run relevant tests at `task_base_commit` and record command/exit code/counts. Store baseline test copies/hashes for extraction later.
- **Independent acceptance harness**: place scripts/fixtures outside the repo or in a read-only/sandbox location (aim for L2/L3); record paths + hashes. The main agent — not the executor — runs them.
- **Business-isolated breakdown**: coherent business slices; each step leaves repo buildable/tests green alone; optional steps independent; interface+callers atomic in one step; don't mix unrelated domains; explicit dependency column if unavoidable; mark each step `code` / `no-code` and `optional`; one-step tasks still get final integration acceptance.
- **Persistent ledger**: `vsl init` or write `.git/vsl/state.json` with the fields in [references/briefs.md](references/briefs.md) (criteria hash, baseline, invariants, harness hashes, task retry budget).
- **Completion criteria**: requirements confirmed (or assumptions explicitly accepted); criteria/baseline/invariants/harness frozen; every step isolated with executable criteria; retry budget set; ledger persisted.

### Step 1 — Main agent → Execution agent

- Write a self-contained brief ([references/briefs.md](references/briefs.md)): background, verbatim user request, step goal, scope, frozen criteria (by reference), verification commands, test-change rules; retries include blocking evidence.
- Dispatch per chosen form; wait for and read result before continuing.
- Executor returns: change list (file:line), verification commands/output, risks, explicit list of test/config/fixture files changed. Executor does **not** commit, push, run OCR, or edit the frozen harness. For `no-code` steps, deliver conclusions + evidence only.
- **Completion criteria**: result read; brief delivery confirmed (not the verdict).

### Step 2 — Main agent: Immutable snapshot + OCR review + verification & adjudication

- **2a. Snapshot (code steps)**:
  ```bash
  STEP_BASE=$(git rev-parse HEAD)          # step_base_commit; keep unchanged for this step
  IDX=$(mktemp)
  GIT_INDEX_FILE="$IDX" git read-tree HEAD
  GIT_INDEX_FILE="$IDX" git add -A
  CANDIDATE_TREE_HASH=$(GIT_INDEX_FILE="$IDX" git write-tree)
  rm -f "$IDX"
  CANDIDATE_COMMIT=$(git commit-tree "$CANDIDATE_TREE_HASH" -p "$STEP_BASE" -m "vsl candidate: step N")
  git worktree add --detach <dir-outside-or-under-.git/vsl> "$CANDIDATE_COMMIT"
  ```
  - `vsl snapshot` does this and records everything. Never move the branch or real index here.
  - `no-code` step: verify deliverable/evidence directly, record `no-code-change` (via `vsl`), skip OCR/commit, go to Step 3 close.
  - Code step with empty diff vs `STEP_BASE` → FAIL.
- **2b. OCR range review** (immutable objects; not workspace mode):
  ```bash
  ocr review --audience agent --analysis --format json \
    --from "$STEP_BASE" --to "$CANDIDATE_COMMIT" \
    --output <report file> --background "<verbatim request + step goal + frozen criteria>"
  ```
  - Read the full report (never truncate with `head`/`tail`). If native provider fails, switch to `open-code-review-delegate` with user consent. Record `mode`, `reviewable_files`, reviewed/skipped with reasons, coverage, report path/sha256, `review_id` (OCR id or generated `vsl-...`).
  - **Coverage gate**: all reviewable files reviewed, or skipped files manually reviewed with recorded evidence; otherwise **BLOCKED**, never PASS.
  - Because review is on Git objects, workspace changes cannot alter what was reviewed; still, before commit the workspace tree must match `CANDIDATE_TREE_HASH` or PASS is invalidated.
- **2c. Verify OCR comments**: each comment is a claim — verify against code / minimal safe reproduction (Critical/High/Medium always). Confirmed issues affecting criteria, invariants, or clear defects → blocking. False positives → discard with counter-evidence.
- **2d. Acceptance, baseline & impact verification** (run against candidate worktree):
  - Check frozen criteria one by one with evidence; run verification commands yourself.
  - Run independent harness against the candidate worktree (verify harness hashes unchanged).
  - Run baseline tests from `STEP_BASE` **against the candidate implementation** (e.g. `git archive STEP_BASE -- tests/ ... | tar -x -C <candidate worktree overlay>` and run); never rely on an old checkout alone.
  - Review test/config/fixture changes separately: no skipped/weakens/deleted assertions; out-of-scope or weakened test changes → FAIL.
  - Check out-of-scope edits, missed requirements, regressions, business isolation; if shared code/interfaces/tests changed, identify affected earlier steps and re-run their independent acceptance checks; record results.
- **2e. Adjudication**: record per [references/briefs.md](references/briefs.md): `Verdict: PASS|FAIL`, snapshot binding (`step_base_commit`, `candidate_commit`, `candidate_tree_hash`, `review_id`, report sha), criteria evidence, test/harness/baseline results, test-change review, impacted-step re-verification, OCR summary, blocking issues with file:line + reproduction. Enter in persistent ledger (`vsl verify`).

### Step 3 — Adjudicate, gac commit, and loop

- **FAIL / invalidated**: no commit/push; attach blocking items verbatim to next execution brief → Step 1; after fix: new snapshot, new `review_id`, re-run OCR.
- **PASS**: main agent commits the reviewed snapshot:
  1. Confirm workspace tree hash == `candidate_tree_hash` and `HEAD == step_base_commit`; if not, PASS is void → new snapshot/review.
  2. `gac -y` (never `gac -y --push`; preview `--dry-run`; scripted `-y --json`). Never `--force`/`--no-verify` without explicit user consent.
  3. Verify `git rev-parse HEAD^{tree}` == `candidate_tree_hash` **and** `git rev-parse HEAD^` == `step_base_commit`.
  4. **On mismatch** (e.g. commit hook modified files): mark `needs_recovery`; **the bad commit must not be pushed**; keep original `step_base_commit`; review the full range `step_base_commit..HEAD` or `vsl recover --step <id> --soft-reset` then re-snapshot/re-review; do not proceed or deliver until verified. `vsl` refuses to mark committed on mismatch.
  5. Only after tree/parent verification: close step, record commit/tree/affected-step re-verification in ledger. If the user explicitly requested pushing, run `git push` only now and verify.
- **Optional step skipped**: `vsl skip` (or record `SKIPPED` + reason) — legal terminal state; ensure remaining steps still build/test.
- **Retry budget**: counts total snapshot rounds across all steps and final-loop fixes; exhaustion → `BLOCKED`, report structured blocker (blocking points, attempts, rounds, snapshot/review evidence, user decision needed). 3 rounds/step suggested within the task budget.
- **Persistent ledger**: update via `vsl`; on resume run `vsl status` to reconcile HEAD/workspace/hashes and follow the reported next action.

### Step 4 — Mandatory final integration acceptance

- Required after all steps are `PASS` or `SKIPPED` (single-step tasks included).
- **Verbatim requirement check**: re-read the user's original request and verify the final state, not only derived criteria.
- **Global Invariants**: run all defined checks on the final state.
- **Cumulative regression**: run the frozen independent harness + baseline tests against the final HEAD; re-verify every step's acceptance checks (at minimum all affected steps, full set here); record per-step results.
- **OCR range review**: `ocr review --audience agent --analysis --format json --from <task_base_commit> --to HEAD --output <report> --background "<verbatim request + overall context>"`, full read, verify comments, record `review_id`/report sha/tree.
- **Isolation check**: steps don't depend on later steps; skipped optional steps leave the system working.
- **On failure**: fix via the loop (execute → new snapshot → OCR review → verify → commit), consuming the task retry budget; re-run final acceptance until fully PASS. Never skip/weaken it.
- Verify final state: clean worktree, every step commit/tree hash in ledger, test/OCR artifacts recorded; push state only checked if user asked to push. Summarize PASS evidence, OCR paths, commit hashes, invariant/regression results, requirement check, changed files, open risks. Confirm every delegated subagent has a conclusion.
- **Completion criteria**: full PASS, final acceptance evidence recorded (`vsl finalize`), clean tree, complete ledger.

## Writing Acceptance Criteria

- **Checkable**: objectively judgeable via commands, tests, file content, or diff.
- **Exhaustive**: covers everything in the step, no "quick look".
- **Traceable**: cite the user requirement it derives from.
- Bad: `The endpoint works` → Good: `POST /users returns 201 with id; duplicate email returns 409; pytest tests/api/test_users.py all green`.

## Pre-Release Checklist (Main Agent)

- [ ] Execution result read; brief delivered
- [ ] Criteria/baseline frozen before execution; no silent edits
- [ ] Step business-isolated: repo builds/tests green alone; optional skip safe
- [ ] Immutable snapshot recorded: `step_base_commit`, `candidate_commit`, `candidate_tree_hash`, `review_id` (or explicit `no-code-change`)
- [ ] OCR range review ran on `step_base..candidate_commit`; coverage complete or manually reviewed (else BLOCKED)
- [ ] OCR comments verified one by one; false positives have counter-evidence; blocking items closed
- [ ] Criteria checked with evidence; verification commands run in person
- [ ] Independent harness run in candidate worktree; baseline tests from `step_base` run against candidate; test changes reviewed separately; isolation level recorded (L0–L3)
- [ ] Affected earlier steps re-verified if shared code/interfaces/tests changed
- [ ] Verdict PASS; FAIL not treated as PASS
- [ ] `gac -y` commit done; `HEAD^{tree}` == `candidate_tree_hash` and `HEAD^` == `step_base_commit`; hashes in ledger (push only if user asked, via `git push` after verification)
- [ ] Task retry budget within limit; ledger (`.git/vsl/state.json`) persisted
- [ ] Only then start the next step

## Anti-Patterns

| Anti-pattern | Consequence | Correct approach |
|---|---|---|
| Workspace-mode OCR with before/after hash checks | ABA race: reviewed B, committed A | Candidate commit + detached worktree; OCR range `step_base..candidate_commit` |
| Reviewing a moving workspace / no snapshot | Committed code differs from reviewed code | Immutable candidate commit; verify tree+parent after commit |
| Editing after PASS without invalidation | Unreviewed content slips in | Any content change voids PASS; new snapshot + new `review_id` |
| `gac --push` before tree verification / pushing a bad commit | Bypasses gate, bad code leaves the machine | `gac -y` → verify tree+parent → optional separate `git push` only if user asked |
| Re-snapshotting over `step_base_commit` after a bad commit | Loses original review scope | Keep original `step_base_commit`; review `step_base..HEAD` or soft-reset then re-review |
| Retrying forever in final loop | Endless loop | Task-level retry budget; exhausted → BLOCKED report |
| Confusing `task_base_commit` and `step_base_commit` | Wrong review range | Record both separately; never overwrite |
| Running old tests in old checkout only | Doesn't prove no regression | Extract baseline tests from `step_base` and run against candidate implementation |
| Treating L0/L1 verification as equal to L3 | Overstated assurance | Record isolation level; lower levels are attested, not enforced |
| Optional step skipped with no terminal state | Flow ambiguity / deadlock | `SKIPPED` legal terminal state with reason; remaining steps still green |
| OCR skipped files unreviewed but PASS | Coverage gap | Coverage gate: manual review + evidence or BLOCKED |
| Ledger only in chat memory | Lost on resume | Persistent `.git/vsl/state.json`; reconcile with Git on resume |
| Code step with empty diff treated as no-code | Missed deliverable | Code step empty diff = FAIL; only declared no-code steps skip OCR/commit |
| Steps coupled so omitting one breaks others | Partial delivery broken | Business-isolated steps; atomic shared changes |
| Main agent self-implements and self-verifies | Self-confirmation bias | Dispatch executor, then snapshot + OCR |
| Letting executor run OCR / "verify too" | Review bypassed | Main agent runs OCR and verifies |
| Skipping OCR / relying on executor description | Rubber-stamp review | OCR mandatory; verify comments |
| OCR comments unverified | False positives / missed defects | Verify each; counter-evidence for false positives |
| Truncating OCR output with head/tail | Lost comments | `--output` then read fully |
| Silently editing criteria/tests to pass | Fake pass | Freeze hashes; separate test-change review; explicit user-approved changes |
| Requiring push before next step | Blocks on remote/network | Commit only; push optional on user request |
| Deadlocking investigation steps | No diff to review/commit | Explicit `no-code` path with deliverable verification |
| Ignoring requirements gate / derived-only checks | Complete process, wrong result | Traceability matrix + user confirmation + final verbatim check |
| Omitting final integration acceptance | Cross-step regressions/missed requirements | Mandatory final acceptance: invariants + cumulative regression + OCR range + verbatim check |
| Bypassing `vsl` gates by manual state edits | Broken discipline | Use `vsl` for transitions; model does judgment, CLI enforces state |

## Reference Files

- Execution brief, snapshot/adjudication record, ledger schema, dispatch checklist → [references/briefs.md](references/briefs.md)
- Framework adapters & verification isolation levels (L0–L3) → [references/framework-adapters.md](references/framework-adapters.md)
- Failure handling, business-isolation & recovery edge cases, full example, cheat sheet → [references/edge-cases.md](references/edge-cases.md)
- State machine / evidence gate CLI → [scripts/vsl.py](scripts/vsl.py)
