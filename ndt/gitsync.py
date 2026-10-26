"""Git plumbing shared by every runner (GitHub Actions, the Mac, the master agent's account, a Claude cloud routine).

  runner()                -> "github-actions" | $NDT_RUNNER | "mac": who is running, for the run log
  pull()                  -> plain message; fast-forwards (rebasing local commits, uncommitted edits stashed)
  commit(paths, message)  -> [plain messages]; commits ONLY those paths, then pulls (rebase) and pushes, 3 tries
  log_run(kind, result)   -> appends one line to cloud/runs.md (the shared run log, committed with the run's files)

Nothing here raises on a git failure: a failed push leaves the commit in place locally and says so. Offline tests
(NDT_OFFLINE=1) never touch git.
"""

import os
import subprocess

from .clock import now_ist
from .util import ROOT

RUNS = os.path.join(ROOT, "cloud", "runs.md")
RUNS_HEAD = ("# Scheduled run log\n\nOne line per scheduled run, from any runner (GitHub Actions, the Mac, the master "
             "agent's account, a Claude cloud routine). Written by `ndt/gitsync.py log_run`; newest at the bottom.\n\n")


def runner():
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return "github-actions"
    return os.environ.get("NDT_RUNNER") or "mac"


def _git(*args, timeout=120):
    return subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True, text=True, timeout=timeout)


def _last(r):
    out = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
    return out[-1][:200] if out else "git exited %d" % r.returncode


def enabled():
    return os.environ.get("NDT_OFFLINE") != "1" and os.path.isdir(os.path.join(ROOT, ".git"))


def pull():
    if not enabled():
        return "git skipped (offline)"
    try:
        r = _git("pull", "--rebase", "--autostash", "-q")
        if r.returncode != 0:
            _git("rebase", "--abort")
            return "pull failed: %s" % _last(r)
        return "pulled"
    except (OSError, subprocess.SubprocessError) as e:
        return "pull failed: %s" % e


def commit(paths, message, push=True):
    """Commit only `paths` (files that exist, or were deleted), then push with up to 3 pull-and-retry rounds."""
    if not enabled():
        return ["git skipped (offline)"]
    rel = sorted(set(os.path.relpath(p, ROOT) for p in paths))
    if not rel:
        return ["nothing to commit"]
    said = []
    try:
        _git("add", "-A", "--", *rel)
        r = _git("diff", "--cached", "--quiet", "--", *rel)
        if r.returncode == 0:
            return ["nothing changed"]
        r = _git("commit", "-q", "-m", message, "--", *rel)
        if r.returncode != 0:
            return ["not committed: %s" % _last(r)]
        said.append("committed: %s" % message.splitlines()[0])
        if not push:
            return said
        for attempt in range(3):
            r = _git("push", "-q")
            if r.returncode == 0:
                said.append("pushed")
                return said
            p = _git("pull", "--rebase", "--autostash", "-q")
            if p.returncode != 0:
                _git("rebase", "--abort")
                said.append("push failed and the pull could not rebase (%s): the commit is kept locally; run "
                            "`git pull --rebase` and push by hand" % _last(p))
                return said
        said.append("push failed after 3 tries (%s): the commit is kept locally" % _last(r))
    except (OSError, subprocess.SubprocessError) as e:
        said.append("git failed: %s" % e)
    return said


def log_run(kind, result, when=None):
    """Append one line to cloud/runs.md. -> its path (commit it with the run's files)."""
    when = when or now_ist()
    os.makedirs(os.path.dirname(RUNS), exist_ok=True)
    new = not os.path.exists(RUNS)
    line = "- %s IST | %s | %s | %s\n" % (when.strftime("%Y-%m-%d %H:%M"), runner(), kind,
                                          " ".join(str(result).split())[:300])
    with open(RUNS, "a", encoding="utf-8") as fh:
        if new:
            fh.write(RUNS_HEAD)
        fh.write(line)
    return RUNS
