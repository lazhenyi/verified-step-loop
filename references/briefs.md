# Dispatch Templates, Adjudication Record, and Ledger

This file accompanies [SKILL.md](../SKILL.md). All templates use generic role names (main agent / execution agent / OCR review) and can be applied directly in any framework; replace the bracketed parts with actual information.

## Contents

- [1. Execution agent brief (incl. retry delta)](#1-execution-agent-brief-incl-retry-delta)
- [2. OCR review and adjudication record (run by main agent)](#2-ocr-review-and-adjudication-record-run-by-main-agent)
- [3. Main agent ledger](#3-main-agent-ledger)
- [4. Dispatch and wait checklist](#4-dispatch-and-wait-checklist)

## 1. Execution agent brief (incl. retry delta)

A complete task brief for the execution agent. Subagents cannot see the main agent's conversation history, so it must be self-contained.

```
You are the "execution agent". You are only responsible for completing this one step; you do not review your work and do not commit code.

## Task background
<One sentence: project / requirement background and where this step sits in the overall plan.>

## Step goal
<Concrete, deliverable outcome.>

## Scope
- Allowed to modify: <files / directories>
- Must not touch: <files / directories / unrelated modules>
- Preconditions: <completed prior steps / existing implementation summary / relevant paths>

## Acceptance criteria (the main agent checks each one and reviews changes with OCR)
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
- Actually modify and save files (or for investigation tasks, give conclusions and evidence); leave changes in the working tree.
- Do not git commit / git push, and do not run OCR review yourself.
- In your reply include: change list (file:line), verification commands and real output, remaining risks / things not done.
- Do not claim unverified conclusions; report failed verification honestly.
```

**Retry delta** (append to the end of the brief, or replace "Previous review failure evidence"):

```
## Previous review FAIL — fix these blocking items
1. <blocking item 1: file:line + expected behavior + reproduction>
2. <blocking item 2>
Fix only these blocking items; do not modify anything out of scope; re-run the verification commands afterwards and report full output.
```

## 2. OCR review and adjudication record (run by main agent)

The review stage no longer dispatches a "verifier agent": the main agent runs OCR review directly, verifies OCR comments and acceptance criteria in person, and produces the adjudication record below (entered in the ledger / reply).

**Run OCR (workspace mode, reviewing current workspace changes for this step)**:

```bash
ocr review --audience agent --analysis --format json \
  --output <temp file> \
  --background "<step goal + summary of user requirements + key acceptance criteria>"
```

- For large diffs / long output, you must write to `--output` and read it in full; never truncate with `head` / `tail`.
- If the native provider is unavailable or the LLM connection fails, follow the `open-code-review-delegate` skill using `ocr delegate preview/rule` + the host model (get user consent before switching).
- Record `mode`, `reviewable_files`, each file's reviewed / skipped status (with reason), coverage rate, and original report path.

**Verification requirements**:

1. Every OCR comment is a claim to verify: check against code / a minimal safe reproduction (Critical / High / Medium always checked).
2. Confirmed issues affecting acceptance criteria or constituting a clear defect → blocking items; false positives → discard with counter-evidence.
3. Check each acceptance criterion in person; run verification commands in person and include real output; do not trust the executor's claims.
4. Check for out-of-scope edits, missed requirements, regressions (review the full diff and related call sites).
5. Output strictly in the format below; `Verdict: FAIL` if any acceptance criterion fails or any verified blocking issue exists.

```
Verdict: PASS | FAIL

## Acceptance criteria check
- [x] <criterion 1> — evidence: <command output / file:line / diff summary>
- [ ] <criterion 2> — evidence: <why it failed>

## Verification run
- `<command>` → <exit code and key output>

## Blocking issues (required on FAIL)
- <file:line> <description> — reproduce: <command / steps> (source: acceptance criteria / confirmed by OCR)

## OCR review summary
- Mode / command: <native / delegate; command summary>
- Coverage: total_files=<n>, reviewed=<n>, skipped=<n> (reason for each), coverage_rate=<x%>
- Original report: <output file path>
- Confirmed issues: <file:line severity description and verification evidence> ("none" if none)
- Excluded false positives: <comment summary + counter-evidence> ("none" if none)

## Non-blocking suggestions (optional, not part of the verdict)
- ...
```

Adjudication rules:

- All acceptance criteria checked and no blocking issues (including confirmed OCR blocking issues) → `PASS`.
- Any acceptance criterion fails, or out-of-scope edits / regressions / tampered verification results / confirmed blocking defects are found → `FAIL`.
- OCR cannot run, coverage is incomplete, and affected files were not manually checked → review is incomplete, never judge PASS; resolve environment issues and re-run, or report a blocker.
- The executor's self-claim does not count; only the main agent registers the verdict.
- After `PASS`, the main agent runs `gac` to commit and push (default `gac -y --push`), and closes the step only after verifying commit and push succeeded.

## 3. Main agent ledger

The main agent creates the table during planning and updates it every step; this is the sole authoritative progress record.

```
| Step | Goal | Acceptance criteria (key points) | Execution result (delegation id / summary) | Verdict (Verdict / OCR report) | Evidence | Round | Commit / push (hash / branch) | Status |
|---|---|---|---|---|---|---|---|---|
| 1 | ... | ... | ... | PASS / <OCR report path> | <command output / file path> | 1 | abc1234 / origin/main | PASS |
| 2 | ... | ... | ... | FAIL → fixing | ... | 2 | - | looping |
| 3 | ... | ... | To dispatch | - | - | 0 | - | pending |
```

Status values: `pending` / `executing` / `reviewing` / `looping` / `reviewed, pending commit` / `committed, pending push` / `PASS` / `blocked`.

Pre-release checks (consistent with SKILL.md): execution result read; main agent ran OCR and verified every comment; `Verdict: PASS` with per-criterion evidence; blocking items closed; evidence in ledger; changes committed and pushed via gac (hash and branch recorded).

## 4. Dispatch and wait checklist

Dispatch mechanics differ by framework, but the checks are the same:

- [ ] Brief is self-contained; no references like "the file above" from the main agent's conversation.
- [ ] Execution agent runs in an independent context (Form A / B); for Form C, note "single-agent execution" in the plan.
- [ ] After dispatch there is an explicit "fetch result" action: wait tool returns, read result file, or read output of a one-shot call.
- [ ] On failure / timeout / cancellation notification: read what was produced first, then decide to resume the same session, re-dispatch, or report; never treat it as completion.
- [ ] Working tree is clean at step start (or baseline unrelated changes are separated), so OCR workspace review and gac commit cover only this step's changes.
- [ ] Main agent ran OCR review and verified comments; the review record includes the OCR summary and original report path.
- [ ] After PASS, main agent runs `gac -y --push` (if unrelated baseline changes exist, `git add <this step's files>` then `gac -s -y --push`); dispatch the next step only after verifying commit and push succeeded.
- [ ] In async frameworks, do not dispatch steps with sequential dependencies in parallel; dispatch the next step only after the current step PASS (and is committed + pushed).
