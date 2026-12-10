#!/bin/bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
B=/opt/p2/work/bin; mkdir -p $B
for p in tlsserve tlsbench; do
  gcc -O2 -Wall -I/opt/ossl/include "$HERE/$p.c" -o $B/$p -L/opt/ossl/lib -lssl -lcrypto -Wl,-rpath,/opt/ossl/lib
done
ls -la $B
