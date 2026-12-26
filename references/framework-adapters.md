# Cross-Framework Adaptation Guide

This file accompanies [SKILL.md](../SKILL.md). SKILL.md defines process and responsibilities only; this file explains how to apply it in pi, Claude Code, Codex, and other agent frameworks. The review stage always uses OCR review, so **no verifier subagent is needed**; the execution stage chooses Form A / B / C based on framework capabilities. Snapshots, independent acceptance testing, and gac commits are all run by the main agent in every framework.

## Contents

- [1. Capability probe checklist](#1-capability-probe-checklist)
- [2. Form A: Execution subagent](#2-form-a-execution-subagent)
- [3. Form B: Independent session / one-shot call only](#3-form-b-independent-session--one-shot-call-only)
- [4. Form C: Single-agent execution](#4-form-c-single-agent-execution)
- [5. Framework mapping](#5-framework-mapping)
- [6. Cross-framework portability notes](#6-cross-framework-portability-notes)

## 1. Capability probe checklist

Before starting, inspect the framework's tool list and docs and answer:

1. Can it spawn an **independent-context** subagent to act as the execution agent? Tool names may be `subagent`, `agent`, `task`, `delegate`, `spawn`, etc.
2. Can the execution subagent be given **write + command execution** tool permissions?
3. How are subagent results returned? Sync return / async task id + wait tool / result file / completion notification.
4. Can a prior subagent session be resumed / continued (session id / resume)?
5. Is there an **independent session or one-shot stateless call** mechanism (CLI headless mode, new session, separate process)?
6. Is there a task / plan tracking tool (optional, for the step ledger)?
7. Can the main agent run shell commands and tests **outside the workspace** (for independent acceptance tests and baseline tests from `base_commit`)? Can it write to a directory the execution agent cannot modify?
8. Can OCR review run: is the `ocr` CLI available and is a provider configured (`ocr config` / `~/.opencodereview/config.json`)? Native `ocr review` or delegate mode?
9. Is `gac` available (`gac --version`, `gac config`)? (A remote/upstream is only needed if the user explicitly asks to push.)

Choose the execution form from the answers:

- Items 1 and 2 satisfied → **Form A** (execution subagent)
- Independent-context capability exists but cannot be role-scoped / permission-limited → **Form B** (independent session / one-shot call)
- None of the above → **Form C** (main agent executes itself)

Record the chosen form, OCR mode, gac availability, and independent test harness location in the plan. Regardless of form, **the review stage always runs OCR review on a frozen candidate snapshot, run and adjudicated by the main agent; after PASS the main agent commits with gac (pushing only if requested); final integration acceptance is mandatory**.

## 2. Form A: Execution subagent

Each step:

1. **Main agent** writes the execution brief (verbatim requirement, frozen criteria, test-change rules) → dispatches to the execution subagent (write + command execution tools) → waits for and reads the result.
2. **Main agent** checks the step is business-isolated, captures the immutable snapshot (`base_commit`, `candidate_tree_hash`), generates `review_id`, runs OCR review itself (workspace mode) → reads the full report → verifies every OCR comment → checks acceptance criteria personally, runs verification commands, runs the frozen independent acceptance tests and baseline tests, reviews test changes separately, and re-verifies any affected earlier steps → produces the `Verdict` adjudication record bound to the snapshot.
3. **Main agent** adjudicates:
   - PASS → main agent runs `gac -y` to commit, verifies `git rev-parse HEAD^{tree}` equals `candidate_tree_hash`, records hash in ledger → closes step and moves on (push only if user asked);
   - FAIL → attaches blocking items to the next execution brief and returns to step 1; after the fix, take a new snapshot and run OCR review with a new `review_id`.

Key points:

- Execution and review are separated: execution is a subagent, review is OCR (independent model / provider). **Never reuse the executor as reviewer**, and do not dispatch a verifier subagent.
- The execution subagent must not modify the frozen acceptance harness outside the repo; test files it changes must be in scope and are reviewed separately.
- On retries, the execution subagent may resume its original session (if supported) or start fresh; either way the brief must be self-contained.
- In async setups, wait for the result before snapshotting/reviewing; do not spin-poll.
- Do not dispatch steps with sequential dependencies in parallel; dispatch the next step only after the current step PASS and commit succeeded.
- OCR and gac roles are fixed: **main agent runs OCR review and verifies**; **main agent runs gac commit** (never handed to the execution subagent).

## 3. Form B: Independent session / one-shot call only

When there is no role-based subagent but the framework can open a clean context (new session, headless CLI, separate process):

- **Execution context**: put the execution brief into the task input (or a file), open a clean session saying "execute per this brief"; require no commit and no push, and no changes to the frozen acceptance harness.
- **Snapshot + OCR review**: after execution completes, the main agent captures the snapshot, runs OCR review in the current workspace (`ocr review`), reads the full report, verifies comments and acceptance criteria, and runs independent/baseline tests itself.
- **Commit**: after PASS, the main agent runs `gac -y` and verifies committed tree hash equals `candidate_tree_hash`; push only if the user asked.
- Result passing: execution output is written to a log file or returned as command-line output; the main agent reads it before reviewing and adjudicating.
- Do not paste the main agent's whole long conversation into a one-shot call — give only the necessary information listed in the brief.

Example flow (command names illustrative; check local help):

```
# Execution context (independent session)
<cli> run --prompt-file step1-exec-brief.md > step1-exec.log
# Main agent reads execution log, captures snapshot, then runs OCR review
git rev-parse HEAD                      # base_commit
ocr review --audience agent --analysis --format json --output step1-ocr.json --background "..."
# Main agent verifies OCR comments + criteria + independent tests → adjudicate → after PASS, gac -y
git rev-parse HEAD^{tree}               # must equal candidate_tree_hash
```

## 4. Form C: Single-agent execution

When neither subagents nor independent contexts exist, complete the stepwise loop in the same session using **explicit phase switches**, still one loop per step:

**Phase 1 — Execute**: complete this step per the execution brief, record change list and self-verification output; no commit, no push; no changes to the frozen harness.

**Phase 2 — Review** (switch explicitly to "reviewer perspective" and produce the record from [briefs.md](briefs.md)):

1. Re-read the frozen acceptance criteria and original user request (do not rely on self-interpretation during execution).
2. Capture the immutable snapshot; **run OCR review** (`ocr review --audience agent --analysis --format json --output <temp file> --background "<step context>"`), read output in full, verify every OCR comment (confirm blocking items / discard false positives).
3. Re-run verification commands and independent/baseline tests in person; paste real output and exit codes.
4. Review the full diff, confirm no out-of-scope changes, review test changes separately, re-verify affected earlier steps.
5. Check each acceptance criterion and actively **look for trouble**: edge inputs, error paths, regressions, missed requirements.
6. Output the adjudication record (with snapshot binding, OCR summary, test evidence, original report path).

- FAIL → return to Phase 1 to fix → enter Phase 2 again (new snapshot + re-run OCR), until PASS or the retry limit.
- PASS → run `gac -y`, verify committed tree hash equals `candidate_tree_hash`, then close this step (push only if user asked).
- In the final report note: "This framework does not support subagents; each step uses single-agent execution + OCR review."

## 5. Framework mapping

> Tool names change across versions; rely on what is actually available in the current environment / help output. What matters is the **capability form**, not the name. Snapshot verification, independent tests, OCR review, and gac commits are the same CLI steps in all frameworks, run by the main agent.

### pi

- Delegation tool: `acp_delegate`, roles `worker` (read/write/execute), `researcher` (read-only investigation), `reviewer` (read-only review), `planner`, `oracle`.
- Execution agent: `acp_delegate({ agent: "worker", task: <execution brief> })`; use `researcher` for investigation/no-code-change steps.
- Fetching results: use `acp_delegate_wait({ runId })` to block for async runs; read the result file when the completion notification arrives; failed / cancelled runs keep their output files and can be continued with `resumeFrom: "<runId>"`, or read the output and re-dispatch.
- Snapshot + OCR review: main agent captures `base_commit` / `candidate_tree_hash`, runs `ocr` review (following the `open-code-review` skill; if native is unavailable, switch to `open-code-review-delegate` with user consent) and verifies comments, tests, and impacted steps; do not dispatch a reviewer subagent.
- Commit: after adjudicating PASS, main agent runs `gac -y`, verifies `git rev-parse HEAD^{tree}` equals `candidate_tree_hash`; push only if the user explicitly asks.
- Notes: `worker` must not self-review; an async failure notification is not completion.

### Claude Code

- Implement Form A via subagents (Task / Agent tool, or custom execution subagents in `.claude/agents`).
- You can define an execution subagent (e.g. `step-executor`, tools including Read / Edit / Write / Bash).
- After the execution subagent completes, the main agent captures the snapshot, runs `ocr review`, verifies comments, criteria, independent/baseline tests, and test changes, then commits with `gac -y` and verifies the tree hash.
- If no subagent tool is available in the current environment, fall back to Form B (independent session) or Form C (single-agent execution).
- Place this skill in `.claude/skills/verified-step-loop/SKILL.md` of the project or in the user-level skills directory to be detected (Agent Skills format).

### Codex (OpenAI Codex CLI / IDE)

- Subagent support differs across versions: if the current version provides subagent / multi-agent tools, map the execution agent per Form A.
- If there is no role-based subagent but a non-interactive / one-shot execution mode exists (e.g. `codex exec` or equivalent; see `codex --help`), use an independent call as the execution agent per Form B.
- If even an independent session is unavailable, use Form C: the main agent executes, then switches to reviewer perspective for snapshot + OCR review.
- If Codex loads instructions via `AGENTS.md`: reference this skill's path in `AGENTS.md` and restate the trigger conditions (consistent with this skill's description), so Codex reads the body for tasks involving stepwise verification.

### Other frameworks (Cursor, Gemini CLI, OpenCode, Windsurf, custom agents, etc.)

Match against the capability probe checklist:

- Has a subagent with permission limits → Form A;
- No subagent but has new sessions / headless / separate process → Form B;
- Neither → Form C.

Different tool names don't change the flow: always "main agent dispatches execution → snapshot → OCR review → main agent verifies and adjudicates → after PASS, gac commit".

## 6. Cross-framework portability notes

- **Stable role names, localized tool names**: the workflow docs use only "main agent / execution agent / OCR review"; framework-specific tool names appear only in mapping tables.
- **Do not make framework-specific features mandatory**: task ids, wait tools, `resumeFrom`, completion notifications are optimizations; when missing, use generic alternatives like "wait for result return / read output file".
- **Review does not depend on subagents**: OCR is a CLI that runs in any framework; the main agent runs and verifies it.
- **Snapshot, tree hash, and independent tests are generic Git/shell operations**: every framework with command execution supports them; harness files live outside the repo or in read-only storage, inaccessible to the execution agent.
- **Push is never required**: only commit (`gac -y`) is part of the loop; pushing happens only on explicit user request.
- **Skill file format**: keep standard `SKILL.md` + YAML frontmatter (`name`, `description`) so Claude Code, pi, etc. detect it directly; frameworks loading via `AGENTS.md` get a pointer and trigger conditions there.
- **Delivery transparency**: in the final report state which form (A / B / C) and framework was used, so readers can judge the independence of execution and review.
- **OCR and gac are fixed cross-framework steps**: review is run by the main agent via OCR (`open-code-review` skill); commit is run by the main agent via `gac`. If a framework has not installed the corresponding skill, install it per that skill's docs or follow the CLI usage directly; never skip or rewrite these two steps because the framework differs.
