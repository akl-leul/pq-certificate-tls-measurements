#!/usr/bin/env python3
"""Experiment orchestrator for the PQ certificate size study.

Every worker owns a pair of Linux network namespaces (client side, server side) joined by a veth pair.
`tc netem` adds one way delay, random loss and a rate limit on both ends, which makes the path symmetric:
  RTT = 2 x one way delay, loss probability is applied per packet and per direction.
Jobs are (experiment, network profile, chunk of rounds). Finished jobs are logged so a run can be resumed.
Nothing in the data directory is ever deleted by this script.

Usage:
  run_experiments.py list                       show jobs
  run_experiments.py run [--exp E1,E2] [--workers 6] [--rounds-scale 1.0] [--only-pilot]
"""
import argparse, json, os, subprocess, sys, threading, time, random, queue, shlex, platform

W = "/opt/p2/work"
BIN = f"{W}/bin"
CERTS = f"{W}/certs"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.abspath(os.path.join(HERE, "..", "data", "raw"))
os.makedirs(DATA, exist_ok=True)
DONE_LOG = os.path.join(DATA, "jobs_done.jsonl")
BODY = 1024
RATE_MBIT = 50
CHUNK = 25  # rounds per job

REAL = ["ecdsa256", "rsa2048", "mldsa44", "mldsa65", "mldsa87"]

def cond(label, certdir, mode="full", comp=0, groups="X25519", coalesce=1):
    return dict(label=label, certdir=certdir, mode=mode, comp=comp, groups=groups, coalesce=coalesce)

def experiments():
    E = {}
    # E0: loopback like path, no added delay: cost of verification and bytes on the wire
    c = [cond(f"{s}_{m}", s, m) for s in REAL for m in ("full", "supp")]
    E["E0"] = dict(conds=c, profiles=[dict(rtt=0, loss=0, cwnd=10)], rounds=500)
    # E1: main matrix, real chains, full versus suppressed intermediate
    c = [cond(f"{s}_{m}", s, m) for s in REAL for m in ("full", "supp")]
    E["E1"] = dict(conds=c, profiles=[dict(rtt=r, loss=l, cwnd=10) for r in (20, 80, 200) for l in (0, 1, 3, 5)], rounds=150)
    # E2: size sweep with padded ECDSA chains, padded twins of real chains, real ML-DSA for comparison
    sweep = [f"sweep_{k}k" for k in (2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 24, 28, 32, 40, 48)]
    c = [cond(s, s) for s in sweep]
    c += [cond(x, x) for x in ("pad_mldsa44", "pad_mldsa65", "pad_mldsa87", "pad_slhdsa128s", "pad_slhdsa128f")]
    c += [cond(x, x) for x in ("mldsa44", "mldsa65", "mldsa87", "ecdsa256")]
    E["E2"] = dict(conds=c, profiles=[dict(rtt=r, loss=l, cwnd=10) for r, l in ((20, 0), (80, 0), (200, 0), (80, 1), (80, 3), (80, 5))], rounds=150)
    # E3: initial congestion window
    c = [cond(x, x) for x in ("ecdsa256", "mldsa44", "mldsa65", "mldsa87", "pad_slhdsa128s", "pad_slhdsa128f")]
    E["E3"] = dict(conds=c, profiles=[dict(rtt=80, loss=l, cwnd=w) for w in (4, 10, 20, 32) for l in (0, 3)], rounds=150)
    # E4: TLS certificate compression (RFC 8879)
    c = [cond(f"{s}_comp{z}", s, "full", z) for s in REAL for z in (0, 1)]
    E["E4"] = dict(conds=c, profiles=[dict(rtt=80, loss=l, cwnd=10) for l in (0, 3)], rounds=150)
    # E5: hybrid key exchange on top of the authentication cost
    c = [cond(f"{s}_{g}", s, "full", 0, g) for s in ("ecdsa256", "mldsa65") for g in ("X25519", "X25519MLKEM768")]
    E["E5"] = dict(conds=c, profiles=[dict(rtt=r, loss=l, cwnd=10) for r, l in ((80, 0), (80, 3), (200, 0))], rounds=150)
    # E6: sensitivity to how the server writes the handshake flight (one coalesced write or one write per record)
    c = [cond(f"{s}_{m}_co{z}", s, m, 0, "X25519", z) for s in ("ecdsa256", "mldsa44", "mldsa65", "mldsa87") for m in ("full", "supp") for z in (0, 1)]
    E["E6"] = dict(conds=c, profiles=[dict(rtt=80, loss=l, cwnd=10) for l in (0, 3)], rounds=150)
    return E

def jobs(sel, scale):
    E = experiments(); out = []
    for name in sel:
        e = E[name]; rounds = max(CHUNK if name != "E0" else 50, int(e["rounds"] * scale))
        ch = CHUNK if name != "E0" else 50
        for p in e["profiles"]:
            for i in range(0, rounds, ch):
                out.append(dict(exp=name, profile=p, chunk=i // ch, rounds=min(ch, rounds - i)))
    return out

def sh(cmd, check=True, **kw):
    return subprocess.run(cmd, shell=isinstance(cmd, str), check=check, capture_output=True, text=True, **kw)

def setup_pair(k):
    c, s = f"c{k}", f"s{k}"
    for ns in (c, s):
        sh(f"ip netns del {ns}", check=False)
    sh(f"ip netns add {c}"); sh(f"ip netns add {s}")
    sh(f"ip link add vc{k} type veth peer name vs{k}")
    sh(f"ip link set vc{k} netns {c}"); sh(f"ip link set vs{k} netns {s}")
    sh(f"ip netns exec {c} ip addr add 10.20.{k}.1/24 dev vc{k}")
    sh(f"ip netns exec {s} ip addr add 10.20.{k}.2/24 dev vs{k}")
    for ns, dev in ((c, f"vc{k}"), (s, f"vs{k}")):
        sh(f"ip netns exec {ns} ip link set lo up"); sh(f"ip netns exec {ns} ip link set {dev} up")
        sh(f"ip netns exec {ns} ethtool -K {dev} tso off gso off gro off", check=False)
        sh(f"ip netns exec {ns} sysctl -qw net.ipv4.tcp_no_metrics_save=1 net.ipv4.tcp_autocorking=0")

def set_profile(k, p):
    half = p["rtt"] / 2.0
    for ns, dev in ((f"c{k}", f"vc{k}"), (f"s{k}", f"vs{k}")):
        rate = f"rate {RATE_MBIT}mbit" if p["rtt"] > 0 or True else ""
        args = f"delay {half}ms loss {p['loss']}% {rate} limit 100000"
        sh(f"ip netns exec {ns} tc qdisc replace dev {dev} root netem {args}")
    # initial congestion window on the server side route (server sends the large handshake flight)
    sh(f"ip netns exec s{k} ip route replace 10.20.{k}.0/24 dev vs{k} proto kernel scope link src 10.20.{k}.2 initcwnd {p['cwnd']}")
    sh(f"ip netns exec c{k} ip route replace 10.20.{k}.0/24 dev vc{k} proto kernel scope link src 10.20.{k}.1 initcwnd {p['cwnd']}")

def run_job(k, job, e):
    p = job["profile"]; set_profile(k, p)
    servers = []; specs = []; port = 20000 + k * 100
    for c in e["conds"]:
        d = f"{CERTS}/{c['certdir']}"
        chain = f"{d}/chain.pem" if c["mode"] == "full" else f"{d}/leaf.pem"
        ca = f"{d}/root.pem" if c["mode"] == "full" else f"{d}/ica.pem"
        # own process group, so that the pre forked worker of the server dies together with its parent
        # (version 1 of this script left the worker running, which kept the port bound with a stale certificate)
        servers.append(subprocess.Popen(["ip", "netns", "exec", f"s{k}", f"{BIN}/tlsserve", str(port), chain, f"{d}/leaf.key", str(BODY), "2", str(c["coalesce"])],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True))
        specs.append(f"{c['label']},{port},{ca},{c['comp']},{c['groups']}")
        port += 1
    time.sleep(0.6)
    tmp = f"{W}/tmp_{k}.csv"
    if os.path.exists(tmp): os.rename(tmp, f"{tmp}.{int(time.time())}")
    seed = random.randint(1, 10**6)
    t0 = time.time()
    r = subprocess.run(["ip", "netns", "exec", f"c{k}", f"{BIN}/tlsbench", f"10.20.{k}.2", str(job["rounds"]), tmp, str(seed)] + specs,
                       capture_output=True, text=True)
    dt = time.time() - t0
    for s in servers:
        try: os.killpg(s.pid, 15)
        except ProcessLookupError: pass
    for s in servers: s.wait()
    time.sleep(0.2)
    # safety check: no server of this worker may still be alive, or the next job would meet a stale one
    left = sh(f"ip netns pids s{k}", check=False).stdout.split()
    if left:
        for pid in left:
            try: os.kill(int(pid), 9)
            except (ProcessLookupError, ValueError): pass
    if r.returncode != 0:
        raise RuntimeError(f"tlsbench failed: {r.stderr[:300]}")
    rows = []
    with open(tmp) as f:
        for ln in f:
            rows.append(f"{job['exp']},{p['rtt']},{p['loss']},{RATE_MBIT},{p['cwnd']},{job['chunk']},{ln.strip()}")
    return rows, dt

HEADER = "exp,rtt_ms,loss_pct,rate_mbit,initcwnd,chunk,round,label,ok,tcp_ms,hs_ms,ttfb_ms,ttlb_ms,cpu_hs_ms,hs_rx_bytes,hs_tx_bytes"

def key(job):
    p = job["profile"]; return f"{job['exp']}|{p['rtt']}|{p['loss']}|{p['cwnd']}|{job['chunk']}"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["list", "run"])
    ap.add_argument("--exp", default="E0,E1,E2,E3,E4,E5,E6")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--rounds-scale", type=float, default=1.0)
    ap.add_argument("--out-suffix", default="")
    a = ap.parse_args()
    global DONE_LOG
    DONE_LOG = os.path.join(DATA, f"jobs_done{a.out_suffix}.jsonl")
    sh("pkill tlsserve", check=False)  # remove servers left over from an earlier run
    sel = a.exp.split(","); E = experiments(); J = jobs(sel, a.rounds_scale)
    done = set()
    if os.path.exists(DONE_LOG):
        for ln in open(DONE_LOG): done.add(json.loads(ln)["key"])
    todo = [j for j in J if key(j) not in done]
    if a.action == "list":
        print(len(J), "jobs total,", len(todo), "to do")
        return
    # E0 must run alone (CPU cost measurement), everything else runs in parallel workers
    q = queue.Queue(); lock = threading.Lock()
    heavy = sorted([j for j in todo if j["exp"] != "E0"], key=lambda j: -j["profile"]["rtt"])
    for j in heavy: q.put(j)
    results_path = {n: os.path.join(DATA, f"{n}{a.out_suffix}.csv") for n in sel}
    for n, pth in results_path.items():
        if not os.path.exists(pth): open(pth, "w").write(HEADER + "\n")
    errs = []
    def worker(k):
        setup_pair(k)
        while True:
            try: j = q.get_nowait()
            except queue.Empty: return
            try:
                rows, dt = run_job(k, j, E[j["exp"]])
                with lock:
                    with open(results_path[j["exp"]], "a") as f: f.write("\n".join(rows) + "\n")
                    with open(DONE_LOG, "a") as f: f.write(json.dumps(dict(key=key(j), seconds=round(dt, 1), worker=k)) + "\n")
                    print(f"done {key(j)} in {dt:.0f}s (worker {k}), queue left {q.qsize()}", flush=True)
            except Exception as ex:
                with lock: errs.append((key(j), str(ex))); print("ERR", key(j), ex, flush=True)
    th = [threading.Thread(target=worker, args=(k,)) for k in range(1, a.workers + 1)]
    for t in th: t.start()
    for t in th: t.join()
    # E0 alone, on an otherwise idle machine
    e0 = [j for j in todo if j["exp"] == "E0"]
    if e0:
        setup_pair(1)
        for j in e0:
            rows, dt = run_job(1, j, E["E0"])
            with open(results_path["E0"], "a") as f: f.write("\n".join(rows) + "\n")
            with open(DONE_LOG, "a") as f: f.write(json.dumps(dict(key=key(j), seconds=round(dt, 1), worker=1)) + "\n")
            print(f"done {key(j)} in {dt:.0f}s", flush=True)
    env = dict(kernel=platform.release(), python=sys.version.split()[0], date=time.strftime("%Y-%m-%d %H:%M:%S"),
               openssl=sh(f"LD_LIBRARY_PATH=/opt/ossl/lib /opt/ossl/bin/openssl version").stdout.strip(),
               cc=sh("gcc --version | head -1").stdout.strip(), cpu=sh("grep -m1 'model name' /proc/cpuinfo").stdout.strip(),
               congestion=sh("sysctl -n net.ipv4.tcp_congestion_control").stdout.strip(), rate_mbit=RATE_MBIT, body_bytes=BODY)
    json.dump(env, open(os.path.join(DATA, "environment.json"), "w"), indent=1)
    if errs: print("errors:", errs)

if __name__ == "__main__":
    main()
