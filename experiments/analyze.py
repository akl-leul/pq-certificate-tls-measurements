#!/usr/bin/env python3
"""Analysis of the raw measurements. Reads data/raw/E*.csv, writes tables to data/tables and figures to figures.
Statistics: medians with 95 percent bootstrap confidence intervals (5000 resamples), Mann Whitney U tests
for pairwise comparisons. Rows with ok == 0 (failed or timed out connections) are counted and excluded from timing."""
import os, sys, json, math, itertools
import numpy as np, pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
RAW = os.path.join(ROOT, "data", "raw"); TAB = os.path.join(ROOT, "data", "tables"); FIG = os.path.join(ROOT, "figures")
os.makedirs(TAB, exist_ok=True); os.makedirs(FIG, exist_ok=True)
rng = np.random.default_rng(20261209)

def load(name):
    # E2 to E6 were measured again (suffix _v2) after a fault in the first run, in which servers left over from earlier
    # jobs kept ports bound with stale certificates. The first run files are kept but are not analysed.
    # E4 was measured a third time (suffix _v3) because the server in the first two runs never compressed.
    suffix = {"E2": "_v2", "E3": "_v2", "E4": "_v3", "E5": "_v2", "E6": "_v2"}.get(name, "")
    p = os.path.join(RAW, f"{name}{suffix}.csv")
    if not os.path.exists(p): return None
    d = pd.read_csv(p)
    return d if len(d) else None

def boot_ci(x, f=np.median, n=5000):
    x = np.asarray(x, float)
    if len(x) < 3: return (np.nan, np.nan)
    idx = rng.integers(0, len(x), size=(n, len(x)))
    v = f(x[idx], axis=1)
    return (np.percentile(v, 2.5), np.percentile(v, 97.5))

def summarize(d, keys, col="ttfb_ms"):
    rows = []
    for k, g in d.groupby(keys):
        ok = g[g.ok == 1]
        v = ok[col].values
        lo, hi = boot_ci(v)
        rows.append(dict(zip(keys, k if isinstance(k, tuple) else (k,)),
                         n=len(g), failed=int((g.ok == 0).sum()), median=np.median(v) if len(v) else np.nan,
                         ci_lo=lo, ci_hi=hi, p95=np.percentile(v, 95) if len(v) else np.nan,
                         p99=np.percentile(v, 99) if len(v) else np.nan, mean=v.mean() if len(v) else np.nan,
                         hs_rx=int(ok.hs_rx_bytes.median()) if len(ok) else np.nan))
    return pd.DataFrame(rows)

def save(df, name):
    df.to_csv(os.path.join(TAB, name + ".csv"), index=False)
    return df

out = {}
sizes = pd.read_csv(os.path.join(ROOT, "data", "cert_sizes.csv"))

# ---------- E0 : bytes and CPU on a path without delay ----------
d = load("E0")
if d is not None:
    s = summarize(d, ["label"], "ttfb_ms")
    c = summarize(d, ["label"], "cpu_hs_ms").rename(columns={"median": "cpu_median_ms", "ci_lo": "cpu_lo", "ci_hi": "cpu_hi"})[["label", "cpu_median_ms", "cpu_lo", "cpu_hi"]]
    h = summarize(d, ["label"], "hs_ms").rename(columns={"median": "hs_median_ms"})[["label", "hs_median_ms"]]
    t = s.merge(c, on="label").merge(h, on="label")
    t["hs_tx"] = [int(d[(d.label == l) & (d.ok == 1)].hs_tx_bytes.median()) for l in t.label]
    save(t, "E0_summary"); out["E0"] = t.to_dict("records")

# ---------- E1 : main matrix ----------
d = load("E1")
if d is not None:
    d["scheme"] = d.label.str.split("_").str[0]; d["mode"] = d.label.str.split("_").str[1]
    t = summarize(d, ["scheme", "mode", "rtt_ms", "loss_pct"])
    base = t[(t.scheme == "ecdsa256") & (t["mode"] == "full")][["rtt_ms", "loss_pct", "median"]].rename(columns={"median": "base"})
    t = t.merge(base, on=["rtt_ms", "loss_pct"]); t["delta_ms"] = t["median"] - t["base"]; t["extra_rtt"] = t.delta_ms / t.rtt_ms
    save(t, "E1_summary")
    # pairwise tests against the ECDSA full chain baseline with Holm correction per profile
    rows = []
    for (r, l), g in d.groupby(["rtt_ms", "loss_pct"]):
        b = g[(g.label == "ecdsa256_full") & (g.ok == 1)].ttfb_ms.values
        ps = []; labs = []
        for lab, gg in g.groupby("label"):
            if lab == "ecdsa256_full": continue
            v = gg[gg.ok == 1].ttfb_ms.values
            u = stats.mannwhitneyu(v, b, alternative="two-sided"); ps.append(u.pvalue); labs.append(lab)
        order = np.argsort(ps); m = len(ps); adj = np.empty(m); run = 0
        for rank, i in enumerate(order):
            run = max(run, min(1.0, (m - rank) * ps[i])); adj[i] = run
        rows += [dict(rtt_ms=r, loss_pct=l, label=lab, p_raw=ps[i], p_holm=adj[i]) for i, lab in enumerate(labs)]
    save(pd.DataFrame(rows), "E1_tests")
    # figure: median TTFB overhead by scheme for loss 0, one panel per RTT
    fig, ax = plt.subplots(1, 3, figsize=(11, 3.4), sharey=False)
    for a, r in zip(ax, (20, 80, 200)):
        for mode, hatch in (("full", None), ("supp", "//")):
            sub = t[(t.rtt_ms == r) & (t.loss_pct == 0) & (t["mode"] == mode)].set_index("scheme").reindex(["ecdsa256", "rsa2048", "mldsa44", "mldsa65", "mldsa87"])
            x = np.arange(5) + (0.2 if mode == "supp" else -0.2)
            a.bar(x, sub["median"], 0.38, label="full chain" if mode == "full" else "intermediate suppressed", hatch=hatch, edgecolor="black", linewidth=0.5,
                  color="#7a7a7a" if mode == "full" else "#c8c8c8")
        a.set_xticks(range(5)); a.set_xticklabels(["ECDSA", "RSA", "ML-DSA\n44", "ML-DSA\n65", "ML-DSA\n87"], fontsize=8)
        a.set_title(f"RTT {r} ms, no loss", fontsize=9); a.set_ylabel("median TTFB (ms)", fontsize=8)
    ax[0].legend(fontsize=7)
    plt.tight_layout(); plt.savefig(os.path.join(FIG, "fig_e1_ttfb.pdf")); plt.savefig(os.path.join(FIG, "fig_e1_ttfb.png"), dpi=200); plt.close()
    # figure: effect of loss at RTT 80
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.4))
    for a, stat, title in zip(ax, ("median", "p95"), ("median TTFB", "95th percentile TTFB")):
        for sch, col in (("ecdsa256", "#000000"), ("mldsa44", "#1f77b4"), ("mldsa65", "#d62728"), ("mldsa87", "#2ca02c")):
            sub = t[(t.rtt_ms == 80) & (t.scheme == sch) & (t["mode"] == "full")].sort_values("loss_pct")
            a.plot(sub.loss_pct, sub[stat], marker="o", color=col, label=sch.replace("ecdsa256", "ECDSA P-256").replace("mldsa", "ML-DSA-"))
        a.set_xlabel("loss per packet and direction (%)", fontsize=8); a.set_ylabel(title + " (ms)", fontsize=8); a.set_title(f"RTT 80 ms, full chain: {title}", fontsize=9)
    ax[0].legend(fontsize=7)
    plt.tight_layout(); plt.savefig(os.path.join(FIG, "fig_e1_loss.pdf")); plt.savefig(os.path.join(FIG, "fig_e1_loss.png"), dpi=200); plt.close()

    # loss events: share of connections whose TTFB exceeds the median of the same condition and profile by a margin
    # (the median is taken as the loss free reference because most connections are not hit at these loss rates)
    rows = []
    for (sch, mode, r, l), g in d.groupby(["scheme", "mode", "rtt_ms", "loss_pct"]):
        v = g[g.ok == 1].ttfb_ms.values; ref = np.median(v)
        for name, thr in (("delay_over_100ms", 100), ("delay_over_900ms", 900)):
            k = int((v - ref > thr).sum()); n = len(v)
            lo, hi = stats.beta.ppf(0.025, k, n - k + 1) if k else 0.0, stats.beta.ppf(0.975, k + 1, n - k) if k < n else 1.0
            rows.append(dict(scheme=sch, mode=mode, rtt_ms=r, loss_pct=l, event=name, k=k, n=n, share=k / n, lo=lo, hi=hi))
    ev = save(pd.DataFrame(rows), "E1_loss_events")
    # pooled over RTT and by chain: do larger handshakes see more loss events? (events per connection, loss 1 to 5 percent)
    pooled = ev[ev.loss_pct > 0].groupby(["scheme", "mode", "event"])[["k", "n"]].sum().reset_index(); pooled["share"] = pooled.k / pooled.n
    save(pooled, "E1_loss_events_pooled")

# ---------- E2 : size sweep and padded twins ----------
d = load("E2")
if d is not None:
    t = summarize(d, ["label", "rtt_ms", "loss_pct"])
    sz = sizes.set_index("name").leaf_plus_ica_der
    t["chain_bytes"] = t.label.map(sz)
    save(t, "E2_summary")
    # RQ1: padded twin versus real certificate of identical size
    rows = []
    for twin, real in (("pad_mldsa44", "mldsa44"), ("pad_mldsa65", "mldsa65"), ("pad_mldsa87", "mldsa87")):
        for (r, l), g in d.groupby(["rtt_ms", "loss_pct"]):
            a = g[(g.label == twin) & (g.ok == 1)].ttfb_ms.values; b = g[(g.label == real) & (g.ok == 1)].ttfb_ms.values
            if len(a) < 5 or len(b) < 5: continue
            diff = np.median(b) - np.median(a)
            idx_a = rng.integers(0, len(a), (5000, len(a))); idx_b = rng.integers(0, len(b), (5000, len(b)))
            dd = np.median(b[idx_b], axis=1) - np.median(a[idx_a], axis=1)
            u = stats.mannwhitneyu(b, a, alternative="two-sided")
            rows.append(dict(real=real, rtt_ms=r, loss_pct=l, median_real=np.median(b), median_padded=np.median(a), diff_ms=diff,
                             ci_lo=np.percentile(dd, 2.5), ci_hi=np.percentile(dd, 97.5), p=u.pvalue, n_real=len(b), n_pad=len(a)))
    save(pd.DataFrame(rows), "E2_padded_vs_real")
    # sweep figure: TTFB versus chain size for each profile
    fig, ax = plt.subplots(2, 3, figsize=(11, 6), sharex=True)
    reals = (("mldsa44", "#1f77b4", "ML-DSA-44"), ("mldsa65", "#d62728", "ML-DSA-65"), ("mldsa87", "#2ca02c", "ML-DSA-87"))
    def draw(a, g, col_x, mark_window):
        sw = g[g.label.str.startswith("sweep_")].sort_values(col_x)
        a.plot(sw[col_x] / 1000, sw["median"], "-o", color="black", ms=3, label="padded ECDSA, size sweep")
        a.fill_between(sw[col_x] / 1000, sw.ci_lo, sw.ci_hi, color="gray", alpha=0.3)
        for lab, col, name in reals:
            row = g[g.label == lab]
            if len(row): a.plot(row[col_x] / 1000, row["median"], "s", color=col, ms=6, label=f"real {name}")
        if mark_window:
            a.axvline(14.48, color="red", ls=":", lw=0.9); a.axvline(43.44, color="red", ls=":", lw=0.9)
    for a, ((r, l), g) in zip(ax.ravel(), t.groupby(["rtt_ms", "loss_pct"])):
        draw(a, g, "hs_rx", True)
        a.set_title(f"RTT {r} ms, loss {l}%", fontsize=9); a.set_xlabel("bytes read in handshake (kB)", fontsize=8); a.set_ylabel("median TTFB (ms)", fontsize=8)
    ax[0, 0].legend(fontsize=6)
    plt.tight_layout(); plt.savefig(os.path.join(FIG, "fig_e2_sweep.pdf")); plt.savefig(os.path.join(FIG, "fig_e2_sweep.png"), dpi=200); plt.close()
    # RQ4 figure: the same data against certificate chain size and against handshake bytes
    g = t[(t.rtt_ms == 80) & (t.loss_pct == 0)]
    g = g[g.hs_rx < 30000]
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.9), sharey=True)
    draw(ax[0], g, "chain_bytes", False); ax[0].set_xlabel("certificate chain size (kB)", fontsize=8); ax[0].set_title("(a) by certificate size", fontsize=9)
    draw(ax[1], g, "hs_rx", False); ax[1].axvline(14.48, color="red", ls=":", lw=0.9); ax[1].set_xlabel("bytes read in handshake (kB)", fontsize=8); ax[1].set_title("(b) by handshake bytes", fontsize=9)
    ax[0].set_ylabel("median TTFB (ms)", fontsize=8); ax[0].legend(fontsize=6, loc="lower right")
    plt.tight_layout(); plt.savefig(os.path.join(FIG, "fig_rq4.pdf")); plt.savefig(os.path.join(FIG, "fig_rq4.png"), dpi=220); plt.close()

# ---------- E3 : initial congestion window ----------
d = load("E3")
if d is not None:
    t = summarize(d, ["label", "rtt_ms", "loss_pct", "initcwnd"]); t["chain_bytes"] = t.label.map(sizes.set_index("name").leaf_plus_ica_der)
    save(t, "E3_summary")

# ---------- E4 : certificate compression ----------
d = load("E4")
if d is not None:
    d["scheme"] = d.label.str.split("_").str[0]; d["comp"] = d.label.str.extract(r"comp(\d)")[0].astype(int)
    t = summarize(d, ["scheme", "comp", "rtt_ms", "loss_pct"]); save(t, "E4_summary")

# ---------- E5 : key exchange ----------
d = load("E5")
if d is not None:
    d["scheme"] = d.label.str.split("_").str[0]; d["group"] = d.label.str.split("_").str[1]
    t = summarize(d, ["scheme", "group", "rtt_ms", "loss_pct"]); save(t, "E5_summary")

# ---------- E6 : server write coalescing ----------
d = load("E6")
if d is not None:
    d["scheme"] = d.label.str.split("_").str[0]; d["mode"] = d.label.str.split("_").str[1]; d["coalesce"] = d.label.str[-1].astype(int)
    t = summarize(d, ["scheme", "mode", "coalesce", "rtt_ms", "loss_pct"]); save(t, "E6_summary")

json.dump(out, open(os.path.join(TAB, "key_numbers.json"), "w"), indent=1, default=float)
print("analysis written to", TAB, "and", FIG)
