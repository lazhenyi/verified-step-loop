# Edge Cases, Failure Handling, and Full Example

Accompanies [SKILL.md](../SKILL.md). For programmatic enforcement, prefer `scripts/vsl.py` (state machine + evidence gate); manual handling should preserve the same invariants.

## 1. Failure classification and handling

| Symptom | What it is | Handling |
|---|---|---|
| Execution agent errors/times out/cancelled with no result | Delegation failure (not completion) | Read output/log; resume or re-dispatch narrower; still failing → report BLOCKED |
| Requirement misunderstood / wrong target discovered late | Requirement gap | Stop; re-confirm with user; update traceability matrix and criteria hash (user-confirmed); re-plan affected steps and re-run loop |
| Optional step cannot be done, others independent | Business isolation working | Mark `SKIPPED` with reason (legal terminal state); confirm remaining steps still build/test; record in ledger |
| Skipping an earlier step breaks others / step needs later step to compile | Business isolation violation | Return to Step 0: make coupled change atomic in one step, remove backward dependency, or declare dependency group and re-verify |
| Code-change step has empty diff | Missed deliverable | FAIL, never treat as `no-code`; re-dispatch with clearer brief |
| Investigation/analysis/decision step has no code changes | No-code task | Declared `no-code`: no snapshot/OCR/commit; verify deliverable/evidence; record `no-code-change`; close normally |
| Workspace changed after snapshot | Snapshot drift | Snapshot is immutable (candidate commit), so review is still valid for that commit; before commit verify workspace tree == candidate tree. If mismatch, PASS is void → re-snapshot and re-review |
| `HEAD^{tree}` != `candidate_tree_hash` or `HEAD^` != `step_base_commit` after `gac` (e.g. commit hook changed files) | Committed tree differs from reviewed tree | Mark `needs_recovery`; bad commit must NOT be pushed; keep original `step_base_commit`; review range `step_base..HEAD` or `vsl recover --soft-reset` → re-snapshot → re-review → new commit. Do not advance |
| OCR confirms blocking issue / criteria fail | Normal loop | `Verdict: FAIL`, blocking items verbatim in next brief → fix → new snapshot → new `review_id` → re-review |
| Workspace scan before/after hash differs during OCR | Not the review path anymore | Review uses range `step_base..candidate_commit`; workspace changes cannot alter reviewed objects. Just ensure workspace == candidate before commit |
| `ocr` CLI missing / native provider LLM error | OCR environment issue | Never PASS; ask user consent to install `npm i -g @alibaba-group/open-code-review` or switch to `open-code-review-delegate`; else BLOCKED |
| OCR coverage incomplete / skipped files | Coverage gate | Skipped files affecting acceptance must be manually reviewed with recorded evidence; otherwise BLOCKED (no PASS) |
| OCR comment false positive | False positive | Discard with counter-evidence; keep raw report |
| Tests/config/fixtures modified by executor | Separate review required | Review test diff separately; no skipped/removed/weakened assertions; run baseline tests from `step_base` against candidate; out-of-scope/weakened → FAIL |
| Executor modified frozen harness | Tampering | Hash mismatch → FAIL/invalid verification; restore trusted harness copy and re-run |
| Later step breaks previously accepted step | Cross-step regression | Step 2d identifies affected steps and re-runs their independent acceptance checks; FAIL until fixed. Final integration also re-verifies all |
| Final integration acceptance fails (invariant, regression, OCR range, verbatim request) | Final gate failure | Fix via loop (new snapshot/OCR/verify/commit), consuming task retry budget; re-run final acceptance; budget exhausted → BLOCKED |
| Task retry budget exhausted (per-step + final loop) | Bounded retry violation | Stop, mark BLOCKED, report attempts/evidence/user decision; never loosen criteria |
| `gac` no changes / no TTY / model or auth error | Commit failure | Confirm step diff exists; non-interactive uses `-y`; check `gac config`; step not closed, retry/report |
| `gac` merge/rebase guard / pre-commit hook failure | Commit blocked | Resolve per user intent; fix hook; never `--force`/`--no-verify` on your own. Hooks that change files → tree mismatch → `needs_recovery` |
| Push fails (only if user explicitly asked) | Optional delivery failure | Commit already closed; report push failure and retry steps (`git push`, upstream). Never force-push without explicit request |
| Ledger/stale chat state after resume | Recovery | Run `vsl status`; reconcile HEAD/workspace/candidate hashes with Git; trust Git state over notes; continue from reported next action |

## 2. Retry limit and blocker reporting

- **Task-level retry budget** (default 12 snapshot rounds, configurable in `vsl init`) covers all steps and the final integration fix loop. Suggested 3 rounds per step within it.
- Each retry must bring new information; repeated identical failures → analyze root cause, don't loop mechanically.
- On exhaustion → BLOCKED report:

```
Blocked: Step N (round R/B) not PASS
- Frozen criteria: <file + hash>
- Attempts: round 1 <approach> → FAIL <blocking>; ...
- Current evidence: snapshots (step_base/candidate/tree/review_id), OCR report path, command output
- Suggestion: <user decision needed / split step / clarify requirement>
```

Forbidden: loosening criteria, skipping OCR, flipping FAIL to PASS, merging into the next step, silently dropping requirements, ignoring tree/parent mismatch.

## 3. Task types and responsibility mapping

| Task type | Executor | OCR + main agent verification | Evidence |
|---|---|---|---|
| Feature / bugfix | Code + self-test | Candidate snapshot; OCR range review; criteria, harness + baseline tests (against candidate), test-change review, affected steps re-verified | Snapshot hashes, test output, diff, OCR report |
| Investigation / locate issue (`no-code`) | Conclusions + evidence | `no-code-change`: no OCR/commit; main agent checks references and reproduces key observations | File refs, command output |
| Refactor | Restructure + tests | Snapshot; OCR review; behavior unchanged (tests green), conventions, no out-of-scope edits, affected steps re-verified | Snapshot, tests, diff stats, OCR |
| Docs / design (workspace changes, `code`) | Produce docs | Snapshot; OCR review if applicable; criteria checked, examples runnable; commit via gac | Docs paths, example output, snapshot |
| Code review request (`no-code`) | First reviewer issues + evidence | Main agent verifies each issue; OCR optional second opinion on existing diff | file:line, reproduction |
| Data / config changes | Scripts/changes | Snapshot; OCR review; scope, rollback, isolated verification | Command output, diff, snapshot |

Principle: executor and verifier (OCR + main agent) are never the same party. `no-code` steps are declared up front so they never deadlock.

## 4. Requirement changes mid-task

- On user change: stop, update remaining steps/criteria with recorded reason and new criteria hash; keep valid PASS records; re-run affected steps.
- Contradictory requirements: clarify with user; do not choose silently.
- Never lower criteria to pass; any change is recorded with its source and user confirmation.

## 5. Full example

Task: add `--json` output to a CLI tool.

### Step 0 — gate, freeze, isolated breakdown

- Verbatim request recorded; traceability: `--json` option → step 1; JSON output → step 2; help/docs → step 3 (optional).
- `task_base_commit` recorded; Global Invariants: full pytest green; default output unchanged; scope limited to `src/cli/**`, `tests/**`, `README.md`.
- Criteria frozen + hashed; baseline at `task_base_commit`: 48 passed (harness outside repo hashed); `vsl init` + `vsl freeze` for each step.
- Step isolation: step 1 flag parsing alone; step 2 output layer gated behind `--json`; step 3 docs-only, skipping it leaves steps 1–2 working.

### Step 1 (PASS)

- `vsl freeze --step 1 ...`; dispatch brief (scope `src/cli/args.py`, `tests/test_cli_args.py`, no commit/push/OCR/test weakening).
- Executor returns changes + tests (no commit).
- `vsl snapshot --step 1` → candidate commit + detached worktree + tree hash.
- `vsl review --step 1` → `ocr review --from step_base --to candidate_commit --output report --background "<verbatim + criteria>"`; read full report, verify comments.
- Main agent checks criteria, runs harness in candidate worktree, extracts baseline tests from `step_base` and runs against candidate, reviews test diff separately, checks out-of-scope/affected steps, records L2 isolation.
- `vsl verify --step 1 --pass --evidence ... --ocr-verified ... --coverage-ok ...`; `vsl commit --step 1` runs `gac -y` and verifies `HEAD^{tree} == candidate_tree_hash`, `HEAD^ == step_base`. No push.

### Step 2 (FAIL → loop)

- Round 1: executor implements success path only → snapshot → OCR range review; main agent finds failure path still prints plain text (`src/cli/main.py:87`, repro `cli --json --bad-input`) → `vsl verify --fail`; no commit.
- Blocking item verbatim in round 2 brief; executor fixes error branch; `vsl snapshot` (new candidate, round=2), `vsl review` (new `review_id`), re-verify criteria, tests, test changes, impacted steps → `vsl verify --pass` → `vsl commit` (tree/parent verified).
- If during commit a hook modified files: `vsl` marks `needs_recovery`, refuses success; not pushed; keep `step_base`; `vsl recover --step 2 --soft-reset` → snapshot → review full diff → verify → commit again.

### Step 3 (optional SKIPPED)

- If docs are not required now: `vsl skip --step 3 --reason "docs deferred"` → `skipped` terminal state; steps 1–2 remain green.

### Step 4 — mandatory final integration acceptance

- `vsl finalize-ocr` → OCR range `task_base_commit..HEAD`, full read + verify comments.
- Check Global Invariants (pytest all green, default behavior unchanged, scope hygiene); cumulative regression (harness + baseline tests on final HEAD); re-verify all steps / affected steps; re-read verbatim user request; isolation check (skipping docs leaves CLI working).
- `vsl finalize --evidence ... --ocr-verified --invariants-ok --regression-ok --requirement-checked --isolation-checked`.
- Summarize: per-step PASS evidence, snapshots/review ids, OCR report paths, commits, invariant/regression results, requirement check, open risks. Push only if user asked.

## 6. Cheat sheet

### v sl (scripts/vsl.py)
```bash
py scripts/vsl.py init [--task-base HEAD] [--retry-budget 12]
py scripts/vsl.py freeze --step 1 --criteria crit.md --type code --harness /path/harness [--optional]
py scripts/vsl.py snapshot --step 1
py scripts/vsl.py review --step 1 --background "<verbatim request + criteria>"
py scripts/vsl.py verify --step 1 (--pass|--fail) --evidence ev.md [--ocr-verified --criteria-passed --tests-passed --test-changes-reviewed --impact-reverified --coverage-ok --invariants-ok]
py scripts/vsl.py commit --step 1
py scripts/vsl.py recover --step 1 --soft-reset
py scripts/vsl.py skip --step 3 --reason ... | block --step 1 --reason ...
py scripts/vsl.py finalize-ocr --background "..."
py scripts/vsl.py finalize --evidence ev.md --ocr-verified --invariants-ok --regression-ok --requirement-checked --isolation-checked
py scripts/vsl.py status [--json]
```

### Snapshot (manual)
```bash
STEP_BASE=$(git rev-parse HEAD)
IDX=$(mktemp); GIT_INDEX_FILE="$IDX" git read-tree HEAD; GIT_INDEX_FILE="$IDX" git add -A
CANDIDATE_TREE_HASH=$(GIT_INDEX_FILE="$IDX" git write-tree); rm -f "$IDX"
CANDIDATE_COMMIT=$(git commit-tree "$CANDIDATE_TREE_HASH" -p "$STEP_BASE" -m "vsl candidate")
git worktree add --detach <path> "$CANDIDATE_COMMIT"
```

### OCR
- Workspace not used for review. Range: `ocr review --audience agent --analysis --format json --from <step_base> --to <candidate_commit> --output <report> --background "<context>"`; final range: `--from <task_base_commit> --to HEAD`.
- Read report fully; never `head`/`tail`. Coverage gate: all files reviewed or manually reviewed, else BLOCKED.
- Delegate mode: `ocr delegate preview --format json` → `ocr delegate rule --format json <paths...>` → host-model review (user consent to switch).

### gac / git
- Commit: `gac -y` (never `gac -y --push`; never `--force`/`--no-verify` without explicit user consent).
- After commit: `git rev-parse HEAD^{tree}` == candidate tree; `git rev-parse HEAD^` == step_base.
- Push only if user asked, via separate `git push` after verification.
- Baseline tests: extract from `step_base` into candidate worktree and run against candidate; don't rely on old checkout only.
