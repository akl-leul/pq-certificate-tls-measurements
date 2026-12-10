#!/usr/bin/env python3
"""Print the analysed tables in compact form."""
import os, pandas as pd
T = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "tables")
pd.set_option("display.width", 200)
def rd(n): return pd.read_csv(os.path.join(T, n + ".csv"))
t = rd("E2_summary")
print("== E2 median TTFB by chain bytes and profile")
t["p"] = t.rtt_ms.astype(str) + "/" + t.loss_pct.astype(str)
print(t.pivot_table(index=["chain_bytes", "label"], columns="p", values="median").round(1).to_string())
print("== E2 hs_rx"); print(t[t.p == "80/0"][["label", "chain_bytes", "hs_rx"]].sort_values("chain_bytes").to_string(index=False))
print("== E2 p95 80ms")
print(t[t.rtt_ms == 80].pivot_table(index=["chain_bytes", "label"], columns="loss_pct", values="p95").round(0).to_string())
print("== padded vs real"); print(rd("E2_padded_vs_real").round(3).to_string(index=False))
for n, idx, col in (("E3_summary", ["label"], ["loss_pct", "initcwnd"]), ("E4_summary", ["scheme", "comp"], ["loss_pct"]),
                    ("E5_summary", ["scheme", "group"], ["rtt_ms", "loss_pct"]), ("E6_summary", ["scheme", "mode", "coalesce"], ["loss_pct"])):
    t = rd(n)
    print("==", n, "median"); print(t.pivot_table(index=idx, columns=col, values="median").round(1).to_string())
    print("==", n, "p95"); print(t.pivot_table(index=idx, columns=col, values="p95").round(0).to_string())
    print("== hs_rx"); print(t.groupby(idx).hs_rx.median().to_string())
print("== compression offline"); print(rd("compress_offline").to_string(index=False))
t = rd("E1_tests"); print("== E1 tests: max Holm p for mldsa65/87 full, loss 0:", t[(t.loss_pct == 0) & t.label.isin(["mldsa65_full", "mldsa87_full"])].p_holm.max())
