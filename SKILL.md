---
name: verified-step-loop
description: Framework-agnostic looped execution and verification workflow (works with pi, Claude Code, Codex, and any agent framework). Break work into ordered steps; each step runs a closed loop of "main agent plans and dispatches -> execution agent implements -> OCR performs independent review -> main agent verifies and adjudicates". Proceed to the next step only when the main agent confirms PASS after verifying OCR comments against the acceptance criteria; on FAIL, send evidence back to the execution agent, fix, and re-run OCR review until it passes. After PASS, use gac to generate a Conventional Commit and commit + push. Use for tasks that need stepwise delivery and per-step verification. Trigger when the user asks for "looped execution verification", "step-by-step verification", "verify each step before moving on", "step by step verify", "one loop per step", or when a task has multiple verifiable stages and the framework supports subagents — even if the user does not explicitly say "loop verification".
---

# Looped Execution & Verification (Main → Execute → OCR Review → Adjudicate → PASS before next step)

**Core mechanism**: Every step runs a closed loop: "main agent plans and dispatches → execution agent implements → OCR performs independent review → main agent verifies and adjudicates". OCR is the independent reviewer (a separate model / provider, sharing no execution context) and replaces a traditional verification subagent. The main agent runs OCR, verifies every OCR comment one by one, checks the acceptance criteria personally, and issues a Verdict. After **PASS**, the main agent commits and pushes with `gac`, then proceeds to the next step. On **FAIL**, evidence goes back to the execution agent for a fix, then OCR review runs again, looping until PASS (or stopping and reporting once the retry limit is reached).

This skill defines **process and responsibilities** only and is not tied to any framework's tool names. Review and commit use two cross-framework CLIs: OCR (`open-code-review`) and `gac`. See "Execution Form Adaptation" below for framework mapping.

## Iron Rules

1. **One loop per step**: Every step must pass Execute → OCR Review → Main-agent Verification & Adjudication → PASS before the next step. No merging, no skipping, no verbal exemptions.
2. **Separation of responsibilities**:
   - **Main agent**: breaks down work, writes acceptance criteria, dispatches work, runs OCR review, verifies OCR comments and acceptance criteria, adjudicates, maintains the ledger, and commits + pushes after PASS. Does not do the execution agent's work.
   - **Execution agent**: implements or investigates only this step and returns the changes with self-verification evidence. Does not review its own work, commit, or push.
   - **OCR review**: an independent model / provider reviews the diff and outputs claims to be verified. It is not a subagent, but it is independent of the executor.
   - Executors never self-review; OCR comments only count after the main agent verifies them; the main agent never skips OCR and approves directly.
3. **Criteria first, then dispatch**: Each step's acceptance criteria must be checkable and exhaustive. If you cannot write testable criteria, do not dispatch yet.
4. **Evidence-based adjudication**: PASS / FAIL must rest on verifiable evidence (OCR comment verification results, command output, test results, diff, file:line). "I think it's fine" is not a PASS.
5. **Independent context**: The execution subagent does not see the main agent's conversation history, so every brief must be self-contained (background, scope, acceptance criteria, paths, verification commands, previous failure evidence).
6. **No progress without PASS**: After FAIL, do not proceed to the next step and do not lower the acceptance criteria on your own.
7. **Review via OCR**: The review stage must invoke OCR (`open-code-review`, native `ocr review`; if native is unavailable, use `open-code-review-delegate` with user consent) on the step's changes. Every OCR comment is a claim to verify by reading code or reproducing; never treat it as a conclusion as-is, and never rely only on the executor's description.
8. **Commit only after PASS**: Only after Verdict = PASS does the main agent use `gac` to generate a Conventional Commit and commit + push (default `gac -y --push`). No commit or push before PASS; a failed commit or push does not close the step.

## Execution Form Adaptation: Probe Capabilities, Then Choose an Execution Form

Before starting, do a **capability probe** (record the conclusion in the plan): Can the current framework spawn a subagent with an independent context to act as the execution agent? Can tool permissions be restricted? How are results returned (sync / async wait / file / notification)?

Also probe the review and commit tools:

- **OCR**: If `ocr --version` works and a provider is configured (e.g. `~/.opencodereview/config.json` / `ocr config`) → use the native `open-code-review` skill (`ocr review`). If the `ocr` CLI is missing, ask the user for consent to install `npm i -g @alibaba-group/open-code-review`, or stop and report a blocker. If the native LLM connection fails, switch to the `open-code-review-delegate` skill with user consent (uses the host model, still requires the `ocr` CLI). Never silently skip OCR review.
- **gac**: `gac --version` and `gac config` work; confirm the repo has a remote and the current branch has an upstream (`git remote -v` / `git status -sb`). `gac -y --push` is an unattended pipeline specified by the user, so non-interactive commits are allowed.
- **Review needs no subagent**: OCR fills the independent reviewer role; the main agent runs it directly and verifies results. No "verifier agent" is dispatched.

Choose the execution form based on how the execution agent gets an independent context:

| Form | Criteria | Approach |
|---|---|---|
| **A. Execution subagent** | Can spawn an independent-context subagent with write + command tools | Dispatch execution subagent → main agent runs OCR review and verifies/adjudicates → after PASS, gac commit + push |
| **B. Independent session / one-shot call** | No role-based subagent, but the framework can open a clean context (new session, headless, separate process) | Use an independent session as the execution agent; main agent runs OCR review, verifies/adjudicates, and runs gac |
| **C. Single-agent execution** | Neither subagents nor independent contexts available | Main agent executes the step itself (note "single-agent execution"), then switches to reviewer perspective: run OCR, verify every comment, re-run verification in person → after PASS, gac commit + push |

Common framework mapping (examples only; tool names change across versions — rely on what is actually available):

| Framework | Execution agent | OCR review / adjudication | Commit & push | Notes |
|---|---|---|---|---|
| pi | `acp_delegate`: `worker` (use `researcher` for investigation) | Main agent runs `ocr` and verifies | Main agent runs `gac -y --push` | Fetch async results with `acp_delegate_wait`; failed runs support `resumeFrom` |
| Claude Code | Execution subagent (Task / Agent tool, or a custom executor in `.claude/agents`) | Main agent runs `ocr` and verifies | Main agent runs `gac -y --push` | Without an execution subagent, use an independent session or main-agent execution |
| Codex | Use a subagent tool if available; otherwise an independent session / one-shot call | Main agent runs `ocr` and verifies | Main agent runs `gac -y --push` | Check `codex --help` for exact commands |
| Others | Use a write-capable subagent if available, otherwise an independent session or main-agent execution | Main agent runs `ocr` and verifies | Main agent runs `gac -y --push` | None available → Form C |

When subagents are supported, **forbid** the execution agent from running OCR / approving its own work; **forbid** the main agent from skipping OCR and approving based on the executor's description.
A failure notification (subagent error, timeout, cancellation) is not completion: read its output first, then decide whether to recover, re-dispatch, or report a blocker.
See [references/framework-adapters.md](references/framework-adapters.md) for detailed per-framework adaptation and the probe checklist.

## Workflow

### Step 0 — Main agent: probe capabilities + preflight workspace + break down + write acceptance criteria
- Probe framework capabilities, choose the execution form (A / B / C), and record it in the plan.
- Workspace and tool preflight: record the baseline with `git status --short` (should be clean by default; commit/stash existing unrelated changes or ask the user, so OCR review and gac commits do not mix in unrelated changes); confirm the current branch and remote; confirm the OCR mode (native / delegate) and that `gac` works; note the base ref for final integration review.
- Break the goal into ordered steps; each step should be small enough to be verified independently. Even a single-step task goes through one full loop.
- For each step, specify: goal, scope (allowed to modify / must not touch), out-of-scope list, acceptance criteria (checkable, exhaustive), verification commands.
- Acceptance criteria must come from user requirements; do not expand or shrink them on your own; ask the user if requirements are ambiguous.
- Create the ledger (template in [references/briefs.md](references/briefs.md)).
- **Completion criteria**: Execution form, OCR mode, and gac availability confirmed; workspace baseline and target branch recorded; every step has executable acceptance criteria and a verification method; dependencies between steps are clear.

### Step 1 — Main agent → Execution agent
- Write a self-contained execution brief (full template in [references/briefs.md](references/briefs.md)): background, step goal, scope, acceptance criteria, verification commands, relevant paths; on retries include the previous review's blocking evidence.
- Dispatch to the execution agent according to the chosen form (Form A: execution subagent; Form B: independent session; Form C: main agent enters execution phase).
- After dispatch, wait for and read the result file / output before continuing; in async frameworks never proceed on "it should be done by now".
- The executor must return: list of changes (file:line), real verification commands and output, remaining risks. The execution agent **does not commit, push, or run OCR review**; changes stay in the workspace for the main agent to review.
- **Completion criteria**: The executor returned and its result was read; the main agent only confirms "was the brief delivered", not replacing the review verdict.

### Step 2 — Main agent: OCR review + verification & adjudication
The main agent runs OCR itself (never delegates review to the executor), then personally verifies the comments and acceptance criteria and produces an adjudication record.

- **2a. OCR review (required)**: Follow the `open-code-review` skill to review the current workspace changes for this step (workspace mode, no `--from` / `--commit`):
  - Business context = step goal + summary of user requirements + key acceptance criteria, passed via `--background` / `--background-file`;
  - Default command: `ocr review --audience agent --analysis --format json --output <temp file> --background "<context>"`. For large diffs or long output, you must write to `--output` and **read it in full**; never truncate with `head` / `tail`;
  - If the native provider is unavailable or the LLM connection fails, follow the `open-code-review-delegate` skill using `ocr delegate preview/rule` + the host model (get user consent before switching);
  - Record `mode`, `reviewable_files`, each file's reviewed / skipped status (with reason), coverage rate, and original report path.
- **2b. Verify OCR comments**: Every OCR comment is a claim to verify — check each against the code / a minimal safe reproduction (Critical / High / Medium always checked). Only verified issues count as blocking (blocking = verified issue affecting acceptance criteria or a clear defect); discard false positives with counter-evidence; unverified comments must not be treated as conclusions.
- **2c. Acceptance check**: Check each acceptance criterion and give PASS / FAIL + evidence for each; **run the verification commands yourself**, do not trust the executor's claims; check for out-of-scope edits, missed requirements, regressions (review the full diff and related call sites).
- Output and record the adjudication in the format from [references/briefs.md](references/briefs.md):
  - `Verdict: PASS` or `Verdict: FAIL` (FAIL if any acceptance criterion fails or any verified blocking issue exists);
  - Must include the OCR review summary (mode / command, coverage, confirmed findings, excluded false positives, original report path), per-criterion evidence, verification commands and real output; blocking issues require file:line and reproduction steps.
- Do not modify repository files during review (OCR only writes session records / report files).
- **Completion criteria**: An adjudication record with an explicit Verdict, OCR review summary and original report path, and per-criterion evidence is produced and entered in the ledger.

### Step 3 — Main agent: adjudicate, gac commit + push, and loop
- **Verdict = FAIL**: Do not proceed and do not commit / push. Attach the blocking items from the adjudication record verbatim to the next execution brief and return to Step 1; after the fix, run OCR review again and re-verify.
- **Verdict = PASS**: Review is complete → the **main agent** commits and pushes this step's changes with `gac`:
  - First check `git status --short` to confirm only this step's reviewed changes are pending; if there are unrelated baseline changes, only `git add <this step's files>` and then run `gac -s -y --push`; never use `git add -A` to drag in unrelated changes;
  - Default command: `gac -y --push` (use `gac -y --push --json` for scripted parsing; `gac --dry-run` for preview only);
  - Never use `--force` to bypass merge / rebase protection, never use `--no-verify` to skip git hooks (unless the user explicitly agrees);
  - After push, verify: `git log -1 --oneline` confirms the commit, `git status -sb` shows synchronized with upstream, `git rev-list @{u}..HEAD` is empty; record commit hash, branch, and remote in the ledger;
  - **Commit or push failure** (model / auth error, no TTY, nothing to commit, hook failure, non-fast-forward, no upstream branch, etc.): the step is not closed; handle per [references/edge-cases.md](references/edge-cases.md) (fix and retry / set upstream / report blocker); never mark PASS and move on with a broken state;
  - Only after both commit and push succeed, register PASS for this step, close it, and move to the next step.
- **Retry limit**: Suggest at most 3 rounds per step (execute → OCR review & adjudication counts as one round). If still not PASS at the limit → stop and report to the user: blocking points, approaches tried, rounds, and evidence; never silently change criteria or skip.
- **Completion criteria**: Current step is PASS, the reviewed changes were committed and pushed via gac with evidence in the ledger; or the loop stopped at the retry limit and the blocker was reported.

### Step 4 — Wrap-up (after all steps PASS)
- Recommended: run a final integration review (main agent runs an OCR branch-range review and verifies personally): cover cross-step constraints and the user's overall goal; use `ocr review --audience agent --analysis --format json --from <base ref> --to HEAD --output <temp file> --background "<overall context>"`, verify every comment and check the overall goal (including necessary tests).
- Verify final state: working tree clean, current branch pushed (`git status -sb`, `git rev-list @{u}..HEAD` empty), every step's commit hash is in the ledger; if integration review finds issues → fix, re-run OCR review, and commit + push the fix with `gac -y --push`.
- Summary output: PASS evidence for each step, OCR review summaries and original report paths, commit hashes / pushed branch, change list, open risks / non-blocking suggestions.
- Verify every dispatched subagent task has a conclusion; failed delegations must be recovered / re-dispatched or reported.
- **Completion criteria**: All steps are PASS; integration conclusion, ledger, and push status are complete; working tree is clean; no dangling tasks.

## Writing Acceptance Criteria

- **Checkable**: objectively judgeable via commands, tests, file content, or diff.
- **Exhaustive**: covers every requirement of the step; no "take a quick look".
- Bad vs good examples:
  - Bad: `The endpoint works` → Good: `POST /users returns 201 with id; duplicate email returns 409; pytest tests/api/test_users.py all green`
  - Bad: `Clean up the code` → Good: `Delete all files under src/legacy/; no legacy_query references in the repo; pytest all green`

## Main Agent Pre-Release Checklist

Check every item before moving a step to the next:

- [ ] Execution result was read (not "it should be done")
- [ ] OCR review was run (not executor self-review), and the report has an OCR summary (mode, coverage, original report path)
- [ ] OCR comments were verified one by one; false positives have counter-evidence; all blocking items closed
- [ ] Acceptance criteria were checked one by one with evidence (verification commands run in person)
- [ ] Verdict is `PASS`; no FAIL treated as PASS
- [ ] After PASS, the main agent committed and pushed with `gac`; commit hash and push status verified and recorded in the ledger
- [ ] Only when all of the above hold may the next step begin

## Anti-Patterns

| Anti-pattern | Consequence | Correct approach |
|---|---|---|
| Main agent writes code and verifies it itself | Self-confirmation bias | Dispatch execution agent, then run OCR review |
| Letting the execution agent run OCR / "verify as well" | Self-confirmation bias, review bypassed | Main agent runs OCR and verifies |
| Skipping OCR review and relying on executor's description + verbal checks | Review becomes a rubber stamp | Main agent must run OCR review and verify comments |
| Treating OCR comments as conclusions without verification | False positives cause wasted loops or missed defects | Check each comment against code / reproduction; give counter-evidence for false positives |
| Truncating OCR output with `head` / `tail` | Early comments are lost | Write with `--output` and read in full |
| Only reading OCR without running acceptance commands | Missing acceptance evidence | Run verification in person and paste real output |
| Moving on / merging steps before PASS | Errors accumulate and are hard to locate | One loop per step |
| Acceptance criteria written as adjectives | Cannot judge PASS / FAIL | Write checkable conditions |
| Dumping the whole conversation to the executor after FAIL | Noise, changes go off-track | Attach only precise blocking items and evidence |
| Retrying infinitely or quietly loosening criteria | Infinite loop / fake pass | 3-round limit, stop and report |
| Not waiting or reading results after async dispatch | Proceeding on guesses | Wait for results and read output |
| Treating a failure notification as completion | Missed deliverables | Read output, recover or re-dispatch |
| gac commit / push before PASS | Defects fossilized in history | Main agent commits only after PASS |
| `git add -A` or broad gac commit dragging unrelated changes | Polluted commits | Commit only this step's reviewed files (`gac -s -y --push`) |
| Marking a step PASS after commit / push failure | False delivery state | Not closed; fix and retry or report blocker |
| Using `--force` / `--no-verify` to bypass gac protection | Broken history / skipped quality gates | Only with explicit user consent |
| Copying one framework's tool names | Breaks when framework changes | Match by capability form |

## Reference Files

- Execution brief template, OCR review & adjudication record format, ledger template → [references/briefs.md](references/briefs.md)
- Cross-framework adaptation details (pi / Claude Code / Codex / execution forms A, B, C) → [references/framework-adapters.md](references/framework-adapters.md)
- Failure classification and handling (incl. OCR / gac failures), task-type mapping, full example, OCR & gac cheat sheet → [references/edge-cases.md](references/edge-cases.md)
