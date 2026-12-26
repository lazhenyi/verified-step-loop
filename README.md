# verified-step-loop

A framework-agnostic looped execution & verification workflow. Break work into business-isolated steps; each step runs a closed loop of "main agent plans and dispatches → execution agent implements → main agent freezes an immutable candidate snapshot → OCR performs independent review → main agent verifies and adjudicates". Acceptance criteria and test baselines are frozen before execution, and every PASS is bound to a specific Git tree (`base_commit`, `candidate_tree_hash`, `review_id`). Proceed only when the main agent confirms **PASS**; on **FAIL**, send evidence back to the execution agent, fix, and re-review until it passes. After PASS, the main agent commits with `gac` (pushing is optional). End with mandatory final integration acceptance covering Global Invariants and cumulative regression.

## Features

- **Business-isolated steps**: Each step is a coherent, independently deliverable slice that leaves the repo buildable and tests green on its own; skipping an optional step does not break other steps.
- **Requirements gate & frozen criteria**: Before dispatch, the user request is quoted verbatim, traced into a requirement → step → criterion matrix, assumptions are confirmed with the user, and acceptance criteria + test baseline are frozen (hashed) so they cannot drift silently.
- **Immutable candidate snapshot**: Before review, record `base_commit`, `candidate_tree_hash`, and `review_id`. OCR reviews exactly that snapshot; the committed Git tree must equal the reviewed tree, and any content change invalidates the PASS.
- **Separation of responsibilities**: The main agent plans, snapshots, runs OCR, verifies and adjudicates, maintains the ledger, and commits. The execution agent implements only; it does not review itself, commit, or push. OCR reviews with an independent model / provider, and every comment must be verified by the main agent (read code / reproduce).
- **Independent acceptance & test-change review**: The main agent runs frozen acceptance tests from a location the execution agent cannot modify plus baseline tests from `base_commit`; any test-file modification is reviewed separately (no skipped or weakened assertions).
- **OCR code review**: Uses [open-code-review](https://github.com/alibaba/open-code-review) (`ocr review`); if a native provider is unavailable, switch to delegate mode with user consent.
- **gac commit**: After review PASS, the main agent commits with [gac](https://github.com/lazhenyi/git-auto-commit) (`gac -y`); pushing is never required for the next step and happens only if the user explicitly asks.
- **No deadlocks on no-code-change tasks**: Investigation / analysis / decision steps are declared as `no-code-change` and verified by deliverable evidence instead of OCR/commit.
- **Mandatory final integration acceptance**: Checks Global Invariants, runs cumulative regression, re-verifies steps impacted by later changes, runs OCR range review, and checks against the original user request verbatim.
- **Cross-framework**: Works with pi, Claude Code, Codex, and other agent frameworks (execution forms A / B / C with automatic fallback); review does not require a review subagent.

## Structure

```
SKILL.md                          # Main workflow and iron rules
references/
  briefs.md                       # Execution brief template, snapshot & adjudication record, ledger template
  framework-adapters.md           # Cross-framework adaptation details
  edge-cases.md                   # Failure classification, OCR / gac / snapshot troubleshooting, full example & cheat sheet
```

## Installation

Place this directory into your agent's skills directory (standard Agent Skills format: `SKILL.md` + YAML frontmatter):

```bash
git clone https://github.com/lazhenyi/verified-step-loop.git ~/.pi/agent/skills/verified-step-loop
```

Other frameworks work the same way (e.g. Claude Code's `.claude/skills/` or the user-level skills directory).

## Dependencies

- **OCR**: the `ocr` CLI from [open-code-review](https://github.com/alibaba/open-code-review); native mode needs a configured provider, or use delegate mode to reuse the host agent's model.
- **gac**: the `gac` CLI from [git-auto-commit](https://github.com/lazhenyi/git-auto-commit); requires access to a model (git remote only needed if you ask to push).
- Git (for snapshot tree hashes and commit/tree verification).
- Prefer an execution subagent when the framework supports it; without subagents, fall back to Form B / C in the skill.

## When to Use

When the user asks for "looped execution verification", "step-by-step verification", "verify each step before moving on", "step by step verify", etc., or when a task has multiple verifiable stages and the framework supports subagents.
