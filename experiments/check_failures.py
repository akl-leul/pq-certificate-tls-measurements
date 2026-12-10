#!/usr/bin/env python3
"""Report failure counts of the raw result files so that a faulty run is noticed early."""
import sys, os, pandas as pd
raw = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "raw")
suffix = sys.argv[1] if len(sys.argv) > 1 else "_v2"
for e in ("E2", "E3", "E4", "E5", "E6"):
    p = os.path.join(raw, f"{e}{suffix}.csv")
    if not os.path.exists(p): continue
    d = pd.read_csv(p)
    if len(d) == 0: continue
    g = d.groupby("label").ok.agg(["count", "sum"]); dead = list(g[g["sum"] == 0].index)
    print(f"{e}: rows {len(d)}, failed {int((d.ok == 0).sum())}, labels with no success: {dead}")
