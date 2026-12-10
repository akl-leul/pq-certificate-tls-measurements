#!/bin/bash
# Offline compressibility of the DER certificate chains (leaf + intermediate) with the three algorithms of RFC 8879.
# Chain bytes are the concatenated DER certificates, which is close to the body of the TLS Certificate message.
# Levels: zlib 6 (gzip), brotli 5 and 11, zstd 3 and 19.
export LD_LIBRARY_PATH=/opt/ossl/lib
O=/opt/ossl/bin/openssl
W=/opt/p2/work/certs
OUT="$(cd "$(dirname "$0")" && pwd)/../data/tables/compress_offline.csv"
mkdir -p "$(dirname "$OUT")"
echo "name,raw,zlib6,brotli5,brotli11,zstd3,zstd19" > "$OUT"
for n in ecdsa256 rsa2048 mldsa44 mldsa65 mldsa87 slhdsa128s slhdsa128f; do
  cat <($O x509 -in $W/$n/leaf.pem -outform DER) <($O x509 -in $W/$n/ica.pem -outform DER) > /tmp/chain_$n.der
  raw=$(wc -c < /tmp/chain_$n.der)
  z=$(gzip -6 -c /tmp/chain_$n.der | wc -c)
  b5=$(brotli -q 5 -c /tmp/chain_$n.der | wc -c)
  b11=$(brotli -q 11 -c /tmp/chain_$n.der | wc -c)
  s3=$(zstd -3 -c /tmp/chain_$n.der 2>/dev/null | wc -c)
  s19=$(zstd -19 -c /tmp/chain_$n.der 2>/dev/null | wc -c)
  echo "$n,$raw,$z,$b5,$b11,$s3,$s19" >> "$OUT"
done
cat "$OUT"
