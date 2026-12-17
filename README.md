# LuxAlgo Upstox Multi-Timeframe Bot (3m + 5m + 15m)

Single process that runs **three independent** LuxAlgo strategies on NIFTY options:

| Timeframe | Default SL | Breakeven | Trail start | Giveback |
|-----------|------------|-----------|-------------|----------|
| 3m | 15% | +6% | +8% | 20% |
| 5m | 20% | +8% | +11% | 22% |
| 15m | 25% | +10% | +14% | 25% |

Each timeframe has its own position, stop, and trade counter. One shared spot feed and one warm-up fetch.

## Strategies

1. **Trendline breakouts** — LuxAlgo "B" labels (resistance breakout → CE, support breakdown → PE)
2. **Support / resistance bounces** — mean-reversion entries on tests of the dynamic lines

### PE-CE OI direction filter

Before any order is placed, the slope of **PE−CE day OI change** (option chain) over the last N minutes must agree with the trade:

- CE (long) needs PE−CE **rising**
- PE (short) needs PE−CE **falling**

| `--pece-mode` | Behaviour |
|---------------|-----------|
| `filter` (default) | Block disagreeing signals |
| `shadow` | Log only (good with `--mode paper`) |
| `off` | Original behaviour |

Logs written next to the script: `pece_samples.csv`, `signal_log.csv`.

## Token

| Priority | Source |
|----------|--------|
| 1 | `UPSTOX_TOKEN` env / GitHub secret |
| 2 | `UPSTOX_ACCESS_TOKEN` |
| 3 | `--token` |

Never commit real tokens. Final's workflow can sync `UPSTOX_TOKEN` into this repo after OAuth.

## GitHub Actions

Workflow: **LuxAlgo Multi-TF Bot** (manual trigger only).

- Market pre-check: weekend, start window 09:05–14:30 IST, Upstox holiday status
- Default first run: **paper** mode
- Job timeout ~6h (GitHub-hosted hard limit). Start by ~09:10 IST so force-exit at 15:15 can finish
- Optional secret `UPSTOX_PROXY_URL` — live orders without an Indian/residential IP often hit `UDAPI1154`
- Session logs committed back to the repo

### Secrets

| Secret | Required | Notes |
|--------|----------|-------|
| `UPSTOX_TOKEN` | Yes | Synced by Final, or set manually |
| `UPSTOX_PROXY_URL` | For live | Same proxy Final uses |

## Local quick start

```bash
pip install -r requirements.txt
export UPSTOX_TOKEN="your_token_here"

python luxalgo_upstox_multi_tf.py --mode paper
python luxalgo_upstox_multi_tf.py --mode live --qty 65 --pece-mode shadow
```

### Useful flags

```bash
# Only 5m and 15m
python luxalgo_upstox_multi_tf.py --intervals 5,15 --mode paper

# Custom SL per TF
python luxalgo_upstox_multi_tf.py --sl 3=12,5=18,15=22 --mode paper

# PE-CE lookback / min slope
python luxalgo_upstox_multi_tf.py --pece-lookback 10 --pece-min-slope 0 --pece-mode filter
```

## Files

| File | Purpose |
|------|---------|
| `luxalgo_upstox_multi_tf.py` | Main bot |
| `bot_state_multi.json` | Positions + trade counts |
| `pece_samples.csv` | Live PE−CE series |
| `signal_log.csv` | Every signal that hit the filter |
| `luxalgo_live_production_multi.log` | Runtime log |

## Disclaimer

Experimental software. Options trading involves substantial risk of loss. Use at your own risk.
