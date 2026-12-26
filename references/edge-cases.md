# Edge Cases, Failure Handling, and Full Example

This file accompanies [SKILL.md](../SKILL.md), covering unexpected situations mid-loop and role mapping for different task types.

## Contents

- [1. Failure classification and handling](#1-failure-classification-and-handling)
- [2. Retry limit and blocker reporting](#2-retry-limit-and-blocker-reporting)
- [3. Task types and responsibility mapping](#3-task-types-and-responsibility-mapping)
- [4. Requirement changes mid-task](#4-requirement-changes-mid-task)
- [5. Full example](#5-full-example)
- [6. OCR and gac troubleshooting & cheat sheet](#6-ocr-and-gac-troubleshooting--cheat-sheet)

## 1. Failure classification and handling

| Symptom | What it is | Handling |
|---|---|---|
| Execution agent errors out, times out, or is cancelled with no usable result | Delegation failure (not completion) | Read its output file / log; resume if the framework supports it, otherwise re-dispatch with a narrower scope; if still failing, report as a blocker |
| Requirement misunderstood / wrong target discovered at final check | Requirement gap from Step 0 | Stop; re-confirm requirements with the user; update traceability matrix and frozen criteria (recorded as user-confirmed change); re-scope/re-plan affected steps and re-run the loop. Do not ship a process-complete but wrong result |
| Optional step cannot be completed, but other steps are independent | Business isolation working | Skip/omit the optional step; confirm remaining steps still build and pass tests; record the skip and reason in the ledger |
| A step leaves the repo broken without a later step / skipping an earlier step breaks others | Business isolation violation | Redraw the breakdown during Step 0 (or return to Step 0 if detected later): merge coupled changes atomically into one step, remove backward-pointing dependencies, or declare an explicit dependency group and re-verify |
| OCR confirms blocking issues / acceptance criteria fail | Normal loop | Main agent issues `Verdict: FAIL`, attaches blocking items verbatim (with file:line and reproduction) to the next execution brief → execute → new snapshot → re-run OCR review and verify |
| Code-change step ends with empty diff | Executor delivered nothing | FAIL; re-dispatch with clearer brief. Never treat as `no-code-change` |
| Investigation / analysis / decision step produces no code changes | No-code-change task | Explicit `no-code-change` path: do not run OCR workspace review or gac; verify deliverable / evidence, record `no-code-change`, close step. Prevents deadlock |
| Workspace content changed after snapshot / during or after OCR review | Stale snapshot / invalid PASS | Original review is invalid; capture a new snapshot, generate a new `review_id`, re-run OCR review and re-adjudicate |
| `git rev-parse HEAD^{tree}` != `candidate_tree_hash` after `gac` commit (e.g. commit hook modified files) | Committed tree differs from reviewed tree | PASS is invalid; freeze the new state, re-run OCR review, re-adjudicate, and only then complete the commit (new commit or amend per situation) |
| OCR cannot run, or coverage is incomplete and affected files were not manually checked | Invalid review | **Never treat as PASS**; resolve environment issues and re-run OCR, or manually check affected files' diffs and note it in the record; if environment issues cannot be resolved, report a blocker |
| `ocr` CLI not installed / not found | Missing OCR environment | **Never treat as PASS**; with user consent run `npm i -g @alibaba-group/open-code-review`; if installation is not allowed, report a blocker |
| `ocr review` LLM connection failure / provider not configured | Native OCR mode unavailable | Troubleshoot per the open-code-review skill (`ocr config provider` / `ocr llm test`); with user consent switch to the `open-code-review-delegate` skill; never silently skip |
| OCR coverage incomplete / large files skipped | Gap in review | Record skip reasons; the main agent manually checks the diff of files affecting this step's acceptance and notes it in the record; never count unreviewed files as reviewed |
| An OCR comment is a false positive | False positive | Discard with counter-evidence; do not make it a blocking item; keep the original report in the ledger |
| An OCR comment is confirmed blocking | Normal loop | Add to blocking items, `Verdict: FAIL` with file:line and reproduction; after fix, new snapshot and re-run OCR next round |
| Execution agent modifies tests / test config / fixtures | Test modification requires separate review | Review the test diff separately: no skipped tests, removed/softened assertions, or loosened tolerances; run baseline tests from `base_commit` against the candidate; out-of-scope or weakening test changes → FAIL |
| Execution agent modifies frozen acceptance harness (outside repo) | Tampering with verification | Harness hash mismatch → FAIL / invalid verification; restore the frozen harness from the trusted copy and re-run |
| Later step breaks a previously accepted step | Regression across steps | During Step 2d identify affected earlier steps and re-run their independent acceptance verification; FAIL the later step until fixed, or fix and re-verify both steps. Also covered in mandatory final integration acceptance |
| Final integration acceptance fails (Global Invariant, cumulative regression, OCR range review, or verbatim requirement check) | Final gate failure | Do not deliver; run the loop (execute → new snapshot → OCR review → commit) for the fix, re-run final integration acceptance until PASS |
| After review, a user requirement outside the acceptance criteria is found missing | Gap in acceptance criteria | Return to Step 0: add the missing requirement as a new step (or revise criteria with recorded user confirmation), re-run the loop; do not verbally declare completion |
| Execution agent modified files out of scope | Out-of-scope edits | Main agent judges FAIL, requires the execution agent to revert out-of-scope changes and explain |
| Executor conflicts with OCR / acceptance evidence | Evidence wins | Main agent checks the evidence itself (read code / reproduce); never overturn evidence with "the executor says it's fine" |
| Review conclusion is "uncertain / possibly an issue" | Not passed | Treat as FAIL / incomplete: gather more evidence and give a clear verdict |
| `gac` nothing to commit / no TTY / model or auth failed | Commit failure | Confirm this step's changes exist in the working tree; add `-y` when no TTY; check `gac config` provider / model / apiKey; failure does not close the step, fix and retry |
| `gac` hits merge / rebase guard | Safety guard interception | Finish the merge / rebase per user intent first; never use `--force` on your own |
| `gac` blocked by pre-commit hook | Commit not completed | Fix the hook error and retry; never use `--no-verify` on your own. Note hooks that modify files change the tree hash → PASS invalid, re-review |
| Push fails (only relevant if user explicitly asked to push) | Optional step failure | Commit is already done and the step is closed; report push failure separately with retry steps (`git push`, set upstream, pull/rebase). Never force-push without explicit user request. When push was not requested, ignore |

## 2. Retry limit and blocker reporting

- Suggest at most **3 rounds** per step (execute → snapshot + OCR review & adjudication counts as one round); simple tasks can use 2 rounds, complex tasks up to 5; write the chosen limit in the plan.
- Each retry must bring **new information**: new blocking evidence, a new fix attempt, or a clarification of requirements. If the same failure repeats unchanged → stop immediately and analyze the root cause; do not retry mechanically.
- If still not PASS at the limit, stop the loop and give the user a structured report:

```
Blocked: Step N still fails review after 3 rounds
- Acceptance criteria (frozen): <this step's criteria>
- Attempts:
  1. Round 1: <approach> → review FAIL: <blocking items>
  2. Round 2: <approach> → review FAIL: <blocking items>
  3. Round 3: <approach> → review FAIL: <blocking items>
- Current evidence: <snapshot base/candidate/review_id, OCR report, command output, file path>
- Suggestion: <point needing user decision / which criterion to relax / how to split the step>
```

- Forbidden "escape" tricks: loosening or rewriting acceptance criteria, skipping OCR review, flipping FAIL to PASS, merging into the next step to "verify together", silently dropping a requirement, ignoring a tree-hash mismatch.

## 3. Task types and responsibility mapping

| Task type | What the execution agent does | What OCR + main agent verify | Evidence form |
|---|---|---|---|
| Implement feature / fix bug | Code, run self-tests | Snapshot; OCR reviews the diff (comments verified one by one); check each frozen criterion, run independent + baseline tests, review test changes separately, re-verify affected steps | Snapshot hashes, test output, diff, file:line, OCR report |
| Investigate / locate issue (no code change) | Provide conclusions and evidence | `no-code-change`: no OCR/commit; main agent independently checks conclusions: open cited files, reproduce key observations, look for counterexamples | File references, command output, repro steps |
| Refactor | Restructure per constraints, run tests | Snapshot; OCR reviews diff; behavior unchanged (tests all green), conventions met, no out-of-scope edits, affected steps re-verified | Snapshot hashes, test output, diff stats, OCR report |
| Docs / design docs (workspace changes) | Produce documents | Snapshot; OCR review (if applicable); check against frozen criteria, verify examples runnable, no contradictions; commit via gac | Doc paths, citation / example output, snapshot |
| Code review request (no code change) | Executor = first reviewer (issue list with evidence) | `no-code-change`: OCR may still be run as an optional second opinion on existing diff; main agent verifies each issue | file:line, reproduction |
| Data / config changes | Produce scripts or changes | Snapshot; OCR reviews diff; check change scope, rollback safety, verify in isolated environment | Command output, diff, snapshot |

Principle: The executor and the reviewer (OCR + main-agent verification) **must not be the same party**; whatever the executor does, the reviewer checks adversarially. No-code-change steps are explicitly declared in Step 0 so they never deadlock on OCR/commit.

## 4. Requirement changes mid-task

- If the user changes requirements mid-way: stop, let the main agent update remaining steps and acceptance criteria and record why; keep PASS records for completed steps that remain valid; re-run the loop for affected steps.
- If the execution / review finds the original requirement itself contradictory: do not pick a direction on your own; clarify with the user before setting criteria.
- Never quietly lower acceptance criteria to "make review pass" — any criteria change must be explicitly recorded with its source (user changed requirements / main agent found original criteria untestable), and the frozen criteria hash updated with a recorded reason.

## 5. Full example

Task: "Add a `--json` output option to a CLI tool". Main agent breakdown:

### Step 0: Requirements gate, freeze, and isolated breakdown

- Verbatim requirement recorded; traceability matrix: `--json` option → step 1; JSON output behavior → step 2; help/docs → step 3. No assumptions requiring confirmation.
- Global Invariants: `pytest` all green; existing CLI behavior unchanged without `--json`; no changes outside `src/cli/**`, `tests/**`, `README.md`.
- Frozen criteria per step (hashes recorded); baseline test run at `base_commit`: `pytest` 48 passed; independent acceptance harness created under `/tmp/acceptance-harness/` (hash recorded).

| Step | Goal | Frozen acceptance criteria | Isolation |
|---|---|---|---|
| 1 | Argument layer supports `--json` | `parse_args(["--json"])` yields `json=True`; without it still `False`; `pytest tests/test_cli_args.py` all green | Own flag parsing only; no dependency on later serialization |
| 2 | Output layer serializes JSON | Success outputs a valid JSON object with `status`, `items`; failure still outputs `{"error": ...}` with non-zero exit code; related unit tests all green | Behavior switch scoped to `--json`; default output untouched |
| 3 | Help and docs (optional, no behavior dependency) | `--help` lists `--json`; README adds an example whose command actually runs | Docs only; skipping it does not break steps 1–2 |

### Step 1 (PASS example)

- Main agent dispatches execution brief: only modify `src/cli/args.py`, `tests/test_cli_args.py`; frozen criteria as above; verification command `pytest tests/test_cli_args.py`.
- Execution agent delivers: 2 files changed, 12 tests passed (no commit; changes left in working tree).
- Main agent captures snapshot (`base_commit`, `candidate_tree_hash`), runs `ocr review --audience agent --analysis --format json --output <tmp> --background "..."`, reads full report and verifies comments; checks criteria + runs `pytest tests/test_cli_args.py` and the independent harness in person; reviews test changes separately; checks diff only touches in-scope files.
- Main agent produces adjudication `Verdict: PASS` with per-item evidence, snapshot binding, OCR summary; runs `gac -y`, verifies `git rev-parse HEAD^{tree}` equals `candidate_tree_hash`, records commit/tree hash in ledger → proceed to Step 2.

### Step 2 (FAIL → loop example)

- Round 1 execution: implements `--json` success path; self-tests pass.
- Round 1 review: main agent captures snapshot, runs OCR review and verifies comments; success path meets criteria, but failure path still prints plain text `Error: ...`, violating "output JSON error with non-zero exit code on failure" → `Verdict: FAIL`, blocking item: `src/cli/main.py:87 error path prints plain text — repro: cli --json --bad-input`. Not PASS, no commit.
- Main agent attaches the blocking item verbatim to round 2 execution brief (scope limited to `src/cli/main.py` error branch); execution agent fixes and re-runs unit tests.
- Round 2 review: new snapshot + new `review_id`, re-run OCR review + verify comments + re-run commands and independent harness + check failure-path JSON and exit code + check out-of-scope edits and test changes → `Verdict: PASS`.
- Main agent runs `gac -y`, verifies committed tree hash equals `candidate_tree_hash`, records evidence → proceed to Step 3.

### Step 3 (no-code-change example)

- If a step were pure investigation (e.g. "report which CLI entrypoint handles errors"), it produces no workspace diff; main agent records `no-code-change`, verifies the report and evidence directly, skips OCR/commit (no deadlock), and closes the step.

### Step 4 (mandatory final integration acceptance)

- After all steps PASS, main agent runs final integration acceptance:
  - Re-reads the verbatim user request;
  - Checks all Global Invariants (`pytest` all green, default behavior unchanged, scope hygiene);
  - Runs cumulative regression (independent harness + baseline tests) and re-verifies all steps / every step affected by later changes;
  - Runs OCR range review: `ocr review --audience agent --analysis --format json --from <base_commit> --to HEAD --output <tmp> --background "<overall context>"`, reads in full and verifies comments;
  - Confirms step isolation: omitting optional Step 3 docs leaves steps 1–2 working.
- Main agent summarizes: PASS evidence per step, OCR summaries and report paths, commit hashes / branch, Global Invariant and regression results, requirement traceability check, changed files, non-blocking suggestions; working tree clean; every delegation concluded.

## 6. OCR and gac troubleshooting & cheat sheet

### Snapshot

```bash
BASE_COMMIT=$(git rev-parse HEAD)
IDX=$(mktemp)
GIT_INDEX_FILE="$IDX" git read-tree HEAD
GIT_INDEX_FILE="$IDX" git add -A
CANDIDATE_TREE_HASH=$(GIT_INDEX_FILE="$IDX" git write-tree)
rm -f "$IDX"
# after commit:
git rev-parse HEAD^{tree}   # must equal $CANDIDATE_TREE_HASH
```

### OCR

- Native review (workspace): `ocr review --audience agent --analysis --format json --output <temp file> --background "<verbatim request + step goal + criteria>"`
- Branch range (mandatory final integration): add `--from <base_commit> --to HEAD`; single commit: `--commit <sha>`.
- For long output write to `--output` and read in full; never truncate with `head` / `tail`.
- Delegate mode: `ocr delegate preview --format json` → `ocr delegate rule --format json <paths...>` → review the diff with the host model.
- CLI install: `npm i -g @alibaba-group/open-code-review` (requires user consent).

### gac

- Commit: `gac -y` (push is NOT required; `gac -y --push` only when the user explicitly asks to push).
- Scripted: `gac -y --json` (stdout is JSON only; fields include `messages` / `committed` / `uncommitted` / `pushed` / `skippedReason` / `error`).
- Preview only: `gac --dry-run`; local heuristic fallback: `--fallback` (for retry use).
- Safety red lines: never use `--force` (merge / rebase guard) or `--no-verify` (skip hooks) on your own; force-push requires explicit user request.
- After commit verify: `git rev-parse HEAD^{tree}` equals `candidate_tree_hash`; `git log -1 --oneline` confirms the commit. If the user asked to push, also verify `git status -sb` and `git rev-list @{u}..HEAD` empty.

### Independent acceptance tests & test change review

- Freeze acceptance harness outside the repo (or read-only), record file paths and hashes; the execution agent must not modify them.
- Record baseline test command/result at `base_commit`; during review run both the harness and baseline tests.
- For any test-file diff: inspect separately; run baseline tests from `base_commit` against the candidate; reject skipped, deleted, or weakened assertions.
