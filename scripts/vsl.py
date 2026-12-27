#!/usr/bin/env python3
"""vsl — lightweight state machine and evidence gate for verified-step-loop.

The CLI enforces ordering, immutable candidate snapshots (candidate commit
objects reviewed in range mode), coverage/verification flags, commit tree
equality, retry budgets, and a persistent ledger stored under .git/vsl/.

It never pushes. `gac -y` creates the commit; tree/parent verification runs
afterwards. Pushing is a separate, user-requested git push.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

STATE_VERSION = 1


# --------------------------------------------------------------------------
# git / process helpers
# --------------------------------------------------------------------------
def run(cmd, cwd=None, check=True, capture=True):
    p = subprocess.run(
        cmd,
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if check and p.returncode != 0:
        msg = (p.stderr or p.stdout or "").strip()
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(cmd)}\n{msg}")
    return p


def git(*args, check=True, cwd=None):
    return run(["git", *args], check=check, cwd=cwd)


def git_out(*args, cwd=None, check=True):
    return git(*args, cwd=cwd, check=check).stdout.strip()


def git_dir() -> Path:
    out = git_out("rev-parse", "--git-dir")
    p = Path(out)
    if not p.is_absolute():
        p = Path.cwd() / p
    return p.resolve()


def state_file() -> Path:
    return git_dir() / "vsl" / "state.json"


def load_state():
    f = state_file()
    if not f.exists():
        die("no vsl state found; run 'vsl init' first")
    return json.loads(f.read_text(encoding="utf-8"))


def save_state(state):
    f = state_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def die(msg, code=2):
    print(f"vsl: error: {msg}", file=sys.stderr)
    sys.exit(code)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def workspace_tree_hash() -> str:
    """Hash the working tree (tracked + untracked, non-ignored) using a temp index."""
    fd, idx = tempfile.mkstemp(prefix="vsl-index-")
    os.close(fd)
    try:
        env = dict(os.environ, GIT_INDEX_FILE=idx)
        subprocess.run(["git", "read-tree", "HEAD"], check=True, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run(["git", "add", "-A"], check=True, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out = subprocess.run(["git", "write-tree"], check=True, env=env,
                             text=True, stdout=subprocess.PIPE).stdout.strip()
        return out
    finally:
        try:
            os.unlink(idx)
        except OSError:
            pass


def worktree_dirty() -> str:
    return git_out("status", "--porcelain")


def find_step(state, step_id):
    for s in state["steps"]:
        if str(s["id"]) == str(step_id):
            return s
    die(f"unknown step: {step_id}")


def remove_worktree(path: str | None):
    if not path:
        return
    p = Path(path)
    if not p.exists():
        return
    subprocess.run(["git", "worktree", "remove", "--force", str(p)],
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def new_review_id():
    return "vsl-" + uuid.uuid4().hex[:16]


def find_key(obj, keys):
    """Depth-first search for the first matching key in nested JSON."""
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and isinstance(obj[k], (str, int)):
                return str(obj[k])
        for v in obj.values():
            r = find_key(v, keys)
            if r:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, keys)
            if r:
                return r
    return None


def contains_skipped_files(data, in_coverage=False):
    """Look for explicit evidence of omitted files, including nested reports."""
    if isinstance(data, dict):
        for key, value in data.items():
            if key == "skipped_files" or (in_coverage and key == "skipped"):
                if isinstance(value, str):
                    if value.strip() not in ("", "0", "[]", "{}"):
                        return True
                elif value:
                    return True
            if contains_skipped_files(value, key == "coverage"):
                return True
    elif isinstance(data, list):
        return any(contains_skipped_files(value) for value in data)
    return False


def coverage_from_report(data):
    """Return True/False if coverage completeness is detectable, else None."""
    if contains_skipped_files(data):
        return False
    total = find_key(data, ["total_files"])
    reviewed = find_key(data, ["reviewed_files"])
    rate = None
    if isinstance(data, dict):
        for k in ("coverage_rate", "coverageRate"):
            if k in data:
                rate = data[k]
        cov = data.get("coverage")
        if isinstance(cov, dict):
            rate = cov.get("rate", cov.get("coverage_rate", rate))
            total = cov.get("total", total)
            reviewed = cov.get("reviewed", reviewed)
    known = []
    try:
        if rate is not None:
            known.append(float(rate) == 1.0)
    except (TypeError, ValueError):
        pass
    try:
        if total is not None and reviewed is not None:
            known.append(int(total) == int(reviewed))
    except (TypeError, ValueError):
        pass
    return all(known) if known else None


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------
def validate_artifact(path, digest, label):
    if not path or not digest or not Path(path).is_file():
        die(f"missing {label}")
    if sha256_file(Path(path)) != digest:
        die(f"{label} changed since it was recorded")


def validate_frozen(step):
    validate_artifact(step["criteria_file"], step["criteria_sha256"], "criteria")
    if step.get("harness_path"):
        validate_artifact(step["harness_path"], step["harness_sha256"], "harness")


def validate_review(step):
    validate_artifact(step.get("review_report"), step.get("review_report_sha256"), "OCR report")


def validate_evidence(step):
    ev = step.get("evidence") or {}
    validate_artifact(ev.get("path"), ev.get("sha256"), "evidence")


def expected_head(state):
    return next((s["commit"] for s in reversed(state["steps"])
                 if s["status"] == "committed" and s.get("commit")), state["task_base_commit"])


def validate_history(state):
    if git_out("rev-parse", "HEAD") != expected_head(state):
        die("HEAD differs from recorded committed history")


def cmd_init(args):
    f = state_file()
    if f.exists() and not args.force:
        die("state already exists; use --force to reinitialize")
    if worktree_dirty() and not args.allow_dirty:
        die("working tree is not clean; commit/stash changes or pass --allow-dirty")
    task_base = git_out("rev-parse", args.task_base + "^{commit}")
    if task_base != git_out("rev-parse", "HEAD"):
        die("task base must equal HEAD")
    if args.retry_budget < 1:
        die("retry budget must be positive")
    state = {
        "version": STATE_VERSION,
        "task_base_commit": task_base,
        "retry_budget": args.retry_budget,
        "rounds_used": 0,
        "global_invariants": [],
        "steps": [],
        "final": {},
        "created_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
    }
    save_state(state)
    print(f"initialized vsl state; task_base_commit={task_base}")


def cmd_freeze(args):
    state = load_state()
    if state.get("final", {}).get("completed"):
        die("task already finalized")
    if any(s["status"] not in ("committed", "skipped") for s in state["steps"]):
        die("previous step is unfinished")
    validate_history(state)
    if not args.step or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in args.step):
        die("invalid step id")
    if any(str(s["id"]) == str(args.step) for s in state["steps"]):
        die(f"step {args.step} already exists")
    if args.type == "code" and worktree_dirty():
        die("working tree is not clean; commit/stash changes before freezing a step")
    if not args.criteria:
        die("--criteria <file> is required (frozen acceptance criteria)")
    criteria = Path(args.criteria)
    if not criteria.is_file():
        die(f"criteria file not found: {criteria}")
    harness_path = harness_sha = None
    if args.harness:
        hp = Path(args.harness).resolve()
        if not hp.is_file():
            die(f"harness file not found: {hp}")
        harness_path, harness_sha = str(hp), sha256_file(hp)
    step = {
        "id": str(args.step),
        "name": args.name or str(args.step),
        "type": args.type,
        "optional": bool(args.optional),
        "status": "executing",
        "step_base_commit": git_out("rev-parse", "HEAD"),
        "criteria_file": str(criteria.resolve()),
        "criteria_sha256": sha256_file(criteria),
        "harness_path": harness_path,
        "harness_sha256": harness_sha,
        "round": 0,
        "candidate_commit": None,
        "candidate_tree_hash": None,
        "candidate_worktree": None,
        "review_id": None,
        "review_report": None,
        "review_report_sha256": None,
        "review_coverage_ok": None,
        "verdict": None,
        "evidence": None,
        "commit": None,
        "commit_tree": None,
        "note": "",
    }
    state["final"] = {}
    state["steps"].append(step)
    save_state(state)
    print(f"frozen step {step['id']} ({step['type']}): criterion_sha256={step['criteria_sha256']} base={step['step_base_commit']}")


def cmd_snapshot(args):
    state = load_state()
    step = find_step(state, args.step)
    if step["status"] not in ("executing", "failed", "reviewing"):
        die(f"cannot snapshot step in status {step['status']}")
    if state["rounds_used"] >= state["retry_budget"]:
        step["status"] = "blocked"
        step["note"] = "task retry budget exhausted"
        save_state(state)
        die("task retry budget exhausted; step marked blocked", 3)
    if step["type"] == "no-code":
        die("no-code step does not need a snapshot; run review --no-code then verify")
    if step["step_base_commit"] != git_out("rev-parse", "HEAD"):
        die("HEAD has moved from step_base_commit; run recover/status before snapshotting")
    validate_frozen(step)
    remove_worktree(step.get("candidate_worktree"))
    round_no = step["round"] + 1
    tree = workspace_tree_hash()
    base_tree = git_out("rev-parse", step["step_base_commit"] + "^{tree}")
    if tree == base_tree:
        state["rounds_used"] += 1
        step.update(status="failed", verdict="FAIL", round=round_no)
        save_state(state)
        die("no workspace changes for a code step; this is a FAIL, not a no-code step")
    candidate = run(["git", "commit-tree", tree, "-p", step["step_base_commit"],
                     "-m", f"vsl candidate: step {step['id']} round {round_no}"]).stdout.strip()
    wt_root = git_dir() / "vsl" / "worktrees"
    wt_root.mkdir(parents=True, exist_ok=True)
    wt = wt_root / f"step-{step['id']}-r{round_no}"
    run(["git", "worktree", "add", "--detach", str(wt), candidate])
    state["rounds_used"] += 1
    step.update({
        "round": round_no,
        "status": "reviewing",
        "candidate_commit": candidate,
        "candidate_tree_hash": tree,
        "candidate_worktree": str(wt),
        "review_id": None,
        "review_report": None,
        "review_report_sha256": None,
        "review_coverage_ok": None,
        "verdict": None,
        "evidence": None,
    })
    save_state(state)
    print(f"snapshot: candidate_commit={candidate}\ncandidate_tree_hash={tree}\nworktree={wt}")


def cmd_review(args):
    state = load_state()
    step = find_step(state, args.step)
    if step["type"] == "no-code":
        if step["status"] not in ("executing", "failed", "reviewing"):
            die(f"cannot review no-code step in status {step['status']}")
        step["status"] = "reviewing"
        step["review_id"] = "no-code"
        save_state(state)
        print("review: no-code step, OCR review skipped (N/A)")
        return
    if step["status"] != "reviewing":
        die(f"step must be in 'reviewing' status (snapshot first); current: {step['status']}")
    if not shutil.which("ocr"):
        die("ocr CLI not found in PATH", 2)
    validate_frozen(step)
    bg = args.background or Path(step["criteria_file"]).read_text(encoding="utf-8")
    report = git_dir() / "vsl" / "reports" / f"step-{step['id']}-r{step['round']}.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    cmd = [shutil.which("ocr") or "ocr", "review", "--audience", "agent", "--analysis", "--format", "json",
           "--from", step["step_base_commit"], "--to", step["candidate_commit"],
           "--output", str(report), "--background", bg]
    report.unlink(missing_ok=True)
    step.update(review_id=None, review_report=None, review_report_sha256=None, review_coverage_ok=None)
    save_state(state)
    p = run(cmd, check=False)
    if p.returncode != 0:
        step["note"] = f"OCR failed: {(p.stderr or p.stdout).strip()[:500]}"
        save_state(state)
        print(step["note"], file=sys.stderr)
        sys.exit(p.returncode or 1)
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        die("invalid OCR JSON report")
    if not isinstance(data, dict) or not data:
        die("empty or invalid OCR report")
    rid = find_key(data, ["review_id", "session_id", "run_id"]) or new_review_id()
    cov = coverage_from_report(data)
    step["review_id"] = rid
    step["review_report"] = str(report)
    step["review_report_sha256"] = sha256_file(report)
    step["review_coverage_ok"] = cov
    save_state(state)
    print(f"review: review_id={rid}\nreport={report}\ncoverage_complete={cov}")


def cmd_verify(args):
    state = load_state()
    step = find_step(state, args.step)
    if step["status"] != "reviewing":
        die("verification requires reviewing status")
    validate_frozen(step)
    if args.fail == args.pass_:
        die("specify exactly one of --pass or --fail")
    if not args.evidence:
        die("--evidence <file> is required")
    ev = Path(args.evidence)
    if not ev.is_file() or not ev.read_bytes().strip():
        die(f"evidence file not found: {ev}")
    if args.fail:
        step["verdict"] = "FAIL"
        step["status"] = "failed"
        step["evidence"] = {"path": str(ev.resolve()), "sha256": sha256_file(ev)}
        save_state(state)
        print("verdict: FAIL recorded")
        return
    if not args.pass_:
        die("specify --pass or --fail")

    checks = {
        "ocr_verified": bool(args.ocr_verified),
        "criteria_passed": bool(args.criteria_passed),
        "tests_passed": bool(args.tests_passed),
        "test_changes_reviewed": bool(args.test_changes_reviewed),
        "impact_reverified": bool(args.impact_reverified),
        "invariants_ok": bool(args.invariants_ok),
    }
    coverage_flag = args.coverage_ok
    if step["type"] == "code":
        if step["status"] != "reviewing" or not step["candidate_commit"]:
            die("no active snapshot for verification")
        if not step.get("review_report"):
            die("OCR review has not run for this snapshot")
        validate_review(step)
        if git_out("rev-parse", "HEAD") != step["step_base_commit"]:
            die("HEAD moved since snapshot")
        if git_out("status", "--porcelain", cwd=step["candidate_worktree"]):
            die("candidate worktree is dirty")
        if git_out("rev-parse", "HEAD", cwd=step["candidate_worktree"]) != step["candidate_commit"]:
            die("candidate worktree HEAD changed")
        if workspace_tree_hash() != step["candidate_tree_hash"]:
            die("workspace changed since snapshot; re-snapshot and re-review before PASS")
        cov = step.get("review_coverage_ok")
        if cov is False and not coverage_flag:
            die("OCR coverage incomplete; complete coverage or manually review skipped files and pass --coverage-ok")
        if cov is None and not coverage_flag:
            die("coverage not detectable from OCR report; pass --coverage-ok after checking every file")
        required = ["ocr_verified", "criteria_passed", "tests_passed",
                    "test_changes_reviewed", "impact_reverified", "invariants_ok"]
        missing = [k for k in required if not checks[k]]
        if missing:
            die("PASS requires all verification flags: " + ", ".join("--" + m.replace("_", "-") for m in missing))
    else:
        required = ["criteria_passed"]
        missing = [k for k in required if not checks[k]]
        if missing:
            die("PASS requires: --criteria-passed")

    step["verdict"] = "PASS"
    step["status"] = "ready_to_commit"
    step["evidence"] = {
        "path": str(ev.resolve()),
        "sha256": sha256_file(ev),
        "checks": checks,
        "coverage_ok": coverage_flag or step.get("review_coverage_ok"),
    }
    save_state(state)
    print("verdict: PASS recorded; ready to commit")


def cmd_commit(args):
    state = load_state()
    step = find_step(state, args.step)
    if step["status"] != "ready_to_commit":
        die(f"step must be ready_to_commit; current: {step['status']}")
    validate_frozen(step)
    validate_evidence(step)
    if step["type"] == "no-code":
        validate_history(state)
        if worktree_dirty():
            die("no-code step has workspace changes")
        step["status"] = "committed"
        save_state(state)
        print("no-code step: no commit needed; step closed")
        return
    validate_review(step)
    if git_out("rev-parse", "HEAD") != step["step_base_commit"]:
        die("HEAD != step_base_commit; history moved unexpectedly; run status/recover")
    cur_tree = workspace_tree_hash()
    if cur_tree != step["candidate_tree_hash"]:
        step["status"] = "failed"
        step["verdict"] = "FAIL"
        step["note"] = "workspace changed after PASS; previous PASS invalidated"
        save_state(state)
        die("workspace differs from reviewed candidate; PASS invalidated; re-snapshot/re-review")
    if not shutil.which("gac"):
        die("gac CLI not found in PATH")
    commit_ref = git_out("symbolic-ref", "-q", "HEAD", check=False)
    p = run([shutil.which("gac") or "gac", "-y"], check=False)
    if p.returncode != 0:
        step["note"] = f"gac failed: {(p.stderr or p.stdout).strip()[:500]}"
        save_state(state)
        print(step["note"], file=sys.stderr)
        sys.exit(p.returncode or 1)
    new_head = git_out("rev-parse", "HEAD")
    if new_head == step["step_base_commit"]:
        die("gac produced no commit")
    head_tree = git_out("rev-parse", "HEAD^{tree}")
    parent = git_out("rev-parse", "HEAD^", check=False)
    if head_tree != step["candidate_tree_hash"] or parent != step["step_base_commit"]:
        step["status"] = "needs_recovery"
        step["bad_commit"] = new_head
        step["bad_ref"] = commit_ref
        step["note"] = (
            "committed tree/parent mismatch: "
            f"HEAD^{{tree}}={head_tree} candidate={step['candidate_tree_hash']} "
            f"parent={parent} step_base={step['step_base_commit']}. "
            "Do NOT push. Preserve step_base_commit; review full range step_base..HEAD "
            "or run 'vsl recover --step <id> --soft-reset' then re-snapshot/re-review."
        )
        save_state(state)
        die(step["note"], 4)
    remove_worktree(step.get("candidate_worktree"))
    step["status"] = "committed"
    step["commit"] = new_head
    step["commit_tree"] = head_tree
    save_state(state)
    print(f"committed: {new_head} (tree={head_tree} matches candidate)")


def cmd_recover(args):
    state = load_state()
    step = find_step(state, args.step)
    if args.soft_reset:
        if step["status"] != "needs_recovery":
            die("soft-reset recovery requires status 'needs_recovery'")
        if not step.get("bad_commit") or git_out("rev-parse", "HEAD") != step["bad_commit"]:
            die("HEAD differs from recorded bad commit; refusing soft-reset recovery")
        if "bad_ref" in step and git_out("symbolic-ref", "-q", "HEAD", check=False) != step["bad_ref"]:
            die("current branch differs from recorded recovery branch; refusing soft-reset recovery")
        run(["git", "reset", "--soft", step["step_base_commit"]])
        remove_worktree(step.get("candidate_worktree"))
        step["status"] = "failed"
        step["verdict"] = "FAIL"
        step["bad_commit"] = None
        step.pop("bad_ref", None)
        step["candidate_commit"] = None
        step["candidate_tree_hash"] = None
        step["note"] = "recovered by soft reset to step_base_commit; re-run snapshot/review (range covers all changes)"
        save_state(state)
        print("soft reset to step_base_commit; re-snapshot and re-review the full diff")
    else:
        print(json.dumps(step, indent=2, ensure_ascii=False))


def cmd_skip(args):
    state = load_state()
    step = find_step(state, args.step)
    if not step["optional"]:
        die("only optional steps may be skipped")
    if step["status"] not in ("executing", "failed", "reviewing", "blocked"):
        die("cannot skip step in current status")
    validate_history(state)
    if worktree_dirty():
        die("clean workspace before skipping")
    if not args.reason.strip():
        die("skip requires a reason")
    step["status"] = "skipped"
    step["note"] = args.reason or "skipped"
    save_state(state)
    print(f"step {step['id']} marked SKIPPED")


def cmd_block(args):
    state = load_state()
    step = find_step(state, args.step)
    if step["status"] not in ("executing", "failed", "reviewing"):
        die("cannot block step in current status")
    step["status"] = "blocked"
    step["note"] = args.reason or "blocked"
    save_state(state)
    print(f"step {step['id']} marked BLOCKED")


def cmd_finalize_ocr(args):
    state = load_state()
    for s in state["steps"]:
        if s["status"] not in ("committed", "skipped"):
            die(f"step {s['id']} is not finished ({s['status']}); run finalize-ocr after all steps")
    if not shutil.which("ocr"):
        die("ocr CLI not found in PATH")
    validate_history(state)
    if worktree_dirty():
        die("working tree is dirty")
    reviewed_head = git_out("rev-parse", "HEAD")
    reviewed_tree = git_out("rev-parse", reviewed_head + "^{tree}")
    state["final"] = {}
    save_state(state)
    report = git_dir() / "vsl" / "reports" / "final.json"
    report.unlink(missing_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    cmd = [shutil.which("ocr") or "ocr", "review", "--audience", "agent", "--analysis", "--format", "json",
           "--from", state["task_base_commit"], "--to", reviewed_head,
           "--output", str(report), "--background", args.background or "final integration review"]
    p = run(cmd, check=False)
    if p.returncode != 0:
        die(f"final OCR failed: {(p.stderr or p.stdout).strip()[:500]}", p.returncode or 1)
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        die("invalid final OCR JSON report")
    if not isinstance(data, dict) or not data:
        die("empty or invalid final OCR report")
    if git_out("rev-parse", "HEAD") != reviewed_head:
        die("HEAD moved during final review")
    state["final"] = {
        "ocr_report": str(report),
        "ocr_report_sha256": sha256_file(report),
        "review_id": find_key(data, ["review_id", "session_id", "run_id"]) or new_review_id(),
        "head": reviewed_head,
        "tree": reviewed_tree,
        "coverage_complete": coverage_from_report(data),
    }
    save_state(state)
    print(f"final OCR report: {report} (review_id={state['final']['review_id']})")


def cmd_finalize(args):
    state = load_state()
    bad = [s["id"] for s in state["steps"] if s["status"] not in ("committed", "skipped")]
    if bad:
        die(f"steps not finished: {bad}")
    if worktree_dirty():
        die("working tree is not clean at finalization")
    if not args.evidence or not Path(args.evidence).is_file():
        die("--evidence <file> is required")
    validate_history(state)
    if not state["steps"]:
        die("no steps registered")
    if not Path(args.evidence).read_bytes().strip():
        die("empty final evidence")
    for step in state["steps"]:
        validate_frozen(step)
        if step["status"] == "committed":
            validate_evidence(step)
            if step["type"] == "code":
                validate_review(step)
    has_code = any(s["status"] == "committed" and s["type"] == "code" for s in state["steps"])
    if has_code and not state.get("final", {}).get("ocr_report"):
        die("run 'vsl finalize-ocr' before finalize for code steps")
    if has_code:
        final = state["final"]
        validate_artifact(final.get("ocr_report"), final.get("ocr_report_sha256"), "final OCR report")
        if final.get("head") != git_out("rev-parse", "HEAD") or final.get("tree") != git_out("rev-parse", "HEAD^{tree}"):
            die("final OCR is stale")
        if final.get("coverage_complete") is not True and not args.coverage_ok:
            die("final coverage incomplete or unknown; manually review and attest --coverage-ok")
    required = {
        "ocr_verified": args.ocr_verified,
        "invariants_ok": args.invariants_ok,
        "regression_ok": args.regression_ok,
        "requirement_checked": args.requirement_checked,
        "isolation_checked": args.isolation_checked,
    }
    missing = [k for k, v in required.items() if not v]
    if missing:
        die("finalize requires: " + ", ".join("--" + m.replace("_", "-") for m in missing))
    state["final"].update({
        "completed": True,
        "evidence": {"path": str(Path(args.evidence).resolve()), "sha256": sha256_file(Path(args.evidence))},
        "checks": required,
        "head": git_out("rev-parse", "HEAD"),
        "tree": git_out("rev-parse", "HEAD^{tree}"),
    })
    save_state(state)
    print("final integration acceptance recorded: PASS")


def cmd_status(args):
    state = load_state()
    if args.json:
        print(json.dumps(state, indent=2, ensure_ascii=False))
        return
    head = git_out("rev-parse", "HEAD")
    print(f"task_base_commit={state['task_base_commit']} HEAD={head} dirty={bool(worktree_dirty())}")
    print(f"retry budget: {state['rounds_used']}/{state['retry_budget']}")
    print(f"{'step':<6} {'type':<8} {'status':<16} {'optional':<8} round  candidate/review_id")
    for s in state["steps"]:
        print(f"{s['id']:<6} {s['type']:<8} {s['status']:<16} {str(s['optional']):<8} {s['round']:<6} "
              f"{s.get('candidate_commit') or '-'} / {s.get('review_id') or '-'}")
    if state.get("final"):
        print(f"final: {json.dumps({k: v for k, v in state['final'].items() if k in ('review_id', 'completed', 'head', 'tree')}, ensure_ascii=False)}")
    # resume guide
    for s in state["steps"]:
        st = s["status"]
        hint = {
            "executing": "run execution, then 'vsl snapshot --step " + s["id"] + "'",
            "reviewing": ("verify this snapshot" if s.get("review_id") else "run 'vsl review --step " + s["id"] + "' then verify"),
            "failed": "fix blocking items, then 'vsl snapshot --step " + s["id"] + "'",
            "ready_to_commit": "run 'vsl commit --step " + s["id"] + "'",
            "needs_recovery": "do NOT push; 'vsl recover --step " + s["id"] + " --soft-reset' then re-snapshot/re-review",
            "blocked": "report blocker to user",
            "pending": "freeze/execute this step",
        }.get(st)
        if hint:
            print(f"next: step {s['id']}: {hint}")
            return
    if not state.get("final", {}).get("completed"):
        print("next: 'vsl finalize-ocr' (if code steps) then 'vsl finalize ...'")
    else:
        print("all done: final integration acceptance recorded")


def main():
    ap = argparse.ArgumentParser(prog="vsl", description="State machine and evidence gate for verified-step-loop")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init")
    p.add_argument("--task-base", default="HEAD")
    p.add_argument("--retry-budget", type=int, default=12)
    p.add_argument("--force", action="store_true")
    p.add_argument("--allow-dirty", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("freeze")
    p.add_argument("--step", required=True)
    p.add_argument("--name", default="")
    p.add_argument("--criteria", required=True)
    p.add_argument("--type", choices=["code", "no-code"], default="code")
    p.add_argument("--optional", action="store_true")
    p.add_argument("--harness", default="")
    p.set_defaults(func=cmd_freeze)

    p = sub.add_parser("snapshot")
    p.add_argument("--step", required=True)
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("review")
    p.add_argument("--step", required=True)
    p.add_argument("--background", default="")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("verify")
    p.add_argument("--step", required=True)
    p.add_argument("--pass", dest="pass_", action="store_true")
    p.add_argument("--fail", action="store_true")
    p.add_argument("--evidence", required=True)
    for name in ["ocr-verified", "criteria-passed", "tests-passed", "test-changes-reviewed",
                 "impact-reverified", "coverage-ok", "invariants-ok"]:
        p.add_argument("--" + name, dest=name.replace("-", "_"), action="store_true")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("commit")
    p.add_argument("--step", required=True)
    p.set_defaults(func=cmd_commit)

    p = sub.add_parser("recover")
    p.add_argument("--step", required=True)
    p.add_argument("--soft-reset", action="store_true")
    p.set_defaults(func=cmd_recover)

    p = sub.add_parser("skip")
    p.add_argument("--step", required=True)
    p.add_argument("--reason", default="")
    p.set_defaults(func=cmd_skip)

    p = sub.add_parser("block")
    p.add_argument("--step", required=True)
    p.add_argument("--reason", default="")
    p.set_defaults(func=cmd_block)

    p = sub.add_parser("finalize-ocr")
    p.add_argument("--background", default="")
    p.set_defaults(func=cmd_finalize_ocr)

    p = sub.add_parser("finalize")
    p.add_argument("--evidence", required=True)
    for name in ["ocr-verified", "invariants-ok", "regression-ok",
                 "requirement-checked", "isolation-checked"]:
        p.add_argument("--" + name, dest=name.replace("-", "_"), action="store_true")
    p.add_argument("--coverage-ok", action="store_true")
    p.set_defaults(func=cmd_finalize)

    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    args = ap.parse_args()
    try:
        args.func(args)
    except RuntimeError as e:
        die(str(e))


if __name__ == "__main__":
    main()
