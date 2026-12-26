# verified-step-loop

A framework-agnostic looped execution & verification workflow with a programmatic state-machine gate. Break work into business-isolated steps; each step runs "main agent plans and dispatches → execution agent implements → immutable candidate snapshot (candidate commit + detached worktree) → OCR range review → main agent verifies and adjudicates". Acceptance criteria and test baselines are frozen before execution; PASS is bound to `(step_base_commit, candidate_commit, candidate_tree_hash, review_id)`. After PASS, the main agent commits with `gac -y` (pushing is optional). A mandatory final integration acceptance covers Global Invariants and cumulative regression.

## Features

- **True immutable snapshot review**: a temporary index builds the candidate Git tree, `git commit-tree` creates a candidate commit object (no branch move), and a detached worktree is the environment for acceptance tests. OCR reviews the fixed range `step_base_commit..candidate_commit` (not workspace mode), eliminating ABA races and file-set mismatches.
- **Tree/parent gate**: after PASS, `gac -y` creates the commit; the tool verifies `HEAD^{tree} == candidate_tree_hash` and `HEAD^ == step_base_commit`. On mismatch (e.g. commit hook changed files), the step goes to `needs_recovery`: the bad commit is never pushed, the original `step_base_commit` is preserved, and the full range is re-reviewed (or soft-reset then re-snapshot/re-review). Pushing only happens on explicit user request via a separate `git push`.
- **Programmatic state machine (`scripts/vsl.py`)**: `init / freeze / snapshot / review / verify / commit / recover / skip / block / finalize-ocr / finalize / status`. Enforces valid transitions, snapshot binding, coverage/verification flags, retry budget, tree/parent equality, and a persistent ledger in `.git/vsl/state.json` with Git-state reconciliation on resume.
- **Frozen criteria, baseline & independent acceptance**: acceptance criteria and test baseline are frozen and hashed before execution; the main agent runs an external acceptance harness in the candidate worktree and runs baseline tests extracted from `step_base` against the candidate implementation. Test/config/fixture changes are reviewed separately (no skipped/weakened assertions).
- **Verification isolation levels (L0–L3)**: same-agent role switch, shared-permission independent context, restricted-write independent context, or sandboxed read-only environment; the level is recorded and never overstated.
- **Business isolation & legal skipped state**: each step leaves the repo buildable/tests green on its own; optional steps can end as `SKIPPED` without breaking others.
- **No deadlock on no-code tasks**: investigation/analysis/decision steps are declared `no-code`; they skip snapshot/OCR/commit as N/A and verify deliverable evidence.
- **Retry budgets**: a task-level retry budget (configurable) covers per-step rounds and the final integration fix loop; exhaustion reports BLOCKED.
- **Requirements gate & mandatory final integration**: verbatim requirement traceability matrix, user confirmation of ambiguities, Global Invariants, cumulative regression, OCR range review of `task_base_commit..HEAD`, and verbatim requirement check at the end.

## Structure

```
SKILL.md                          # Workflow, iron rules, CLI quick start
scripts/vsl.py                    # State machine & evidence gate (Python 3 stdlib + git)
references/
  briefs.md                       # Execution brief, snapshot & adjudication record, persistent ledger
  framework-adapters.md           # Execution forms A/B/C, isolation levels L0–L3, framework mapping
  edge-cases.md                   # Failure classification, recovery, full example, cheat sheet
```

## Installation

```bash
git clone https://github.com/lazhenyi/verified-step-loop.git ~/.pi/agent/skills/verified-step-loop
```

Standard Agent Skills format (`SKILL.md` + YAML frontmatter); other frameworks use their skills directory.

## Dependencies

- **Git** (snapshot candidate commits, detached worktrees, tree/parent verification).
- **Python 3** (standard library only) for `scripts/vsl.py`; the manual protocol remains available without it.
- **OCR**: `ocr` CLI from [open-code-review](https://github.com/alibaba/open-code-review); native mode requires a configured provider, or use delegate mode with user consent.
- **gac**: `gac` CLI from [git-auto-commit](https://github.com/lazhenyi/git-auto-commit) for commits inside the loop (push is optional).

## Usage

```bash
py scripts/vsl.py init --task-base HEAD --retry-budget 12
py scripts/vsl.py freeze --step 1 --criteria criteria.md --type code --harness /path/to/harness
# ... execute step ...
py scripts/vsl.py snapshot --step 1
py scripts/vsl.py review --step 1 --background "<verbatim request + criteria>"
py scripts/vsl.py verify --step 1 --pass --evidence evidence.md --ocr-verified --criteria-passed \
  --tests-passed --test-changes-reviewed --impact-reverified --coverage-ok --invariants-ok
py scripts/vsl.py commit --step 1
# after all steps:
py scripts/vsl.py finalize-ocr
py scripts/vsl.py finalize --evidence final.md --ocr-verified --invariants-ok \
  --regression-ok --requirement-checked --isolation-checked
```

## When to Use

When the user asks for "looped execution verification", "step-by-step verification", "verify each step before moving on", "step by step verify", or when a task has multiple verifiable stages and the framework supports subagents.
