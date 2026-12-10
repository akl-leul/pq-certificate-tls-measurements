#!/bin/bash
# Generate a three level test PKI (root, intermediate, leaf) with one signature scheme.
# Usage: gen_chain.sh <name> <algorithm> <outdir> [leaf_pad_bytes] [ica_pad_bytes] [leaf_key_alg]
#   algorithm: EC-P256 | RSA-2048 | ML-DSA-44 | ML-DSA-65 | ML-DSA-87 | SLH-DSA-SHA2-128s | ...
#   pad bytes: size of a non critical private extension added to the leaf and to the intermediate
# Output: outdir/<name>/{root.pem,ica.pem,ica.key,leaf.pem,leaf.key,chain.pem,*.der sizes in sizes.txt}
set -euo pipefail
export LD_LIBRARY_PATH=/opt/ossl/lib
O=/opt/ossl/bin/openssl
NAME=$1; ALG=$2; OUT=$3; LPAD=${4:-0}; IPAD=${5:-0}
D="$OUT/$NAME"; mkdir -p "$D"; cd "$D"

genkey() { # $1 file
  case "$ALG" in
    EC-P256) $O genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$1" ;;
    RSA-2048) $O genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$1" ;;
    *) $O genpkey -algorithm "$ALG" -out "$1" ;;
  esac
}
DIGEST=""
case "$ALG" in EC-P256|RSA-2048) DIGEST="-sha256" ;; esac

padhex() { # $1 = number of bytes
  if [ "$1" -le 0 ]; then echo ""; return; fi
  head -c "$1" /dev/zero | od -An -v -tx1 | tr -d ' \n'
}

mkext() { # $1 type(root|ica|leaf) $2 padbytes $3 file
  local t=$1 p=$2 f=$3
  {
    echo "[ext]"
    echo "subjectKeyIdentifier=hash"
    if [ "$t" != "root" ]; then echo "authorityKeyIdentifier=keyid"; fi
    case "$t" in
      root) echo "basicConstraints=critical,CA:TRUE"; echo "keyUsage=critical,keyCertSign,cRLSign" ;;
      ica)  echo "basicConstraints=critical,CA:TRUE,pathlen:0"; echo "keyUsage=critical,keyCertSign,cRLSign"
            echo "authorityInfoAccess=caIssuers;URI:http://ca.example.test/root.crt"
            echo "crlDistributionPoints=URI:http://crl.example.test/root.crl"
            echo "certificatePolicies=2.5.29.32.0" ;;
      leaf) echo "basicConstraints=critical,CA:FALSE"; echo "keyUsage=critical,digitalSignature"
            echo "extendedKeyUsage=serverAuth"
            echo "subjectAltName=DNS:server.test"
            echo "authorityInfoAccess=OCSP;URI:http://ocsp.example.test,caIssuers;URI:http://ca.example.test/ica.crt"
            echo "crlDistributionPoints=URI:http://crl.example.test/ica.crl"
            echo "certificatePolicies=2.23.140.1.2.2" ;;
    esac
    if [ "$p" -gt 0 ]; then echo "1.3.6.1.4.1.99999.1=ASN1:FORMAT:HEX,OCTETSTRING:$(padhex "$p")"; fi
  } > "$f"
}

derlen() { $O x509 -in "$1" -outform DER | wc -c; }

# padding with convergence: sign again with a corrected pad until the DER size equals the target
# (target of 0 means no padding)
sign_leaf() { # $1 pad
  mkext leaf "$1" leaf.ext
  $O x509 -req -in leaf.csr -CA ica.pem -CAkey ica.key -CAcreateserial -out leaf.pem -days 90 -extfile leaf.ext -extensions ext $DIGEST 2>/dev/null
}
sign_ica() { # $1 pad
  mkext ica "$1" ica.ext
  $O x509 -req -in ica.csr -CA root.pem -CAkey root.key -CAcreateserial -out ica.pem -days 365 -extfile ica.ext -extensions ext $DIGEST 2>/dev/null
}

# root (never sent on the wire)
genkey root.key
mkext root 0 root.ext
$O req -new -key root.key -subj "/CN=Test Root CA/O=PQ Cert Study" -out root.csr $DIGEST
$O x509 -req -in root.csr -signkey root.key -out root.pem -days 3650 -extfile root.ext -extensions ext $DIGEST 2>/dev/null

# intermediate
genkey ica.key
$O req -new -key ica.key -subj "/CN=Test Intermediate CA/O=PQ Cert Study" -out ica.csr $DIGEST
if [ "$IPAD" -gt 0 ]; then
  # IPAD is the target DER size of the finished certificate; start from the unpadded size
  sign_ica 0; base=$(derlen ica.pem); pad=$((IPAD-base-20)); [ $pad -lt 1 ] && pad=1
  for i in 1 2 3 4 5 6 7 8; do
    sign_ica $pad; cur=$(derlen ica.pem); diff=$((IPAD-cur))
    [ ${diff#-} -le 2 ] && break; pad=$((pad+diff)); [ $pad -lt 1 ] && pad=1
  done
else sign_ica 0; fi

# leaf
genkey leaf.key
$O req -new -key leaf.key -subj "/CN=server.test" -out leaf.csr $DIGEST
if [ "$LPAD" -gt 0 ]; then
  sign_leaf 0; base=$(derlen leaf.pem); pad=$((LPAD-base-20)); [ $pad -lt 1 ] && pad=1
  for i in 1 2 3 4 5 6 7 8; do
    sign_leaf $pad; cur=$(derlen leaf.pem); diff=$((LPAD-cur))
    [ ${diff#-} -le 2 ] && break; pad=$((pad+diff)); [ $pad -lt 1 ] && pad=1
  done
else sign_leaf 0; fi

cat leaf.pem ica.pem > chain.pem
{
  echo "name=$NAME alg=$ALG"
  echo "root_der=$(derlen root.pem)"
  echo "ica_der=$(derlen ica.pem)"
  echo "leaf_der=$(derlen leaf.pem)"
  echo "leaf_plus_ica_der=$(( $(derlen ica.pem) + $(derlen leaf.pem) ))"
  echo "leaf_pubkey_bytes=$($O pkey -in leaf.key -pubout -outform DER | wc -c)"
} > sizes.txt
$O verify -CAfile root.pem -untrusted ica.pem leaf.pem > verify.txt 2>&1 || true
cat sizes.txt
