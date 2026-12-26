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
| OCR confirms blocking issues / acceptance criteria fail | Normal loop | Main agent issues `Verdict: FAIL`, attaches blocking items verbatim (with file:line and reproduction) to the next execution brief → execute → re-run OCR review and verify |
| OCR cannot run, or coverage is incomplete and affected files were not manually checked | Invalid review | **Never treat as PASS**; resolve environment issues and re-run OCR, or manually check affected files' diffs and note it in the record; if environment issues cannot be resolved, report a blocker |
| `ocr` CLI not installed / not found | Missing OCR environment | **Never treat as PASS**; with user consent run `npm i -g @alibaba-group/open-code-review`; if installation is not allowed, report a blocker |
| `ocr review` LLM connection failure / provider not configured | Native OCR mode unavailable | Troubleshoot per the open-code-review skill (`ocr config provider` / `ocr llm test`); with user consent switch to the `open-code-review-delegate` skill; never silently skip |
| OCR coverage incomplete / large files skipped | Gap in review | Record skip reasons; the main agent manually checks the diff of files affecting this step's acceptance and notes it in the record; never count unreviewed files as reviewed |
| An OCR comment is a false positive | False positive | Discard with counter-evidence; do not make it a blocking item; keep the original report in the ledger |
| An OCR comment is confirmed blocking | Normal loop | Add to blocking items, `Verdict: FAIL` with file:line and reproduction; after fix, re-run OCR next round |
| After review, a user requirement outside the acceptance criteria is found missing | Gap in acceptance criteria | Return to Step 0: add the missing requirement as a new step (or revise the current step's criteria and record why), re-run the loop; do not verbally declare completion |
| Execution agent modified files out of scope | Out-of-scope edits | Main agent judges FAIL, requires the execution agent to revert out-of-scope changes and explain |
| Executor conflicts with OCR / acceptance evidence | Evidence wins | Main agent checks the evidence itself (read code / reproduce); never overturn evidence with "the executor says it's fine" |
| Review conclusion is "uncertain / possibly an issue" | Not passed | Treat as FAIL / incomplete: gather more evidence and give a clear verdict |
| `gac` nothing to commit / no TTY / model or auth failed | Commit failure | Confirm this step's changes exist in the working tree; add `-y` when no TTY; check `gac config` provider / model / apiKey; failure does not close the step, fix and retry |
| `gac` hits merge / rebase guard | Safety guard interception | Finish the merge / rebase per user intent first; never use `--force` on your own |
| `gac` committed but push failed / non-fast-forward / no upstream | Partial completion | Mark ledger "committed, pending push"; do not re-commit, retry with `git push`, set upstream with `git push -u origin <branch>`, or pull/rebase first; never force-push (unless user explicitly asks); if still failing, report a blocker |
| `gac` blocked by pre-commit hook | Commit not completed | Fix the hook error and retry; never use `--no-verify` on your own |

## 2. Retry limit and blocker reporting

- Suggest at most **3 rounds** per step (execute → OCR review & adjudication counts as one round); simple tasks can use 2 rounds, complex tasks up to 5; write the chosen limit in the plan.
- Each retry must bring **new information**: new blocking evidence, a new fix attempt, or a clarification of requirements. If the same failure repeats unchanged → stop immediately and analyze the root cause; do not retry mechanically.
- If still not PASS at the limit, stop the loop and give the user a structured report:

```
Blocked: Step N still fails review after 3 rounds
- Acceptance criteria: <this step's criteria>
- Attempts:
  1. Round 1: <approach> → review FAIL: <blocking items>
  2. Round 2: <approach> → review FAIL: <blocking items>
  3. Round 3: <approach> → review FAIL: <blocking items>
- Current evidence: <OCR report / command output / file path>
- Suggestion: <point needing user decision / which criterion to relax / how to split the step>
```

- Forbidden "escape" tricks: loosening or rewriting acceptance criteria, skipping OCR review, flipping FAIL to PASS, merging into the next step to "verify together", silently dropping a requirement.

## 3. Task types and responsibility mapping

| Task type | What the execution agent does | What OCR + main agent verify | Evidence form |
|---|---|---|---|
| Implement feature / fix bug | Code, run self-tests | OCR reviews the diff (comments verified one by one) + check each criterion, re-run tests, check out-of-scope edits and regressions | Test output, diff, file:line, OCR report |
| Investigate / locate issue | Provide conclusions and evidence (no code change in this step) | OCR reviews any changes + main agent independently checks conclusions: open cited files, reproduce key observations, look for counterexamples | File references, command output, repro steps |
| Refactor | Restructure per constraints, run tests | OCR reviews diff + behavior unchanged (tests all green), conventions met, no out-of-scope edits | Test output, diff stats, OCR report |
| Docs / design docs | Produce documents | OCR review (if applicable) + check against requirements item by item, verify examples runnable, no contradictions | Doc paths, citation / example output |
| Code review request | Executor = first reviewer (issue list with evidence) | OCR provides independent comments; main agent verifies each issue's validity and checks for false positives | file:line, reproduction |
| Data / config changes | Produce scripts or changes | OCR reviews diff + check change scope, rollback safety, verify in isolated environment | Command output, diff |

Principle: The executor and the reviewer (OCR + main-agent verification) **must not be the same party**; whatever the executor does, the reviewer checks adversarially.

## 4. Requirement changes mid-task

- If the user changes requirements mid-way: stop, let the main agent update remaining steps and acceptance criteria and record why; keep PASS records for completed steps that remain valid; re-run the loop for affected steps.
- If the execution / review finds the original requirement itself contradictory: do not pick a direction on your own; clarify with the user before setting criteria.
- Never quietly lower acceptance criteria to "make review pass" — any criteria change must be explicitly recorded with its source (user changed requirements / main agent found original criteria untestable).

## 5. Full example

Task: "Add a `--json` output option to a CLI tool". Main agent breakdown:

### Step 0: Breakdown

| Step | Goal | Acceptance criteria |
|---|---|---|
| 1 | Argument layer supports `--json` | `parse_args(["--json"])` yields `json=True`; without it still `False`; `pytest tests/test_cli_args.py` all green |
| 2 | Output layer serializes JSON | Success outputs a valid JSON object with `status`, `items`; failure still outputs `{"error": ...}` with non-zero exit code; related unit tests all green |
| 3 | Help and docs | `--help` lists `--json`; README adds an example whose command actually runs |

### Step 1 (PASS example)

- Main agent dispatches execution brief: only modify `src/cli/args.py`, `tests/test_cli_args.py`; criteria as above; verification command `pytest tests/test_cli_args.py`.
- Execution agent delivers: 2 files changed, 12 tests passed (no commit; changes left in working tree).
- Main agent runs `ocr review --audience agent --analysis --format json --output <tmp> --background "..."` itself, reads full report and verifies comments; then checks criteria + runs `pytest tests/test_cli_args.py` in person + checks diff only touches in-scope files.
- Main agent produces adjudication `Verdict: PASS` with per-item evidence and OCR summary, records in ledger; then runs `gac -y --push`, verifies `git log -1` and `git status -sb` show pushed (commit hash / branch recorded) → proceed to Step 2.

### Step 2 (FAIL → loop example)

- Round 1 execution: implements `--json` success path; self-tests pass.
- Round 1 review: main agent runs OCR review and verifies comments; success path meets criteria, but failure path still prints plain text `Error: ...`, violating "output JSON error with non-zero exit code on failure" → `Verdict: FAIL`, blocking item: `src/cli/main.py:87 error path prints plain text — repro: cli --json --bad-input`. Not PASS, no commit or push.
- Main agent attaches the blocking item verbatim to round 2 execution brief (scope limited to `src/cli/main.py` error branch); execution agent fixes and re-runs unit tests.
- Round 2 review: main agent re-runs OCR review + verifies comments + re-runs commands + checks failure-path JSON and exit code + checks out-of-scope edits → `Verdict: PASS`.
- Main agent runs `gac -y --push` to commit and push, verifies commit hash / upstream sync, records evidence → proceed to Step 3.

### Step 3 (wrap-up)

- After all steps PASS, run a final integration review (main agent runs OCR branch-range review and verifies in person): `ocr review --audience agent --analysis --format json --from <base ref> --to HEAD --output <tmp> --background "<overall context>"`, verifying the overall goal (success / failure `--json` behavior, help and README example consistent, existing behavior not regressed); if issues → fix → re-review → `gac -y --push`.
- Main agent summarizes: PASS evidence per step, OCR summaries and report paths, commit hashes / pushed branch, changed files, non-blocking suggestions; confirm working tree clean and `git rev-list @{u}..HEAD` empty; verify all delegations have conclusions.

## 6. OCR and gac troubleshooting & cheat sheet

### OCR

- Native review (workspace): `ocr review --audience agent --analysis --format json --output <temp file> --background "<step goal + requirements + key acceptance criteria>"`
- Branch range (final integration): add `--from <base ref> --to HEAD`; single commit: `--commit <sha>`.
- For long output write to `--output` and read in full; never truncate with `head` / `tail`.
- Delegate mode: `ocr delegate preview --format json` → `ocr delegate rule --format json <paths...>` → review the diff with the host model.
- CLI install: `npm i -g @alibaba-group/open-code-review` (requires user consent).

### gac

- Commit and push whole work tree: `gac -y --push`; staged only: `git add <this step's files>` then `gac -s -y --push`.
- Scripted: `gac -y --push --json` (stdout is JSON only; fields include `messages` / `committed` / `uncommitted` / `pushed` / `skippedReason` / `error`).
- Preview only: `gac --dry-run`; local heuristic fallback: `--fallback` (for retry use).
- Safety red lines: never use `--force` (merge / rebase guard) or `--no-verify` (skip hooks) on your own; force-push requires explicit user request.
- After push verify: `git log -1 --oneline`, `git status -sb`, `git rev-list @{u}..HEAD` (should be empty).
