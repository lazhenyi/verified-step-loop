# Dispatch Templates, Snapshot & Adjudication Record, and Ledger

This file accompanies [SKILL.md](../SKILL.md). All templates use generic role names (main agent / execution agent / OCR review) and can be applied directly in any framework; replace the bracketed parts with actual information.

## Contents

- [1. Execution agent brief (incl. retry delta)](#1-execution-agent-brief-incl-retry-delta)
- [2. Snapshot, OCR review and adjudication record (run by main agent)](#2-snapshot-ocr-review-and-adjudication-record-run-by-main-agent)
- [3. Main agent ledger](#3-main-agent-ledger)
- [4. Dispatch and wait checklist](#4-dispatch-and-wait-checklist)

## 1. Execution agent brief (incl. retry delta)

A complete task brief for the execution agent. Subagents cannot see the main agent's conversation history, so it must be self-contained.

```
You are the "execution agent". You are only responsible for completing this one step; you do not review your work and do not commit code.

## Task background
<One sentence: project / requirement background and where this step sits in the overall plan.>

## Original user request (verbatim)
<Quote the user's request verbatim; do not paraphrase requirements.>

## Step goal
<Concrete, deliverable outcome. This step is business-isolated: it must leave the repo buildable and tests green on its own, and other steps must not depend on it being done.>

## Scope
- Allowed to modify: <files / directories>
- Must not touch: <files / directories / unrelated modules>
- Test files / test config / fixtures: <only these may change, if any; list reasons>
- Must not modify: frozen acceptance tests / harness outside the repo.
- Preconditions: <completed prior steps / existing implementation summary / relevant paths>

## Frozen acceptance criteria (main agent will check each one and review changes with OCR)
1. <Checkable condition>
2. <Checkable condition>
...

## Verification commands
- `<command>`: expect <output / exit code>
- ...

## Previous review failure evidence (fill on retry; delete this section on the first round)
Blocking items confirmed by OCR / acceptance checks:
1. <file:line description> — reproduce: <command or steps>

## Deliverables
- Actually modify and save files (or for no-code-change / investigation tasks, give conclusions and evidence); leave changes in the working tree.
- Do not git commit / git push, and do not run OCR review yourself.
- Do not weaken, skip, or delete tests; report any test file you changed and why.
- In your reply include: change list (file:line), files changed including test files, verification commands and real output, remaining risks / things not done.
- Do not claim unverified conclusions; report failed verification honestly.
```

**Retry delta** (append to the end of the brief, or replace "Previous review failure evidence"):

```
## Previous review FAIL — fix these blocking items
1. <blocking item 1: file:line + expected behavior + reproduction>
2. <blocking item 2>
Fix only these blocking items; do not modify anything out of scope; re-run the verification commands afterwards and report full output.
```

## 2. Snapshot, OCR review and adjudication record (run by main agent)

The review stage does not dispatch a "verifier agent": the main agent snapshots the candidate, runs OCR review directly, verifies OCR comments and acceptance criteria in person, runs independent acceptance tests, and produces the adjudication record below (entered in the ledger / reply).

### 2.1 Freeze snapshot

```bash
BASE_COMMIT=$(git rev-parse HEAD)
IDX=$(mktemp)
GIT_INDEX_FILE="$IDX" git read-tree HEAD
GIT_INDEX_FILE="$IDX" git add -A
CANDIDATE_TREE_HASH=$(GIT_INDEX_FILE="$IDX" git write-tree)
rm -f "$IDX"
```

- Captures tracked changes and untracked (non-ignored) files without touching the real index.
- Generate `review_id` (use OCR's session / review id if present, else a fresh unique id) and bind `(base_commit, candidate_tree_hash, review_id, report path, report hash)`.
- After OCR finishes, re-run the hash computation; if it differs from `CANDIDATE_TREE_HASH`, the workspace changed during review and the review is invalid.
- **No-code-change step** (declared in Step 0): if `git status --porcelain` is empty and the step is deliverable-only (investigation, analysis, decision), record `no-code-change`, verify the deliverable/evidence, skip OCR and commit as N/A. A code-change step with an empty diff is FAIL.

### 2.2 Run OCR (workspace mode, reviewing the frozen candidate)

```bash
ocr review --audience agent --analysis --format json \
  --output <temp file> \
  --background "<verbatim user request + step goal + frozen acceptance criteria>"
```

- For large diffs / long output, you must write to `--output` and read it in full; never truncate with `head` / `tail`.
- If the native provider is unavailable or the LLM connection fails, follow the `open-code-review-delegate` skill using `ocr delegate preview/rule` + the host model (get user consent before switching).
- Record `mode`, `reviewable_files`, each file's reviewed / skipped status (with reason), coverage rate, original report path, and `review_id`.

### 2.3 Verification requirements

1. Every OCR comment is a claim to verify: check against code / a minimal safe reproduction (Critical / High / Medium always checked).
2. Confirmed issues affecting acceptance criteria, a Global Invariant, or constituting a clear defect → blocking items; false positives → discard with counter-evidence.
3. Check each frozen acceptance criterion in person; run verification commands in person and include real output; do not trust the executor's claims.
4. Run the frozen independent acceptance tests from outside the repo (verify harness hashes unchanged) and the frozen baseline tests from `base_commit`.
5. Review test / test-config / fixture changes as a separate section: no skipped tests, removed or weakened assertions, or loosened tolerances; out-of-scope or weakened test changes → FAIL.
6. Check for out-of-scope edits, missed requirements, regressions, and business isolation; re-verify earlier steps affected by shared-code / interface / test changes.
7. Output strictly in the format below; `Verdict: FAIL` if any criterion fails or any verified blocking issue exists.

```
Verdict: PASS | FAIL

## Snapshot binding
- base_commit: <sha>
- candidate_tree_hash: <sha>
- review_id: <id>
- reviewed_at / workspace hash after review: <unchanged | CHANGED -> invalid>

## Acceptance criteria check
- [x] <criterion 1> — evidence: <command output / file:line / diff summary>
- [ ] <criterion 2> — evidence: <why it failed>

## Verification run (main agent, in person)
- `<command>` → <exit code and key output>

## Independent acceptance & baseline tests
- Independent harness: <path + hash> → <pass/fail output>
- Baseline tests from base_commit: `<command>` → <pass/fail output>
- Test changes review: <files changed + review conclusion | none>

## Impacted earlier steps re-verification
- <step ids + results | none affected>

## Blocking issues (required on FAIL)
- <file:line> <description> — reproduce: <command / steps> (source: acceptance criteria / confirmed by OCR / test / invariant)

## OCR review summary
- Mode / command: <native / delegate; command summary>
- Coverage: total_files=<n>, reviewed=<n>, skipped=<n> (reason for each), coverage_rate=<x%>
- Original report: <output file path> (sha256: <hash>)
- Confirmed issues: <file:line severity description and verification evidence> ("none" if none)
- Excluded false positives: <comment summary + counter-evidence> ("none" if none)

## Non-blocking suggestions (optional, not part of the verdict)
- ...
```

Adjudication rules:

- All frozen criteria checked, independent/baseline tests pass, test changes acceptable, impacted steps re-verified, and no blocking issues → `PASS`.
- Any criterion fails, or out-of-scope edits / regressions / tampered verification results / confirmed blocking defects / failed independent tests → `FAIL`.
- OCR cannot run, coverage is incomplete, and affected files were not manually checked → review is incomplete, never judge PASS; resolve environment issues and re-run, or report a blocker.
- PASS is valid only for the bound `(base_commit, candidate_tree_hash)`; any content change after review invalidates it.
- After `PASS`, the main agent runs `gac -y` to commit (push only if the user asked), verifies `git rev-parse HEAD^{tree}` equals `candidate_tree_hash`, and closes the step only after verifying both.

## 3. Main agent ledger

The main agent creates the table during planning and updates it every step; this is the sole authoritative progress record. Also record the frozen acceptance-criteria hash, test baseline, Global Invariants, and independent harness hashes above the table.

```
| Step | Goal | Frozen criteria hash | Execution result (delegation id / summary) | Verdict / snapshot (base_commit, candidate_tree_hash, review_id) | Commit hash / tree hash | Evidence (OCR report, tests, test-change review) | Round | Status |
|---|---|---|---|---|---|---|---|---|
| 1 | ... | <sha> | ... | PASS / abc1234, tree789, rev-1 | def5678 / tree789 | <OCR path + independent test output> | 1 | PASS |
| 2 | ... | <sha> | ... | FAIL → fixing | - | ... | 2 | looping |
| 3 | ... | <sha> | pending | - | - | - | 0 | pending |
| 4 (no-code) | ... | <sha> | report delivered | no-code-change (deliverable verified) | N/A | <evidence path> | 1 | PASS |
```

Status values: `pending` / `executing` / `reviewing` / `looping` / `reviewed, pending commit` / `PASS` / `blocked`. Track push separately only if the user requested it.

Pre-release checks (consistent with SKILL.md): execution result read; snapshot captured and workspace unchanged after review; main agent ran OCR and verified every comment; frozen criteria all evidenced; independent + baseline tests passed; test changes reviewed separately; impacted steps re-verified; `Verdict: PASS`; committed with gac and committed tree hash equals `candidate_tree_hash`; evidence in ledger.

## 4. Dispatch and wait checklist

Dispatch mechanics differ by framework, but the checks are the same:

- [ ] Requirements gate passed: user request quoted verbatim, assumptions/ambiguities confirmed, traceability matrix recorded.
- [ ] Acceptance criteria, test baseline, Global Invariants, and independent harness are frozen and hashed before execution.
- [ ] Brief is self-contained; no references like "the file above" from the main agent's conversation; includes test-change restrictions.
- [ ] Execution agent runs in an independent context (Form A / B); for Form C, note "single-agent execution" in the plan.
- [ ] After dispatch there is an explicit "fetch result" action: wait tool returns, read result file, or read output of a one-shot call.
- [ ] On failure / timeout / cancellation notification: read what was produced first, then decide to resume the same session, re-dispatch, or report; never treat it as completion.
- [ ] Working tree is clean at step start (or baseline unrelated changes are separated), so snapshot, OCR workspace review, and gac commit cover only this step's changes.
- [ ] Step is business-isolated: repo buildable/tests green after this step alone; skipping it does not break other steps.
- [ ] Candidate snapshot (`base_commit`, `candidate_tree_hash`, `review_id`) captured before OCR; hash unchanged after OCR.
- [ ] Main agent ran OCR review and verified comments; record includes OCR summary and original report path.
- [ ] Independent acceptance tests and baseline tests run; test changes reviewed separately; affected earlier steps re-verified.
- [ ] After PASS, main agent commits with `gac -y` (push only if user asked) and verifies committed tree hash equals `candidate_tree_hash`; dispatch the next step only after that.
- [ ] After all steps, mandatory final integration acceptance completed (Global Invariants, cumulative regression, OCR range review, verbatim requirement check).
- [ ] In async frameworks, do not dispatch steps with sequential dependencies in parallel; dispatch the next step only after the current step PASS (and committed).
