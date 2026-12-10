#!/usr/bin/env python3
"""Quick view of loss events in E1: share of connections delayed by more than 100 ms over the condition median."""
import os, pandas as pd, numpy as np
d = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "raw", "E1.csv"))
d["excess"] = d.ttfb_ms - d.groupby(["label", "rtt_ms", "loss_pct"]).ttfb_ms.transform("median")
x = d[d.loss_pct > 0]
t = x.groupby(["label", "loss_pct"]).excess.agg(over100=lambda v: (v > 100).mean() * 100, over900=lambda v: (v > 900).mean() * 100, n="size")
print(t.round(1).to_string())
print(x.groupby("label").excess.agg(over100=lambda v: (v > 100).mean() * 100, over900=lambda v: (v > 900).mean() * 100, n="size").round(2).to_string())
print("rx bytes", d.groupby("label").hs_rx_bytes.median().to_dict())
