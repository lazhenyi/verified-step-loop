# verified-step-loop

A framework-agnostic looped execution & verification workflow. Break work into ordered steps; each step runs a closed loop of "main agent plans and dispatches → execution agent implements → OCR performs independent review → main agent verifies and adjudicates". Proceed only when the main agent confirms **PASS** after verifying OCR comments and acceptance criteria; on **FAIL**, send evidence back to the execution agent, fix, and re-run OCR review until it passes. After PASS, the main agent uses `gac` to generate a Conventional Commit and commit + push.

## Features

- **One loop per step**: Execute → OCR review → main-agent verification & adjudication → PASS before the next step. No merging, no skipping.
- **Separation of responsibilities**: The main agent plans, runs OCR, verifies and adjudicates, maintains the ledger, and commits + pushes. The execution agent implements only; it does not review itself, commit, or push. OCR reviews the diff with an independent model / provider, and every comment must be verified by the main agent (read code / reproduce) to separate confirmed blockers from false positives.
- **OCR code review**: The review stage uses [open-code-review](https://github.com/alibaba/open-code-review) (`ocr review`); if a native provider is unavailable, switch to delegate mode with user consent.
- **gac commit & push**: After review PASS, the main agent commits and pushes with [gac](https://github.com/lazhenyi/git-auto-commit) (`gac -y --push`); a failed commit or push does not close the step.
- **Cross-framework**: Works with pi, Claude Code, Codex, and other agent frameworks (execution forms A / B / C with automatic fallback); review does not require a review subagent.

## Structure

```
SKILL.md                          # Main workflow and iron rules
references/
  briefs.md                       # Execution brief template, OCR review & adjudication record, ledger template
  framework-adapters.md           # Cross-framework adaptation details
  edge-cases.md                   # Failure classification, OCR / gac troubleshooting, full example & cheat sheet
```

## Installation

Place this directory into your agent's skills directory (standard Agent Skills format: `SKILL.md` + YAML frontmatter):

```bash
git clone https://github.com/lazhenyi/verified-step-loop.git ~/.pi/agent/skills/verified-step-loop
```

Other frameworks work the same way (e.g. Claude Code's `.claude/skills/` or the user-level skills directory).

## Dependencies

- **OCR**: the `ocr` CLI from [open-code-review](https://github.com/alibaba/open-code-review); native mode needs a configured provider, or use delegate mode to reuse the host agent's model.
- **gac**: the `gac` CLI from [git-auto-commit](https://github.com/lazhenyi/git-auto-commit); requires access to a model and git remote push permissions.
- Prefer an execution subagent when the framework supports it; without subagents, fall back to Form B / C in the skill.

## When to Use

When the user asks for "looped execution verification", "step-by-step verification", "verify each step before moving on", "step by step verify", etc., or when a task has multiple verifiable stages and the framework supports subagents.
