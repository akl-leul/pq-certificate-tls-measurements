#!/usr/bin/env python3
"""Verify that certificate compression really takes place: handshake bytes must differ between comp0 and comp1."""
import sys, os, statistics as st, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_experiments as R
R.sh("pkill tlsserve", check=False)
R.setup_pair(1)
rows, dt = R.run_job(1, dict(exp="E4", profile=dict(rtt=80, loss=0, cwnd=10), chunk=0, rounds=3), R.experiments()["E4"])
d = collections.defaultdict(list)
for r in rows:
    f = r.split(",")
    if f[8] == "1": d[f[7]].append((float(f[11]), int(f[14])))
for k in sorted(d):
    print(f"{k:18s} n={len(d[k])} ttfb={st.median(x[0] for x in d[k]):6.1f} bytes_read={d[k][0][1]}")
