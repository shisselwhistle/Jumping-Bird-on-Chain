#!/usr/bin/env python3
"""
Patoshi dataset extractor -- Bitcoin blocks 0..50000 via Esplora REST.

RUN THIS ON YOUR OWN MACHINE (no egress policy there). Pure stdlib, no deps.
- Resumable: every block is cached to ./cache, so you can Ctrl-C and rerun.
- Polite: 50 ms spacing + exponential backoff on errors.
- Self-verifying: hard-checks the genesis block before pulling the range,
  so a field-mapping bug fails loudly instead of producing silent garbage.
- End-of-run self-checks + report block, per the extraction spec.

Output: patoshi_blocks.csv  (columns match the original extraction spec)

Overridable via environment variables (all optional):
  API           default https://blockstream.info/api  (alt: https://mempool.space/api)
  LO, HI        default 0, 50000   (degrade path: set HI=36000)
  PULL_COINBASE default 1          (set 0 to skip extranonce, ~halves requests)
"""
import json, os, sys, time, csv, urllib.request, datetime

API = os.environ.get("API", "https://blockstream.info/api")   # alt: "https://mempool.space/api"
LO = int(os.environ.get("LO", "0"))
HI = int(os.environ.get("HI", "50000"))                        # core Patoshi window is ~0..36000
PULL_COINBASE = os.environ.get("PULL_COINBASE", "1") != "0"    # False -> skip extranonce, halves requests
CACHE = "cache"; os.makedirs(CACHE, exist_ok=True)

def get(url, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return r.read()
        except Exception as e:
            wait = 2 ** i
            sys.stderr.write(f"  retry {url} in {wait}s ({e})\n")
            time.sleep(wait)
    raise RuntimeError(f"gave up on {url}")

def block_at(h):
    fp = f"{CACHE}/blk_{h:06d}.json"
    if os.path.exists(fp):
        return json.load(open(fp))
    bh = get(f"{API}/block-height/{h}").decode().strip()
    bj = json.loads(get(f"{API}/block/{bh}"))
    rec = {
        "height": bj["height"],
        "block_hash": bj["id"],
        "nonce": bj["nonce"],
        "time": bj["timestamp"],
        "bits": format(bj["bits"], "x"),        # 486604799 -> "1d00ffff"
        "coinbase_scriptsig_hex": "",
        "version": bj.get("version", ""),
        "merkleroot": bj.get("merkle_root", ""),
    }
    if PULL_COINBASE:
        try:
            txs = json.loads(get(f"{API}/block/{bh}/txs/0"))
            rec["coinbase_scriptsig_hex"] = txs[0]["vin"][0].get("scriptsig", "")
        except Exception as e:
            sys.stderr.write(f"  coinbase pull failed @ {h} ({e})\n")
    json.dump(rec, open(fp, "w"))
    time.sleep(0.05)
    return rec

# --- sanity gate: verify genesis before doing real work ---
g = block_at(0)
assert g["block_hash"] == "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f", \
    "GENESIS HASH MISMATCH -> field mapping is wrong, stop."
assert g["nonce"] == 2083236893, "GENESIS NONCE MISMATCH -> stop."
assert g["bits"] == "1d00ffff", "GENESIS BITS MISMATCH -> stop."
if g["coinbase_scriptsig_hex"]:
    headline = bytes.fromhex(g["coinbase_scriptsig_hex"]).decode("latin1")
    assert "The Times 03/Jan/2009 Chancellor on brink of second bailout for banks" in headline, \
        "GENESIS HEADLINE MISMATCH -> coinbase field mapping is wrong, stop."
    print("headline ok", file=sys.stderr)
elif PULL_COINBASE:
    sys.stderr.write("WARN: genesis coinbase came back empty\n")
print("genesis verified -- starting range", file=sys.stderr)

rows = []
for h in range(LO, HI + 1):
    rows.append(block_at(h))
    if h % 500 == 0:
        print(f"  ...{h}/{HI}", file=sys.stderr)

cols = ["height", "block_hash", "nonce", "time", "bits",
        "coinbase_scriptsig_hex", "version", "merkleroot"]
with open("patoshi_blocks.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=cols); w.writeheader()
    for r in sorted(rows, key=lambda x: x["height"]):
        w.writerow(r)

# --- mandatory end-of-run self-checks (catch gaps / off-by-ones) ---
got = sorted(r["height"] for r in rows)
expected = list(range(LO, HI + 1))
missing = sorted(set(expected) - set(got))
assert len(got) == len(expected) and not missing, \
    f"ROW COUNT/GAP CHECK FAILED: have {len(got)}, expected {len(expected)}, missing {missing[:20]}..."
no_coinbase = [r["height"] for r in rows if PULL_COINBASE and not r["coinbase_scriptsig_hex"]]

# --- report block (printed to stderr; CSV stays clean) ---
run_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
h1 = next((r for r in rows if r["height"] == 1), None)
print("\n================ EXTRACTION REPORT ================", file=sys.stderr)
print(f"data source        : {API}", file=sys.stderr)
print(f"run completed (UTC): {run_utc}", file=sys.stderr)
print(f"rows written       : {len(rows)}  (heights {LO}..{HI}, no gaps)", file=sys.stderr)
print(f"heights missing    : {missing if missing else 'none'}", file=sys.stderr)
print(f"coinbase missing at: {no_coinbase if no_coinbase else 'none'}", file=sys.stderr)
if h1:
    print("height 1 (cross-check):", file=sys.stderr)
    print(f"  height  = {h1['height']}", file=sys.stderr)
    print(f"  nonce   = {h1['nonce']}", file=sys.stderr)
    print(f"  time    = {h1['time']}", file=sys.stderr)
    print(f"  coinbase_scriptsig_hex = {h1['coinbase_scriptsig_hex']}", file=sys.stderr)
print("===================================================", file=sys.stderr)
print(f"wrote patoshi_blocks.csv  ({len(rows)} rows)", file=sys.stderr)
