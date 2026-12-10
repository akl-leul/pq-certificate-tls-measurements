#!/usr/bin/env python3
"""Pilot: a handful of rounds on a few profiles to check that the network emulation behaves as configured.
Prints a summary and writes nothing to the results files."""
import sys, os, statistics as st, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_experiments as R

E = R.experiments()
R.setup_pair(1)
for exp, prof in (("E1", dict(rtt=80, loss=0, cwnd=10)), ("E6", dict(rtt=80, loss=0, cwnd=10))):
    job = dict(exp=exp, profile=prof, chunk=0, rounds=8)
    rows, dt = R.run_job(1, job, E[exp])
    d = collections.defaultdict(list)
    for r in rows:
        f = r.split(",")
        if f[8] == "1": d[f[7]].append((float(f[9]), float(f[10]), float(f[11]), float(f[13]), int(f[14]), int(f[15])))
    print(f"profile {prof}, {len(rows)} connections in {dt:.0f}s")
    for k in sorted(d):
        v = d[k]
        print(f"  {k:16s} n={len(v)} tcp={st.median(x[0] for x in v):7.1f} hs={st.median(x[1] for x in v):7.1f} ttfb={st.median(x[2] for x in v):7.1f} cpu={st.median(x[3] for x in v):5.2f} rx={v[0][4]} tx={v[0][5]}")
