#!/bin/bash
# Build all certificate chains used in the study.
# Real chains: ECDSA P-256, RSA-2048, ML-DSA-44/65/87 (and SLH-DSA, generated for size accounting only).
# Padded chains: ECDSA P-256 chains padded with a non critical extension to a target DER size.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
W=/opt/p2/work/certs
mkdir -p "$W"
G="$HERE/gen_chain.sh"

while read -r n a; do
  bash "$G" "$n" "$a" "$W" > /dev/null
done <<'EOF'
ecdsa256 EC-P256
rsa2048 RSA-2048
mldsa44 ML-DSA-44
mldsa65 ML-DSA-65
mldsa87 ML-DSA-87
slhdsa128s SLH-DSA-SHA2-128s
slhdsa128f SLH-DSA-SHA2-128f
slhdsa192f SLH-DSA-SHA2-192f
slhdsa256f SLH-DSA-SHA2-256f
EOF

getv() { grep "^$2=" "$W/$1/sizes.txt" | cut -d= -f2; }

# padded twins of the real chains: same leaf and intermediate DER sizes, ECDSA signatures
for s in mldsa44 mldsa65 mldsa87 slhdsa128s slhdsa128f; do
  bash "$G" "pad_$s" EC-P256 "$W" "$(getv $s leaf_der)" "$(getv $s ica_der)" > /dev/null
done

# size sweep: total chain (leaf + intermediate) from 2 KiB to 48 KiB, split evenly
for kb in 2 4 6 8 10 12 14 16 18 20 24 28 32 40 48; do
  half=$(( kb*1024/2 ))
  bash "$G" "sweep_${kb}k" EC-P256 "$W" "$half" "$half" > /dev/null
done

# summary table
{
  echo "name,alg,leaf_der,ica_der,leaf_plus_ica_der,root_der,leaf_pubkey_bytes"
  for d in "$W"/*/; do
    n=$(basename "$d")
    echo "$n,$(grep -o 'alg=[^ ]*' "$d/sizes.txt" | cut -d= -f2),$(getv $n leaf_der),$(getv $n ica_der),$(getv $n leaf_plus_ica_der),$(getv $n root_der),$(getv $n leaf_pubkey_bytes)"
  done
} > "$HERE/../data/cert_sizes.csv"
for d in "$W"/*/; do n=$(basename "$d"); printf "%s verify: " "$n"; cat "$d/verify.txt" | tr '\n' ' '; echo; done > "$HERE/../data/cert_verify_log.txt"
cat "$HERE/../data/cert_sizes.csv"
