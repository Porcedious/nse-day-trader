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
import sys
import time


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
    ap.add_argument("--seed", type=int, default=20)
    ap.add_argument("--probe", type=int, default=0)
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
    torch.set_num_threads(max(1, torch.get_num_threads()))
    tok = KronosTokenizer.from_pretrained(a.tokenizer)
    mdl = Kronos.from_pretrained(a.model)
    pred = KronosPredictor(mdl, tok, device="cpu", max_context=a.max_context)

    with open(a.cases, encoding="utf-8") as fh:
        cases = [json.loads(line) for line in fh if line.strip()]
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
                out.write(json.dumps({"id": c["id"], "ends": ends}) + "\n")
            out.flush()
            took = time.time() - t0
            print("batch %d/%d %s %s: %d cases, %.0fs so far, about %.0f min for all %d batches" % (
                i, len(keys), key[0], key[1], len(group), took, took / i * len(batches) / 60, len(batches)),
                flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
