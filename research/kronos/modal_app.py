"""Kronos on Modal's GPUs (EXP-20 past days, EXP-20b live): the toolkit stays standard-library Python on the Mac;
only this file needs Modal (pip install modal, in its own venv: ~/.ndt-modal).

    ~/.ndt-modal/bin/modal deploy research/kronos/modal_app.py          # the live schedule (Mon-Fri, IST)
    ~/.ndt-modal/bin/modal run research/kronos/modal_app.py::probe --model base       # time one batch
    ~/.ndt-modal/bin/modal run research/kronos/modal_app.py::backtest --model base    # EXP-20, past days

Live (EXP-20b), all on Modal, no GitHub minutes:
  forecast  09:20, 10:20 ... 14:20 IST  clone the repo, tools/kronoslive.py cases (Yahoo bars), Kronos paths on a T4,
                                        seal forward-kronos/<date>/<HHMM>.json, rebuild site/kronos.html, push
  close     15:50 IST                   tools/kronoslive.py grade (+ learn), rebuild the page, push
Git access: a write deploy key for this one repository only (Modal secret "ndt-github", DEPLOY_KEY).
Measurement only: nothing here places, sizes or changes an order or a rule.
"""

import os
import subprocess
import time

import modal

KRONOS_COMMIT = "67b630e67f6a18c9e9be918d9b4337c960db1e9a"
REPO = "git@github.com:Porcedious/nse-day-trader.git"
HERE = os.path.dirname(os.path.abspath(__file__))
SIZES = {"mini": "NeoQuasar/Kronos-mini", "small": "NeoQuasar/Kronos-small", "base": "NeoQuasar/Kronos-base"}


# F2 (code review, 2026-11-16): pinned to each repo's commit as read that day -- the image already has these
# exact files cached, so this changes no model; it only stops a future `modal deploy` from silently picking up
# a changed upload. _download_weights() runs inside Modal's remote build sandbox (no access to this Mac's
# files), so this is kept identical to run_kronos.py's REVISIONS by hand rather than imported across that
# boundary; a mismatch would only show up as a different revision being fetched, never silently.
REVISIONS = {
    "NeoQuasar/Kronos-mini": "f4e68697d9d5aed55cef5c96aabc3376bcad9f81",
    "NeoQuasar/Kronos-small": "901c26c1332695a2a8f243eb2f37243a37bea320",
    "NeoQuasar/Kronos-base": "2b554741eca47781b64468546e77fef3e85130e6",
    "NeoQuasar/Kronos-Tokenizer-2k": "26966d0035065a0cae0ebad7af8ece35bc1fb51c",
    "NeoQuasar/Kronos-Tokenizer-base": "0e0117387f39004a9016484a186a908917e22426",
}


def _download_weights():
    from huggingface_hub import snapshot_download
    for name, rev in REVISIONS.items():
        snapshot_download(name, revision=rev)


gpu_image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git")
    .pip_install("torch==2.5.1", "numpy==1.26.4", "pandas==2.2.2", "einops==0.8.1", "huggingface_hub==0.33.1",
                 "safetensors==0.6.2", "tqdm==4.67.1")
    .run_commands("git clone -q https://github.com/shiyu-coder/Kronos.git /opt/Kronos",
                  "git -C /opt/Kronos checkout -q " + KRONOS_COMMIT)
    .run_function(_download_weights)
    .add_local_file(os.path.join(HERE, "run_kronos.py"), "/opt/run_kronos.py")
)
cpu_image = modal.Image.debian_slim(python_version="3.12").apt_install("git", "openssh-client", "tzdata")
app = modal.App("nse-kronos")
github = modal.Secret.from_name("ndt-github")


def _paths(cases_jsonl, model, paths, full, probe=0, only_run=None, top_p=0.9, max_context=None):
    os.makedirs("/tmp/k", exist_ok=True)
    with open("/tmp/k/cases.jsonl", "w") as fh:
        fh.write(cases_jsonl)
    cmd = ["python", "/opt/run_kronos.py", "--kronos", "/opt/Kronos", "--cases", "/tmp/k/cases.jsonl",
           "--out", "/tmp/k/preds.jsonl", "--model", model, "--paths", str(paths), "--device", "cuda",
           "--probe", str(probe), "--top-p", str(top_p)]
    if max_context:
        cmd += ["--max-context", str(max_context)]
    if full:
        cmd.append("--full")
    if only_run:
        cmd += ["--only-run", only_run]
    t0 = time.time()
    subprocess.run(cmd, check=True)
    with open("/tmp/k/preds.jsonl") as fh:
        return fh.read(), round(time.time() - t0, 1)


@app.function(image=gpu_image, gpu="T4", timeout=20 * 60)
def kronos_live(cases_jsonl: str, model: str, paths: int):
    return _paths(cases_jsonl, model, paths, full=True)                     # top_p 0.9, max_context default: unchanged


@app.function(image=gpu_image, gpu="T4", timeout=6 * 60 * 60)
def kronos_backtest(cases_jsonl: str, model: str, paths: int, probe: int = 0, only_run: str = ""):
    return _paths(cases_jsonl, model, paths, full=False, probe=probe, only_run=only_run or None)


@app.function(image=gpu_image, gpu="T4", timeout=6 * 60 * 60)
def kronos_p2(cases_jsonl: str, model: str, paths: int, top_p: float, max_context: int, probe: int = 0):
    """P2 (EXPERIMENTS.md, 2026-11-16): the small settings grid, never touching EXP-20/EXP-20b's own calls above."""
    return _paths(cases_jsonl, model, paths, full=False, probe=probe, top_p=top_p, max_context=max_context)


# ---- the live schedule ------------------------------------------------------------------------------------------

def _sh(cmd, cwd=None, check=True):
    print("$", cmd if isinstance(cmd, str) else " ".join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), text=True, capture_output=True)
    print((r.stdout or "")[-3000:], (r.stderr or "")[-2000:], flush=True)
    if check and r.returncode:
        raise RuntimeError("failed: %s" % cmd)
    return r


def _checkout():
    key = os.path.expanduser("~/.ssh/id_ed25519")
    os.makedirs(os.path.dirname(key), exist_ok=True)
    with open(key, "w") as fh:
        fh.write(os.environ["DEPLOY_KEY"].strip() + "\n")
    os.chmod(key, 0o600)
    os.environ["GIT_SSH_COMMAND"] = "ssh -i %s -o StrictHostKeyChecking=accept-new" % key
    os.environ["TZ"] = "Asia/Kolkata"
    os.environ["NDT_RUNNER"] = "modal"
    _sh(["git", "clone", "-q", "--depth", "30", REPO, "/repo"])
    _sh("git config user.name 'nse-kronos (modal)' && git config user.email 'nse-kronos@users.noreply.github.com'",
        cwd="/repo")
    return "/repo"


def _push(repo, message):
    _sh("python3 tools/kronospage.py", cwd=repo)
    _sh("git add forward-kronos site/kronos.html && (test -f KRONOS.md && git add KRONOS.md || true)", cwd=repo)
    if _sh("git diff --cached --quiet", cwd=repo, check=False).returncode == 0:
        print("nothing to commit")
        return
    _sh(["git", "commit", "-q", "-m", message], cwd=repo)
    for i in range(5):
        if _sh("git pull --rebase -q && git push -q", cwd=repo, check=False).returncode == 0:
            return
        time.sleep(5 + 5 * i)
    raise RuntimeError("push failed")


@app.function(image=cpu_image, secrets=[github], timeout=25 * 60,
              schedule=modal.Cron("20 9-14 * * 1-5", timezone="Asia/Kolkata"))
def forecast():
    repo = _checkout()
    _sh("python3 -c \"import sys; sys.path[:0]=['tools']; import cloud; cloud.prepare()\"", cwd=repo)
    r = _sh("python3 tools/kronoslive.py cases", cwd=repo)
    if not os.path.exists(os.path.join(repo, "data/kronos-live/cases.jsonl")) or "cases for" not in r.stdout:
        return r.stdout.strip()
    model = _sh("python3 tools/kronoslive.py setting model", cwd=repo).stdout.strip()
    paths = int(_sh("python3 tools/kronoslive.py setting paths", cwd=repo).stdout.strip())
    with open(os.path.join(repo, "data/kronos-live/cases.jsonl")) as fh:
        preds, took = kronos_live.remote(fh.read(), model, paths)
    with open(os.path.join(repo, "data/kronos-live/preds.jsonl"), "w") as fh:
        fh.write(preds)
    out = _sh(["python3", "tools/kronoslive.py", "seal", "--preds", "data/kronos-live/preds.jsonl",
               "--runtime", str(took)], cwd=repo).stdout.strip()
    _push(repo, "Kronos forecast %s (modal)" % time.strftime("%Y-%m-%d %H:%M IST"))
    return out


@app.function(image=cpu_image, secrets=[github], timeout=15 * 60,
              schedule=modal.Cron("50 15 * * 1-5", timezone="Asia/Kolkata"))
def close():
    repo = _checkout()
    out = _sh("python3 tools/kronoslive.py grade", cwd=repo).stdout.strip()
    _push(repo, "Kronos close %s (modal)" % time.strftime("%Y-%m-%d %H:%M IST"))
    return out


# ---- from the Mac -----------------------------------------------------------------------------------------------

@app.local_entrypoint()
def probe(model: str = "base", paths: int = 20, batches: int = 1):
    """Time `batches` past-days batches (240 rows x 71 steps each) on a T4. Commits nothing."""
    cases = open(os.path.join(HERE, "..", "..", "data", "kronos", "cases.jsonl")).read()
    _, took = kronos_backtest.remote(cases, SIZES.get(model, model), paths, probe=batches)
    print("%s: %d batch(es) in %.0f s on a T4 (load included)" % (model, batches, took))


@app.local_entrypoint()
def backtest(model: str = "base", paths: int = 20, only_run: str = ""):
    """EXP-20 past days for one size -> research/kronos/<size>/preds.jsonl (then grade on the Mac)."""
    cases = open(os.path.join(HERE, "..", "..", "data", "kronos", "cases.jsonl")).read()
    preds, took = kronos_backtest.remote(cases, SIZES.get(model, model), paths, only_run=only_run)
    out = os.path.join(HERE, model)
    os.makedirs(out, exist_ok=True)
    name = "preds%s.jsonl" % ("-" + only_run.replace(":", "") if only_run else "")
    with open(os.path.join(out, name), "w") as fh:
        fh.write(preds)
    print("%s: %d cases in %.0f s -> %s" % (model, preds.count("\n"), took, os.path.join(out, name)))


@app.local_entrypoint()
def p2(cell: str = "", probe: int = 0, paths: int = 20):
    """P2 (EXPERIMENTS.md, 2026-11-16): one grid cell on Kronos-mini -> research/kronos/p2/<cell>.jsonl.
    cell is "topp<0.9|1.0>_ctx<240|480>", e.g. topp0.9_ctx240 (EXP-20's own setting, as a baseline inside the
    grid). Cases come from tools/p2kronos.py cases (Upstox data, the clean post-release window), not EXP-20's
    Yahoo snapshot."""
    top_p, ctx = 0.9, 240
    for part in cell.split("_"):
        if part.startswith("topp"):
            top_p = float(part[4:])
        elif part.startswith("ctx"):
            ctx = int(part[3:])
    cases = open(os.path.join(HERE, "..", "..", "data", "p2kronos", "cases.jsonl")).read()
    preds, took = kronos_p2.remote(cases, SIZES["mini"], paths, top_p, ctx, probe=probe)
    out = os.path.join(HERE, "p2")
    os.makedirs(out, exist_ok=True)
    name = "%s.jsonl" % (cell or "topp%s_ctx%d" % (top_p, ctx))
    with open(os.path.join(out, name), "w") as fh:
        fh.write(preds)
    print("%s: %d cases in %.0f s -> %s" % (cell, preds.count("\n"), took, os.path.join(out, name)))


@app.function(image=cpu_image, secrets=[github], timeout=10 * 60)
def selftest():
    """Clone with the deploy key, read Yahoo bars, dry-run a push (nothing is written)."""
    repo = _checkout()
    r = _sh("python3 -c \"import sys; sys.path[:0]=['tools']; import live as L; b, t = L.yahoo_bars('RELIANCE'); "
            "print(len(b), 'bars, last', b[-1]['t'], 'data time', t)\"", cwd=repo, check=False)
    p = _sh("git push --dry-run -q", cwd=repo, check=False)
    return {"yahoo": (r.stdout or r.stderr).strip()[-300:], "push_dry_run_ok": p.returncode == 0}


@app.local_entrypoint()
def check():
    print(selftest.remote())
