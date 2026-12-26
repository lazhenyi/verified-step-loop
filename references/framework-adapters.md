# Cross-Framework Adaptation Guide

Accompanies [SKILL.md](../SKILL.md). Review always uses OCR on an immutable candidate commit; no verifier subagent is needed. Execution form A/B/C depends on framework capability; verification isolation L0–L3 bounds how much trust the verification deserves.

## 1. Capability probe checklist

1. Can the framework spawn an **independent-context** subagent as the execution agent?
2. Can it get **write + command execution** tools?
3. How are results returned (sync / async wait / result file / notification)?
4. Can a prior subagent session be resumed?
5. Is there an **independent session or one-shot stateless call** mode (headless CLI, new session, separate process)?
6. Can the main agent run commands/tests **outside the workspace** and write to a place the executor cannot modify (or a read-only/sandbox path)?
7. Is `ocr` available and configured (native `ocr review` or delegate mode)?
8. Is `gac` available (`gac --version`, `gac config`)? (Remote/upstream only needed if the user asks to push.)
9. Is Python 3 available to run `scripts/vsl.py`?

Execution form:
- 1+2 → **Form A** (execution subagent).
- Independent context but no role scoping → **Form B**.
- None → **Form C** (main agent executes; verification is self-attested).

## 2. Verification isolation capability levels

Record the level in the ledger and final report. Do not treat levels as equally reliable.

| Level | Environment | What it means |
|---|---|---|
| **L0** | Same agent, role switch only | Self-attested. Credibility limited; acceptable only for low-risk tasks, must be stated in delivery. |
| **L1** | Independent context, shared filesystem permissions | Independent judgment, but executor could modify harness/files; hash checks detect modification, not prevent it. |
| **L2** | Independent context, restricted write permissions | Executor cannot write harness/verification paths (e.g. read-only directory, separate OS user/container mount). |
| **L3** | Sandboxed execution, isolated read-only acceptance environment | Strongest: harness and baseline tests run in a separate sandbox / read-only mount against the candidate worktree (e.g. `git archive candidate | tar -x` into sandbox). |

Harness hashes are a detection mechanism, not permission isolation. Prefer L2/L3 when available; otherwise report the actual level honestly.

## 3. Execution forms

### Form A: Execution subagent
1. Main agent writes self-contained execution brief (frozen criteria by reference, verbatim request, test rules) → dispatches subagent → waits and reads result.
2. Main agent captures immutable candidate snapshot (temporary index → `commit-tree` candidate commit → detached worktree; `vsl snapshot`).
3. Main agent runs OCR **range review** `step_base_commit..candidate_commit`, reads full report, verifies comments, checks criteria, runs harness + baseline tests (from `step_base` against candidate), reviews test changes separately, re-verifies affected earlier steps.
4. Verdict PASS → main agent `gac -y`; verifies `HEAD^{tree}` == `candidate_tree_hash` and `HEAD^` == `step_base_commit`; on mismatch mark `needs_recovery` (no push, keep `step_base_commit`, review `step_base..HEAD` or soft reset). Push only if user explicitly asked, via separate `git push` after verification.
5. FAIL → blocking items back to executor; fix → new snapshot, new `review_id`, re-review.

### Form B: Independent session / one-shot call
- Execution context = clean session/one-shot call with the brief; no commit/push/OCR/harness edits.
- Main agent snapshots, runs OCR range review, verifies, runs harness/baseline tests, and commits with `gac -y`.
- Prefer L2/L3 isolation if the framework allows restricted paths; otherwise record L1 and rely on hash checks.

### Form C: Single-agent execution
- Main agent executes, then explicitly switches to reviewer perspective: snapshot → OCR range review → verify comments → run harness/tests → adjudicate → `gac -y` → verify tree/parent.
- This is **L0**: self-attested. State it in the plan and final report; restrict to low-risk tasks when possible. Do not claim independent verification.

## 4. Framework mapping

| Framework | Execution agent | Snapshot / OCR / commit | Notes |
|---|---|---|---|
| pi | `acp_delegate`: `worker` (investigation `researcher`) | Main agent: `vsl` (or manual snapshot) + `ocr` + `gac -y` | Wait via `acp_delegate_wait`; failed runs `resumeFrom`; reviewer role not used for review |
| Claude Code | Execution subagent (Task/Agent or `.claude/agents`) | Main agent: snapshot + `ocr` + `gac -y` | No subagent → Form B/C |
| Codex | Subagent if available; else independent session/one-shot | Main agent: snapshot + `ocr` + `gac -y` | Check `codex --help`; `AGENTS.md` may point to this skill |
| Others (Cursor, Gemini CLI, OpenCode, Windsurf, custom) | Write-capable subagent; else session; else self | Main agent: snapshot + `ocr` + `gac -y` | Else Form C (L0) |

## 5. Cross-framework notes

- **Model does judgment, CLI does discipline**: `scripts/vsl.py` enforces transitions, snapshot binding, coverage/evidence flags, bisection of retry budget, tree/parent checks, and persistence. Use it whenever Python 3 is available; manual protocol is the fallback.
- **Snapshot is generic Git**: temporary index + `git commit-tree` + detached `git worktree`; works in any framework with git and shell.
- **OCR is a CLI**: range mode `--from step_base --to candidate_commit` reads immutable objects; no workspace race.
- **Push is never required**: only `gac -y` commit inside the loop; `git push` only on explicit user request after tree/parent verification.
- **Skill format**: keep `SKILL.md` + YAML frontmatter; via `AGENTS.md` frameworks get a pointer and trigger conditions.
- **Transparency**: final report states form A/B/C, verification isolation level L0–L3, and framework used.
