#!/bin/bash
# Probe the OpenSSL build for the features the experiments need.
export LD_LIBRARY_PATH=/opt/ossl/lib
O=/opt/ossl/bin/openssl
echo "== version"; $O version
echo "== signature algorithms"; $O list -signature-algorithms | grep -iE "ml-dsa|slh-dsa" | head -20
echo "== s_server options (quic, comp, HTTP)"; $O s_server -help 2>&1 | grep -iE "quic|comp|-HTTP|-www"
echo "== s_client options (quic, comp)"; $O s_client -help 2>&1 | grep -iE "quic|comp"
echo "== tls signature algorithms"; $O list -tls-signature-algorithms 2>&1 | head -40
echo "== kem algorithms"; $O list -kem-algorithms 2>&1 | head -10
echo "== tls groups"; $O list -tls1_3 2>&1 | head -2
