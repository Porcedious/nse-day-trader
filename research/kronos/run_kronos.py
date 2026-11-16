#!/usr/bin/env python3
"""EXP-20 runner: Kronos sample paths for the cases written by tools/kronostest.py cases.

Needs PyTorch and the Kronos code (github.com/shiyu-coder/Kronos at the commit pinned in tools/kronostest.py), so
it runs on GitHub's servers (.github/workflows/kronos.yml), not on the Mac. It sees only each case's context bars
(no answers) and writes one JSON line per case: {"id": ..., "ends": [the 15:15 close of each sample path]}.

    python run_kronos.py --kronos ./Kronos --cases cases.jsonl --out preds.jsonl [--probe 2]

--probe N runs only the first N batches and prints the time, so the full run can be sized before any result is seen.
"""

import argparse
import json
import os
import sys
import time

# Code review finding F2 (2026-11-16): from_pretrained() downloaded whatever Hugging Face was serving at image-
# build time, with no revision pinned, so EXP-20's "Kronos cannot have seen these days" and the freeze rule both
# rested on Hugging Face never changing the files. Pinned here to each repo's commit as read on 2026-11-16 (the
# same commit the already-built Modal image already has cached, so no run's result changes); a size/tokenizer
# not listed here, or --revision passed explicitly, falls back to the latest, exactly as before this fix.
REVISIONS = {
    "NeoQuasar/Kronos-mini": "f4e68697d9d5aed55cef5c96aabc3376bcad9f81",
    "NeoQuasar/Kronos-small": "901c26c1332695a2a8f243eb2f37243a37bea320",
    "NeoQuasar/Kronos-base": "2b554741eca47781b64468546e77fef3e85130e6",
    "NeoQuasar/Kronos-Tokenizer-2k": "26966d0035065a0cae0ebad7af8ece35bc1fb51c",
    "NeoQuasar/Kronos-Tokenizer-base": "0e0117387f39004a9016484a186a908917e22426",
}


def torch_threads():
    import torch
    return torch.get_num_threads()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kronos", required=True, help="path to the Kronos checkout")
    ap.add_argument("--cases", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="NeoQuasar/Kronos-mini")
    ap.add_argument("--tokenizer", default=None, help="default: the tokenizer published with --model")
    ap.add_argument("--max-context", type=int, default=None, help="default: 2048 for mini, 512 for small/base")
    ap.add_argument("--paths", type=int, default=20)
    ap.add_argument("--top-p", type=float, default=0.9, help="P2 grid only; EXP-20/EXP-20b never pass this, so "
                    "their own runs are unchanged")
    ap.add_argument("--seed", type=int, default=20)
    ap.add_argument("--probe", type=int, default=0)
    ap.add_argument("--only-run", default=None, help="keep only cases of this run time (e.g. 09:20)")
    ap.add_argument("--full", action="store_true", help="also write every path's close at every step (live fan chart)")
    ap.add_argument("--device", default="cpu", help="cpu or cuda")
    ap.add_argument("--threads", type=int, default=0, help="torch threads (0 = all cores)")
    ap.add_argument("--revision", default=None, help="override REVISIONS' pin for --model (rare: a deliberate "
                    "version bump, registered first)")
    ap.add_argument("--tokenizer-revision", default=None, help="override REVISIONS' pin for --tokenizer")
    a = ap.parse_args()
    mini = a.model.endswith("Kronos-mini")
    a.tokenizer = a.tokenizer or ("NeoQuasar/Kronos-Tokenizer-2k" if mini else "NeoQuasar/Kronos-Tokenizer-base")
    a.max_context = a.max_context or (2048 if mini else 512)
    print("model %s, tokenizer %s, max context %d, %d paths, %d threads" % (
        a.model, a.tokenizer, a.max_context, a.paths, torch_threads()), flush=True)

    sys.path.insert(0, a.kronos)
    import pandas as pd
    import torch
    from model import Kronos, KronosPredictor, KronosTokenizer

    torch.manual_seed(a.seed)
    if a.device.startswith("cuda"):
        torch.cuda.manual_seed_all(a.seed)
    torch.set_num_threads(a.threads or max(1, os.cpu_count() or 1))
    tok_rev = a.tokenizer_revision or REVISIONS.get(a.tokenizer)
    mdl_rev = a.revision or REVISIONS.get(a.model)
    print("pinned revisions: tokenizer %s@%s, model %s@%s" % (a.tokenizer, tok_rev, a.model, mdl_rev), flush=True)
    tok = KronosTokenizer.from_pretrained(a.tokenizer, revision=tok_rev)
    mdl = Kronos.from_pretrained(a.model, revision=mdl_rev)
    pred = KronosPredictor(mdl, tok, device=a.device, max_context=a.max_context)

    with open(a.cases, encoding="utf-8") as fh:
        cases = [json.loads(line) for line in fh if line.strip()]
    if a.only_run:
        cases = [c for c in cases if c["run"] == a.only_run]
    # one batch per (day, run): every case in it has the same context length and the same number of steps
    batches = {}
    for c in cases:
        batches.setdefault((c["day"], c["run"]), []).append(c)
    keys = sorted(batches)
    if a.probe:
        keys = keys[:a.probe]
    t0 = time.time()
    with open(a.out, "w", encoding="utf-8") as out:
        for i, key in enumerate(keys, 1):
            group = batches[key]
            dfs, xts, yts = [], [], []
            for c in group:
                df = pd.DataFrame([r[1:] for r in c["x"]], columns=["open", "high", "low", "close", "volume"])
                xt = pd.Series(pd.to_datetime([r[0] for r in c["x"]]))
                yt = pd.Series(pd.to_datetime(c["y_times"]))
                for _ in range(a.paths):          # sample_count would AVERAGE the paths; separate rows keep each one
                    dfs.append(df)
                    xts.append(xt)
                    yts.append(yt)
            res = pred.predict_batch(dfs, xts, yts, pred_len=len(group[0]["y_times"]), T=1.0, top_p=0.9,
                                     sample_count=1, verbose=False)
            for j, c in enumerate(group):
                ends = [round(float(res[j * a.paths + p]["close"].iloc[-1]), 4) for p in range(a.paths)]
                row = {"id": c["id"], "ends": ends}
                if a.full:
                    row["paths"] = [[round(float(v), 4) for v in res[j * a.paths + p]["close"]]
                                    for p in range(a.paths)]
                    row["highs"] = [round(float(res[j * a.paths + p]["high"].max()), 4) for p in range(a.paths)]
                    row["lows"] = [round(float(res[j * a.paths + p]["low"].min()), 4) for p in range(a.paths)]
                out.write(json.dumps(row) + "\n")
            out.flush()
            took = time.time() - t0
            print("batch %d/%d %s %s: %d cases, %.0fs so far, about %.0f min for all %d batches" % (
                i, len(keys), key[0], key[1], len(group), took, took / i * len(batches) / 60, len(batches)),
                flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
