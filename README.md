# Post-quantum certificate chains in TLS 1.3

Code and data for the study "Where the Extra Round Trip Appears: Measuring Post-Quantum Certificate Chains in TLS 1.3 Handshakes over Delayed and Lossy Paths" by Leul A. Kassahun.

The study measures TLS 1.3 handshakes with real ML-DSA certificate chains (OpenSSL 3.5.10) between two Linux network namespaces, with delay, loss and rate set by `tc netem`.

## Main results

With an initial congestion window of 10 segments:

* ML-DSA-44 adds about 2 ms to the time to first byte compared with ECDSA P-256.
* ML-DSA-65 and ML-DSA-87 add one full round trip (82 ms and 85 ms at 80 ms round trip time).
* Omitting the intermediate certificate removes this penalty. Certificate compression (RFC 8879) does not.
* A padded ECDSA chain with the same certificate sizes as ML-DSA-65 misses a whole round trip, because it does not account for the larger handshake signature.

## Layout

| Path | Contents |
|---|---|
| `experiments/` | certificate generation, TLS server and client (C), experiment runner, analysis |
| `data/raw/` | one CSV row per connection, job logs, environment description |
| `data/tables/` | summary tables produced by the analysis |
| `figures/` | figures produced by the analysis |

## Which raw files are used

| Experiment | Question | File analysed |
|---|---|---|
| E0 | processing cost and bytes, no added delay | `E0.csv` |
| E1 | real chains over delay and loss, with and without the intermediate | `E1.csv` |
| E2 | chain size sweep, padded chains against real ones | `E2_v2.csv` |
| E3 | initial congestion window | `E3_v2.csv` |
| E4 | certificate compression | `E4_v3.csv` |
| E5 | hybrid key exchange | `E5_v2.csv` |
| E6 | how the server writes its handshake flight | `E6_v2.csv` |

The other CSV files are superseded runs, kept for transparency. **Do not use them.** In the first run of E2 to E6, server processes left over from earlier jobs kept ports bound with old certificates. In the first two runs of E4, the server never compressed its certificate.

## Reproducing the analysis

This needs only Python 3 and recreates the tables and figures from the raw data:

```bash
pip install -r requirements.txt
python3 experiments/analyze.py
```

## Repeating the measurements

Requirements:

* Linux with network namespaces and `tc netem` (tested on Ubuntu 24.04 under WSL2, kernel 6.6), run as root
* `gcc`, `iproute2`, `ethtool`, and the `brotli` and `zstd` command line tools
* OpenSSL 3.5.10 built from source with zlib, brotli and zstd enabled, installed in `/opt/ossl`

Build OpenSSL from the unpacked release source:

```bash
./Configure --prefix=/opt/ossl --libdir=lib zlib enable-brotli enable-zstd
make -j"$(nproc)"
make install_sw
mkdir -p /opt/ossl/ssl && cp apps/openssl.cnf /opt/ossl/ssl/
```

Then, from the root of this repository:

```bash
bash experiments/01_make_certs.sh        # create all certificate chains in /opt/p2/work/certs
bash experiments/02_build.sh             # compile the server and client
bash experiments/03_smoke.sh             # check that every scheme completes a handshake
bash experiments/compress_offline.sh     # compressibility of the chains
python3 experiments/run_experiments.py run --workers 6 --out-suffix _new
```

The suffix writes your results to new files such as `data/raw/E1_new.csv` and leaves the published data untouched. An interrupted run resumes where it stopped. To analyse your own run, change the file suffixes in the `load` function of `experiments/analyze.py`. Note that `01_make_certs.sh` and `compress_offline.sh` overwrite their own small output files in `data/`.

Timings depend on the machine. The step positions depend on the number of bytes in the handshake and on the initial congestion window.

## Limitations

All measurements ran on one laptop over an emulated network with independent random loss, one TLS implementation and one TCP congestion control (CUBIC). QUIC was not measured.

## License

MIT, see [LICENSE](LICENSE).
