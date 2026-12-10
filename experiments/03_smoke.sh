#!/bin/bash
# Smoke test on loopback: one server per scheme, one client run, to verify handshakes work and bytes are sane.
set -uo pipefail
W=/opt/p2/work; B=$W/bin; C=$W/certs; OUT=$W/smoke.csv; rm -f $OUT
pkill tlsserve 2>/dev/null; sleep 0.3
port=24000; specs=()
for s in ecdsa256 rsa2048 mldsa44 mldsa65 mldsa87; do
  $B/tlsserve $port $C/$s/chain.pem $C/$s/leaf.key 1024 2 &
  specs+=("$s,$port,$C/$s/root.pem,1,X25519"); port=$((port+1))
done
sleep 0.5
$B/tlsbench 127.0.0.1 5 $OUT 1 "${specs[@]}"
pkill tlsserve
echo "label,ok,n,median_hs_ms,median_ttfb_ms,rx_bytes,tx_bytes,median_cpu_ms"
python3 - "$OUT" <<'EOF'
import sys,csv,statistics as st,collections
d=collections.defaultdict(list)
for r in csv.reader(open(sys.argv[1])):
    d[r[1]].append(r)
for k,v in d.items():
    ok=[x for x in v if x[2]=='1']
    print(k,len(ok),len(v),st.median(float(x[4]) for x in ok) if ok else None,st.median(float(x[5]) for x in ok) if ok else None, ok[0][8] if ok else None, ok[0][9] if ok else None, st.median(float(x[7]) for x in ok) if ok else None)
EOF
