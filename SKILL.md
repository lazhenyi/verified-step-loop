---
name: verified-step-loop
description: Framework-agnostic looped execution and verification workflow (works with pi, Claude Code, Codex, and any agent framework). Break work into business-isolated steps; each step runs a closed loop of "main agent plans and dispatches -> execution agent implements -> OCR performs independent review -> main agent verifies and adjudicates", with acceptance criteria and test baselines frozen up front and an immutable candidate snapshot binding every PASS to a specific Git tree. Proceed to the next step only when the main agent confirms PASS; on FAIL, send evidence back to the execution agent, fix, and re-review until it passes. After PASS, use gac to commit (pushing is optional and never required). End with mandatory final integration acceptance covering Global Invariants and cumulative regression. Trigger when the user asks for "looped execution verification", "step-by-step verification", "verify each step before moving on", "step by step verify", or when a task has multiple verifiable stages and the framework supports subagents — even if the user does not explicitly say "loop verification".
---

# Looped Execution & Verification (Main → Execute → OCR Review → Adjudicate → PASS before next step)

**Core mechanism**: Every step runs a closed loop: "main agent plans and dispatches → execution agent implements → main agent captures an immutable candidate snapshot → OCR reviews that snapshot → main agent verifies and adjudicates". The acceptance criteria and test baseline are frozen before execution. A PASS is bound to `base_commit`, `candidate_tree_hash`, and `review_id`; the committed Git tree must equal the reviewed tree, and any content change invalidates the PASS. OCR is the independent reviewer (a separate model / provider, sharing no execution context) and replaces a traditional verification subagent. After **PASS**, the main agent commits with `gac` (pushing is optional). On **FAIL**, evidence goes back to the execution agent, then a new snapshot is taken and OCR review runs again. After all steps, a **mandatory final integration acceptance** verifies Global Invariants and cumulative regression.

## Iron Rules

1. **One loop per step, business-isolated**: Every step must pass Execute → Snapshot → OCR Review → Adjudication → PASS before the next step. Steps must be business-isolated: each step is a coherent, independently deliverable slice; every step leaves the repository buildable and tests green on its own; skipping any one step must not cause errors in other steps (no step relies on a later step to compile, pass tests, or behave correctly). If a dependency is unavoidable, keep the change atomic inside one step and declare the dependency order explicitly.
2. **Separation of responsibilities**:
   - **Main agent**: breaks down work, confirms requirements, freezes criteria and test baseline, dispatches work, captures snapshots, runs OCR review, verifies OCR comments and acceptance criteria, adjudicates, maintains the ledger, and commits after PASS. Does not do the execution agent's work.
   - **Execution agent**: implements or investigates only this step and returns the changes with self-verification evidence. Does not review its own work, commit, or push.
   - **OCR review**: an independent model / provider reviews the diff of the frozen snapshot and outputs claims to be verified. It is not a subagent, but it is independent of the executor.
3. **Requirements gate + frozen criteria first**: Before dispatch, restate the user's request (with verbatim quotes), build a traceability matrix (user requirement → step → checkable criterion), and confirm assumptions or ambiguities with the user. Freeze the acceptance criteria (record their text and hash) so they cannot drift. If the main agent misunderstands the requirement at the start, everything downstream can be rigorous yet wrong — the gate and the final check against the original wording exist to prevent that. Criteria changes require an explicit user change request and a recorded reason.
4. **Evidence-based adjudication**: PASS / FAIL must rest on verifiable evidence (OCR comment verification results, command output, test results, diff, file:line, snapshot hashes). "I think it's fine" is not a PASS.
5. **Independent context**: The execution subagent does not see the main agent's conversation history, so every brief must be self-contained (background, verbatim user requirement, scope, frozen criteria, paths, verification commands, previous failure evidence).
6. **No progress without PASS**: After FAIL, do not proceed to the next step and do not lower the acceptance criteria on your own.
7. **Review via OCR**: The review stage must invoke OCR (`open-code-review`, native `ocr review`; if native is unavailable, use `open-code-review-delegate` with user consent) on the frozen candidate snapshot. Every OCR comment is a claim to verify by reading code or reproducing; never treat it as a conclusion as-is, and never rely only on the executor's description.
8. **Immutable candidate snapshot**: Before review, capture and record `base_commit`, `candidate_tree_hash`, and `review_id`. OCR reviews exactly that snapshot. The final committed Git tree must equal the reviewed tree (`git rev-parse HEAD^{tree}` == `candidate_tree_hash`); any content change after review invalidates the PASS and requires a new snapshot and a new OCR review with a new `review_id`.
9. **Commit only after PASS; push is optional**: Only after Verdict = PASS does the main agent commit with `gac` (default `gac -y`). Pushing is not required and is never a condition for the next step; run `gac -y --push` only when the user explicitly asks to push. A failed commit does not close the step.
10. **No-code-change steps must not deadlock**: A step that produces no workspace changes (investigation, analysis, decision, review-only) skips OCR workspace review and gac commit as N/A and is verified by checking its deliverable and evidence; record `no-code-change`. A code-change step that ends with no diff is a FAIL, not a no-code-change step.
11. **Frozen test baseline and independent acceptance**: Before execution, freeze the test baseline (run the relevant existing tests at `base_commit`, record commands, results, and counts) and prepare acceptance tests in a location the execution agent cannot modify (outside the workspace or read-only), recording their hashes. The main agent runs these independent acceptance tests itself. Any modification to test files, test config, or test fixtures by the execution agent must be reviewed separately (no weakened, skipped, or deleted assertions; run baseline tests from `base_commit` against the candidate where feasible).
12. **Mandatory final integration acceptance**: After all steps PASS, a final integration acceptance is mandatory: check Global Invariants defined in Step 0, run cumulative regression across all steps, re-run OCR range review of the whole branch, and verify the result against the original user request verbatim. When a later step touches functionality already accepted by an earlier step, the affected steps must be identified and re-verified before the later step can close.

## Execution Form Adaptation: Probe Capabilities, Then Choose an Execution Form

Before starting, do a **capability probe** (record the conclusion in the plan): Can the current framework spawn a subagent with an independent context to act as the execution agent? Can tool permissions be restricted? How are results returned (sync / async wait / file / notification)? Can the main agent run commands and tests outside the workspace (for independent acceptance tests)?

Also probe the review and commit tools:

- **OCR**: If `ocr --version` works and a provider is configured (e.g. `~/.opencodereview/config.json` / `ocr config`) → use the native `open-code-review` skill (`ocr review`). If the `ocr` CLI is missing, ask the user for consent to install `npm i -g @alibaba-group/open-code-review`, or stop and report a blocker. If the native LLM connection fails, switch to the `open-code-review-delegate` skill with user consent (uses the host model, still requires the `ocr` CLI). Never silently skip OCR review.
- **gac**: `gac --version` and `gac config` work. `gac -y` is an unattended pipeline specified by the user, so non-interactive commits are allowed. A remote/upstream is only needed if the user asks to push.
- **Review needs no subagent**: OCR fills the independent reviewer role; the main agent runs it directly and verifies results. No "verifier agent" is dispatched.

Choose the execution form based on how the execution agent gets an independent context:

| Form | Criteria | Approach |
|---|---|---|
| **A. Execution subagent** | Can spawn an independent-context subagent with write + command tools | Dispatch execution subagent → main agent snapshots & runs OCR review and verifies/adjudicates → after PASS, gac commit (push only if user asked) |
| **B. Independent session / one-shot call** | No role-based subagent, but the framework can open a clean context (new session, headless, separate process) | Use an independent session as the execution agent; main agent snapshots, runs OCR review, verifies/adjudicates, and runs gac |
| **C. Single-agent execution** | Neither subagents nor independent contexts available | Main agent executes the step itself (note "single-agent execution"), then switches to reviewer perspective: snapshot, run OCR, verify every comment, re-run verification in person → after PASS, gac commit |

Common framework mapping (examples only; tool names change across versions — rely on what is actually available):

| Framework | Execution agent | OCR review / adjudication | Commit | Notes |
|---|---|---|---|---|
| pi | `acp_delegate`: `worker` (use `researcher` for investigation) | Main agent snapshots, runs `ocr`, and verifies | Main agent runs `gac -y` | Fetch async results with `acp_delegate_wait`; failed runs support `resumeFrom` |
| Claude Code | Execution subagent (Task / Agent tool, or a custom executor in `.claude/agents`) | Main agent snapshots, runs `ocr`, and verifies | Main agent runs `gac -y` | Without an execution subagent, use an independent session or main-agent execution |
| Codex | Use a subagent tool if available; otherwise an independent session / one-shot call | Main agent snapshots, runs `ocr`, and verifies | Main agent runs `gac -y` | Check `codex --help` for exact commands |
| Others | Use a write-capable subagent if available, otherwise an independent session or main-agent execution | Main agent snapshots, runs `ocr`, and verifies | Main agent runs `gac -y` | None available → Form C |

When subagents are supported, **forbid** the execution agent from running OCR / approving its own work or editing the frozen acceptance harness; **forbid** the main agent from skipping OCR and approving based on the executor's description.
A failure notification (subagent error, timeout, cancellation) is not completion: read its output first, then decide whether to recover, re-dispatch, or report a blocker.
See [references/framework-adapters.md](references/framework-adapters.md) for detailed per-framework adaptation and the probe checklist.

## Workflow

### Step 0 — Main agent: probe + requirements gate + freeze + business-isolated breakdown

- **Capability probe**: determine execution form (A / B / C), OCR mode (native / delegate), gac availability; optionally check git remote only if the user asked to push.
- **Requirements gate**: restate the goal, assumptions, and out-of-scope items; build a traceability matrix from the user's verbatim requirements to steps and acceptance criteria. If anything is ambiguous or inferred, ask the user and confirm before dispatching. Record the original user request verbatim for later review backgrounds and final acceptance.
- **Workspace preflight**: `git status --short` must be clean (or existing unrelated changes committed/stashed or handed to the user); record `base_commit = git rev-parse HEAD`, current branch, and the base ref for the final integration range review.
- **Define Global Invariants** (checked at every step where relevant and at final acceptance): e.g. build/typecheck passes, existing test suite stays green, public API compatibility preserved, no secrets or generated artifacts committed, no edits to out-of-scope files. Record them in the plan and ledger.
- **Freeze acceptance criteria and test baseline**: write each step's acceptance criteria in a separate frozen section; record their hash and never edit them silently. Run the relevant existing tests at `base_commit` and record the commands, exit codes, and counts as the test baseline.
- **Prepare independent acceptance tests**: place test scripts / fixtures in a location outside the repository (or a read-only directory) that the execution agent cannot modify; record their file paths and hashes. These are what the main agent runs in Step 2 — not tests the executor can rewrite.
- **Business-isolated breakdown**: split the goal into ordered steps where each step is one coherent business capability and is independently deliverable/skippable:
  - Every step must leave the repo buildable and tests green on its own (no "will be fixed in the next step").
  - No step may rely on a later step for correctness: optional steps (docs, extra behavior) must not be required by other steps; if an interface change and its callers are needed, put them in the same step atomically.
  - Do not mix unrelated business domains in one step; keep each step's allowed files tightly scoped.
  - Record any genuine dependency between steps explicitly in the dependency column; dependent steps are verified as a group and must still leave the repo green after each individual step.
  - For each step define: goal, scope (allowed / forbidden), out-of-scope list, frozen acceptance criteria, verification commands, code-change or no-code-change type.
  - Single-step tasks still go through one complete loop including final integration acceptance.
- **Create the ledger** (template in [references/briefs.md](references/briefs.md)); include frozen criteria hash, test baseline, Global Invariants, and per-step snapshot fields.
- **Completion criteria**: requirements confirmed (or assumptions explicitly accepted by the user); criteria, test baseline, Global Invariants, and independent harness frozen; every step business-isolated with executable criteria; dependencies explicit.

### Step 1 — Main agent → Execution agent

- Write a self-contained execution brief (full template in [references/briefs.md](references/briefs.md)): background, verbatim user requirement, step goal, scope, frozen acceptance criteria (by reference), verification commands, relevant paths, and test-change rules; on retries include the previous review's blocking evidence.
- Dispatch to the execution agent according to the chosen form (Form A: execution subagent; Form B: independent session; Form C: main agent enters execution phase).
- After dispatch, wait for and read the result file / output before continuing; in async frameworks never proceed on "it should be done by now".
- The executor must return: list of changes (file:line), real verification commands and output, remaining risks, and an explicit list of any test / test-config / fixture files it modified (must be justified and in scope). The execution agent **does not commit, push, or run OCR review**; changes stay in the workspace.
- **Completion criteria**: executor returned and result was read; the main agent confirms the brief was delivered, not the verdict.

### Step 2 — Main agent: snapshot + OCR review + verification & adjudication

The main agent performs this itself (never delegates review to the executor).

- **2a. Immutable candidate snapshot**: immediately after execution, freeze the candidate and record:
  ```bash
  BASE_COMMIT=$(git rev-parse HEAD)
  IDX=$(mktemp)
  GIT_INDEX_FILE="$IDX" git read-tree HEAD
  GIT_INDEX_FILE="$IDX" git add -A
  CANDIDATE_TREE_HASH=$(GIT_INDEX_FILE="$IDX" git write-tree)
  rm -f "$IDX"
  ```
  The temporary index captures tracked changes and untracked (non-ignored) files without touching the real index. Generate a `review_id` (use OCR's session/review id if the report provides one, otherwise a fresh unique id) and bind it to `(base_commit, candidate_tree_hash, report path, report hash)`.
  - **No-code-change step** (declared in Step 0): if `git status --porcelain` is empty and the step is genuinely deliverable-only (investigation, analysis, decision), skip OCR and commit as N/A, verify the deliverable/evidence directly, record `no-code-change` in the ledger, and continue at Step 3.
  - **Code-change step with empty diff** → FAIL (executor delivered nothing); never treat it as `no-code-change`.
- **2b. OCR review (required for code-change steps)**: follow the `open-code-review` skill to review the frozen workspace changes (workspace mode, no `--from` / `--commit`):
  - Business context = verbatim user request + step goal + frozen acceptance criteria; pass via `--background` / `--background-file`;
  - Default command: `ocr review --audience agent --analysis --format json --output <temp file> --background "<context>"`. For large diffs or long output, you must write to `--output` and **read it in full**; never truncate with `head` / `tail`;
  - If the native provider is unavailable or the LLM connection fails, follow the `open-code-review-delegate` skill with user consent;
  - Record `mode`, `reviewable_files`, each file's reviewed / skipped status (with reason), coverage rate, original report path, and the `review_id`.
  - After OCR finishes, re-compute the candidate tree hash. If the workspace changed during review (hash differs), the review is invalid: freeze a new snapshot and re-run OCR with a new `review_id`.
- **2c. Verify OCR comments**: Every OCR comment is a claim to verify — check each against the code / a minimal safe reproduction (Critical / High / Medium always checked). Only verified issues count as blocking (blocking = verified issue affecting acceptance criteria, a Global Invariant, or a clear defect); discard false positives with counter-evidence; unverified comments must not be treated as conclusions.
- **2d. Acceptance, test-baseline, and impact verification**:
  - Check each frozen acceptance criterion and give PASS / FAIL + evidence; **run the verification commands yourself** (not the executor's transcription).
  - **Run independent acceptance tests** from the frozen harness location outside the repo (verify harness hashes unchanged) against the candidate; run the frozen baseline tests from `base_commit` as well (using a clean temporary checkout of `base_commit` or stored baseline test copies) to catch weakened or deleted assertions.
  - **Review test changes separately**: list every diff to test files / config / fixtures; review that diff on its own (no skipped tests, no removed or softened assertions, no weakened tolerances); if any test change is out of scope or weakens verification → FAIL.
  - Check out-of-scope edits, missed requirements, regressions, and Business Isolation (the step is independently valid; earlier accepted steps are not broken). If the step touches shared code, interfaces, or tests used by earlier PASS steps, identify affected steps and **re-run their independent acceptance verification now**; record the results.
- **2e. Adjudication record**: output per [references/briefs.md](references/briefs.md): `Verdict: PASS` or `FAIL` (FAIL if any frozen criterion fails, any verified blocking issue exists, independent/baseline tests fail, test changes are improper, or Global Invariants break). Must include snapshot fields (`base_commit`, `candidate_tree_hash`, `review_id`), OCR summary, per-criterion evidence, test-baseline/harness results, test-change review, impacted-step re-verification, commands and real output, blocking issues with file:line and reproduction.
- Do not modify repository files during review (OCR only writes session records / report files).
- **Completion criteria**: adjudication record with explicit Verdict, snapshot binding, OCR summary (or `no-code-change` note), test evidence, and ledger entry.

### Step 3 — Main agent: adjudicate, gac commit, and loop

- **Verdict = FAIL** (or PASS invalidated by content change): Do not proceed and do not commit. Attach blocking items from the adjudication record verbatim to the next execution brief and return to Step 1; after the fix, take a new snapshot and run OCR review again with a new `review_id`.
- **Verdict = PASS**: Review is complete for that snapshot → the **main agent** commits the reviewed changes with `gac`:
  - First check `git status --short` and the candidate tree hash: the workspace must still equal the reviewed snapshot; if anything changed, the PASS is void — go back to Step 2 (new snapshot + new OCR review);
  - Default command: `gac -y` (scripted parsing: `gac -y --json`; preview only: `gac --dry-run`). **Pushing is not required**; run `gac -y --push` only if the user explicitly requested a push;
  - Never use `--force` to bypass merge / rebase protection, never use `--no-verify` to skip git hooks (unless the user explicitly agrees);
  - **Verify tree equality**: `git rev-parse HEAD^{tree}` must equal `candidate_tree_hash` (and for a single commit `git rev-parse HEAD^` equals `base_commit`). If they differ — e.g. a commit hook rewrote or added files — the PASS is invalid: do not treat the step as reviewed; freeze a new snapshot, run OCR review again, and re-adjudicate before committing (amend or follow-up commit as appropriate);
  - Record commit hash, tree hash, branch, and the re-verified impacted steps in the ledger;
  - If the user asked to push, verify push success (`git status -sb`, `git log -1 --oneline`) and record it; otherwise do not push and do not wait on a remote;
  - **Commit failure**: the step is not closed; handle per [references/edge-cases.md](references/edge-cases.md) and retry / report blocker;
  - **No-code-change step**: no snapshot/OCR/commit; record its verified deliverable evidence and close it.
- **Retry limit**: Suggest at most 3 rounds per step (execute → snapshot + OCR review & adjudication counts as one round). If still not PASS at the limit → stop and report to the user: blocking points, approaches tried, rounds, snapshot/review evidence; never silently change criteria or skip.
- **Completion criteria**: Current step PASS, reviewed Git tree committed and hash-verified (or `no-code-change` with deliverable verified), evidence in ledger; or loop stopped at retry limit with blocker reported.

### Step 4 — Mandatory final integration acceptance (after all steps PASS)

Final integration acceptance is **mandatory**, even for single-step tasks.

- **Re-read the original user request verbatim** and check the final state against it (not just against derived criteria); flag any mismatch or assumption.
- **Global Invariants**: run every invariant defined in Step 0 at the final state (build/typecheck, full test suite, API compatibility, scope/secrets hygiene, etc.).
- **Cumulative regression**: run the frozen independent acceptance harness plus the frozen baseline test suite against the accumulated final state; re-verify all steps' acceptance checks (or at minimum every step affected by later changes, with the full set required here). Record results per step.
- **OCR range review of the whole branch**: run OCR on the committed range `base_commit..HEAD` (`ocr review --audience agent --analysis --format json --from <base_commit> --to HEAD --output <temp file> --background "<original requirement + overall context>"`), read in full, verify every comment; record snapshot metadata (`base_commit`, tree hash of HEAD, `review_id`).
- **Business isolation check**: confirm no step's deliverable depends on a later step for correctness; if skipped/optional steps were omitted, the remaining functionality still works.
- If anything fails: fix via the loop (execution → new snapshot → OCR review → adjudication → gac commit), then re-run final integration acceptance until fully PASS. Do not skip or weaken it.
- Verify final state: working tree clean, every step's commit hash / tree hash in the ledger, all test and OCR artifacts recorded; if the user asked to push, confirm pushed state. No push is required otherwise.
- Summary output: PASS evidence per step, OCR review summaries and original report paths, commit hashes / branch, Global Invariant results, cumulative regression results, requirement traceability check, changed files, open risks / non-blocking suggestions.
- Verify every dispatched subagent task has a conclusion; failed delegations must be recovered / re-dispatched or reported.
- **Completion criteria**: All steps PASS; final integration acceptance PASS with Global Invariants and cumulative regression evidence; requirement traceability verified; working tree clean; ledger complete; no dangling tasks.

## Writing Acceptance Criteria

- **Checkable**: objectively judgeable via commands, tests, file content, or diff.
- **Exhaustive**: covers every requirement of the step; no "take a quick look".
- **Traceable**: each criterion cites the user requirement it comes from (part of the traceability matrix).
- Bad vs good examples:
  - Bad: `The endpoint works` → Good: `POST /users returns 201 with id; duplicate email returns 409; pytest tests/api/test_users.py all green`
  - Bad: `Clean up the code` → Good: `Delete all files under src/legacy/; no legacy_query references in the repo; pytest all green`

## Main Agent Pre-Release Checklist

Check every item before moving a step to the next:

- [ ] Execution result was read (not "it should be done")
- [ ] Acceptance criteria and test baseline were frozen before execution; no silent criteria edits
- [ ] Step is business-isolated: repo builds and tests pass on its own; skipping this step would not break other steps
- [ ] Immutable snapshot captured: `base_commit`, `candidate_tree_hash`, `review_id`, bound to the OCR report (or explicit `no-code-change` record)
- [ ] OCR review was run on the frozen snapshot (not executor self-review); report has mode, coverage, original report path; workspace hash unchanged after review
- [ ] OCR comments were verified one by one; false positives have counter-evidence; all blocking items closed
- [ ] Acceptance criteria checked one by one with evidence; verification commands run in person
- [ ] Independent acceptance tests (from frozen harness outside repo) and frozen baseline tests passed; test changes reviewed separately
- [ ] Affected earlier steps re-verified if this step touched shared code / interfaces / tests
- [ ] Verdict is `PASS`; no FAIL treated as PASS
- [ ] After PASS, main agent committed with `gac`; committed tree hash equals `candidate_tree_hash`; commit hash / tree hash recorded in ledger (push only if user asked)
- [ ] Only when all of the above hold may the next step begin

## Anti-Patterns

| Anti-pattern | Consequence | Correct approach |
|---|---|---|
| Steps coupled so omitting one breaks others / build | Partial delivery is broken; steps cannot be skipped | Business-isolated steps; each leaves repo green; optional steps not required by others |
| Main agent writes code and verifies it itself | Self-confirmation bias | Dispatch execution agent, then snapshot + OCR review |
| Letting the execution agent run OCR / "verify as well" | Self-confirmation bias, review bypassed | Main agent runs OCR and verifies |
| Skipping OCR review and relying on executor's description + verbal checks | Review becomes a rubber stamp | Main agent must run OCR review and verify comments |
| Treating OCR comments as conclusions without verification | False positives cause wasted loops or missed defects | Check each comment against code / reproduction; give counter-evidence for false positives |
| Truncating OCR output with `head` / `tail` | Early comments are lost | Write with `--output` and read in full |
| Reviewing a moving workspace / no snapshot / no tree-hash check | Committed code differs from reviewed code | Freeze snapshot, bind `base_commit` + `candidate_tree_hash` + `review_id`; verify `HEAD^{tree}` matches |
| Editing after PASS without invalidating it | Unreviewed content slips in | Any content change voids PASS; new snapshot + new OCR review |
| Requiring git push before the next step | Blocks progress on remote/network; violates user intent | Commit with `gac -y`; push only when user asks |
| Deadlocking on investigation / no-code-change steps | No diff to review or commit | Explicit `no-code-change` path; verify deliverable, skip OCR/commit as N/A |
| Skipping requirements confirmation / relying only on derived criteria | Rigorous process produces the wrong result | Requirements gate + traceability matrix + final check against verbatim request |
| Silently editing acceptance criteria or tests to pass | Fake pass | Frozen criteria/baseline hashes; test changes reviewed separately; only user-requested criterion changes |
| Executor modifies tests or runs only its own tests | Weakened verification | Main agent runs independent acceptance harness + baseline tests from frozen copies |
| Omitting final integration acceptance or skipping regression of affected steps | Cross-step breakage, missed requirements | Mandatory final acceptance with Global Invariants + cumulative regression; re-verify impacted steps |
| Only reading OCR without running acceptance commands | Missing acceptance evidence | Run verification in person and paste real output |
| Moving on / merging steps before PASS | Errors accumulate and are hard to locate | One loop per step |
| Acceptance criteria written as adjectives | Cannot judge PASS / FAIL | Write checkable conditions |
| Dumping the whole conversation to the executor after FAIL | Noise, changes go off-track | Attach only precise blocking items and evidence |
| Retrying infinitely or quietly loosening criteria | Infinite loop / fake pass | 3-round limit, stop and report |
| Not waiting or reading results after async dispatch | Proceeding on guesses | Wait for results and read output |
| Treating a failure notification as completion | Missed deliverables | Read output, recover or re-dispatch |
| gac commit before PASS | Defects fossilized in history | Main agent commits only after PASS |
| `git add -A` or broad gac commit dragging unrelated changes | Polluted commits | Commit only this step's reviewed changes |
| Marking a step PASS after commit failure | False delivery state | Not closed; fix and retry or report blocker |
| Using `--force` / `--no-verify` to bypass gac protection | Broken history / skipped quality gates | Only with explicit user consent |
| Copying one framework's tool names | Breaks when framework changes | Match by capability form |

## Reference Files

- Execution brief template, snapshot & OCR review / adjudication record format, ledger template → [references/briefs.md](references/briefs.md)
- Cross-framework adaptation details (pi / Claude Code / Codex / execution forms A, B, C) → [references/framework-adapters.md](references/framework-adapters.md)
- Failure classification and handling (incl. OCR / gac / snapshot / test-tampering failures), task-type mapping, full example, OCR & gac cheat sheet → [references/edge-cases.md](references/edge-cases.md)
