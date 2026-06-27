# Patoshi block extraction — notes

## Why this is a script you run, not a CSV produced here

This task asked for Bitcoin main-chain block data (heights 0–50,000) pulled from
a Bitcoin Core node or a public Esplora/mempool API. In the Claude Code remote
environment those sources are **unreachable**:

- No local Bitcoin node (`bitcoind`/`bitcoin-cli` absent, nothing on :8332/:8333).
- `blockstream.info`, `mempool.space`, `blockchain.info`, `blockchair`, and ~11
  other blockchain hosts all return **403 policy denials** at the egress proxy.
  This is a deliberate allowlist egress policy, not rate limiting — only GitHub
  and package registries are reachable.

So the deliverable is the extractor itself, meant to run on a machine with open
network access (your laptop, a server, etc.), where it pulls the data directly
from the authoritative source.

## Usage

```bash
python3 extract_patoshi_blocks.py          # full range 0..50000 via blockstream
```

Pure Python stdlib — no dependencies. It is **resumable** (every block is cached
under `./cache/`, so Ctrl-C and rerun is safe) and **polite** (50 ms spacing +
exponential backoff on 429/5xx).

### Options (environment variables)

```bash
API=https://mempool.space/api python3 extract_patoshi_blocks.py   # alternate source
HI=36000 python3 extract_patoshi_blocks.py                         # degrade: core Patoshi window only
PULL_COINBASE=0 python3 extract_patoshi_blocks.py                  # skip extranonce, ~halves requests
```

## Output & guarantees

- Writes `patoshi_blocks.csv` with columns, in order:
  `height, block_hash, nonce, time, bits, coinbase_scriptsig_hex, version, merkleroot`
- **Pre-flight self-check:** verifies the genesis block (hash, nonce=2083236893,
  bits=1d00ffff, and the "The Times 03/Jan/2009…" headline in the coinbase)
  *before* pulling the range, so a field-mapping bug fails loudly.
- **Post-run self-check:** asserts exactly `HI-LO+1` rows with no missing heights.
- Prints an extraction report to stderr: data source, UTC run timestamp, row
  count, any missing heights, any blocks whose coinbase couldn't be fetched, and
  the raw height-1 values for independent cross-checking. The CSV itself stays
  free of prose/comments.

## Field-mapping notes

- `nonce` is reported as the logical value the API returns (no byte-swapping).
- `bits` is the compact target as hex, e.g. `486604799 -> 1d00ffff`.
- `block_hash`/`merkleroot` are Esplora's conventional big-endian display form.
- `coinbase_scriptsig_hex` is `tx[0].vin[0].scriptsig` of the block's first tx.
