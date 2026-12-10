#!/bin/bash
HERE="$(cd "$(dirname "$0")" && pwd)"; W=/opt/p2/work
gcc -O2 -I/opt/ossl/include "$HERE/compcheck.c" -o $W/bin/compcheck -L/opt/ossl/lib -lssl -lcrypto -Wl,-rpath,/opt/ossl/lib || exit 1
for s in ecdsa256 rsa2048 mldsa44 mldsa65 mldsa87; do
  echo "== $s"; $W/bin/compcheck $W/certs/$s/chain.pem $W/certs/$s/leaf.key
done
