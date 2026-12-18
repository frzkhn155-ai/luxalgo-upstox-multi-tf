#!/usr/bin/env python3
"""
luxalgo_upstox_multi_tf.py  (3m + 5m + 15m in one process)
============================================
Production Engine for NIFTY Options:
- Strategy 1: Trendline Breakouts (LuxAlgo "B" labels)
- Strategy 2: Support & Resistance Bounces (Mean Reversion)

Each timeframe holds its own independent position with its own risk settings.

PE-CE DIRECTION FILTER (added)
  The signals above stay the TRIGGER. Before any order is placed, the slope of
  "PE-CE OI Change (Day)" = sum(put OI - prev OI) - sum(call OI - prev OI) over the
  option chain (Upstox /option/chain) across the last N minutes must agree with the trade:
      CE (long)  needs PE-CE rising     PE (short) needs PE-CE falling
  --pece-mode filter (default) blocks disagreeing signals; shadow only logs what it would
  have blocked (use this with --mode paper first); off restores the original behaviour.
  Files written next to the script:
      pece_samples.csv  the live PE-CE series (also restores today's history after a restart)
      signal_log.csv    every signal that reached the filter, with slope and decision

Token: prefer env UPSTOX_TOKEN (same secret name as other LuxAlgo repos),
then UPSTOX_ACCESS_TOKEN, then empty.
Token: never commit real tokens; use env UPSTOX_TOKEN / GitHub secret.
"""
from __future__ import annotations
import argparse
import csv
import json
import logging
import os
import sys
import threading
import time
from collections import deque
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo
import requests

IST = ZoneInfo("Asia/Kolkata")
MARKET_OPEN = dtime(9, 15)
MARKET_CLOSE = dtime(15, 30)
FORCE_EXIT_TIME = dtime(15, 15)
ENTRY_CUTOFF = dtime(14, 30)

BASE_URL = "https://api.upstox.com/v2"
NIFTY_SPOT_KEY = "NSE_INDEX|Nifty 50"
STATE_FILE = Path("bot_state_multi.json")
PECE_LOG = Path("pece_samples.csv")
SIGNAL_LOG = Path("signal_log.csv")

STALE_GAP_SEC = 30  # a bar with a tick gap larger than this is considered unreliable
STALE_SAME_PX = 15  # this many identical consecutive spot polls (~45 s) => frozen quote

# Token resolution: UPSTOX_TOKEN (preferred) -> UPSTOX_ACCESS_TOKEN -> empty
UPSTOX_ACCESS_TOKEN = (
    os.environ.get("UPSTOX_TOKEN")
    or os.environ.get("UPSTOX_ACCESS_TOKEN")
    or ""
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("luxalgo_live_production_multi.log", encoding="utf-8")
    ]
)
logger = logging.getLogger("LuxMulti")


# ==========================================================================
# 1. LUXALGO INDICATOR ENGINE (BREAKOUTS + BOUNCES)
# ==========================================================================
def evaluate_trendlines(candles: list[dict], length: int = 14, mult: float = 1.0) -> dict:
    """Signals are evaluated on the LAST candle of `candles`, which must be a CLOSED bar."""
    n = len(candles)
    empty_result = {
        "upper": None, "lower": None,
        "up_break": False, "dn_break": False,
        "support_bounce": False, "resistance_reject": False,
        "new_upper": False, "new_lower": False,
        "upper_origin": None, "lower_origin": None
    }
    if n < (length * 2 + 1):
        return empty_result

    # 1. Wilder RMA ATR Calculation
    tr = [0.0] * n
    for i in range(n):
        c = candles[i]
        tr[i] = c["high"] - c["low"] if i == 0 else max(
            c["high"] - c["low"],
            abs(c["high"] - candles[i - 1]["close"]),
            abs(c["low"] - candles[i - 1]["close"])
        )
    atr = [None] * n
    if n >= length:
        a = sum(tr[:length]) / length
        atr[length - 1] = a
        for i in range(length, n):
            a = (a * (length - 1) + tr[i]) / length
            atr[i] = a

    upper = lower = None
    slope_ph = slope_pl = 0.0
    upos = dnos = 0
    up_break = dn_break = False
    support_bounce = resistance_reject = False
    new_upper = new_lower = False
    upper_origin = lower_origin = None
    upper_now = lower_now = None

    for i in range(n):
        p = i - length
        # Pivot High (Pine ta.pivothigh: left >=, right >)
        ph = candles[p]["high"] if (p >= length and
            all(candles[k]["high"] <= candles[p]["high"] for k in range(p - length, p)) and
            all(candles[k]["high"] < candles[p]["high"] for k in range(p + 1, p + length + 1))) else None

        # Pivot Low
        pl = candles[p]["low"] if (p >= length and
            all(candles[k]["low"] >= candles[p]["low"] for k in range(p - length, p)) and
            all(candles[k]["low"] > candles[p]["low"] for k in range(p + 1, p + length + 1))) else None

        s = (atr[i] / length * mult) if atr[i] is not None else None
        pivot_hi = ph is not None and s is not None
        pivot_lo = pl is not None and s is not None

        # Upper trendline: upper := ph ? ph : upper - slope_ph
        if pivot_hi:
            slope_ph, upper = s, ph
            if i == n - 1:
                new_upper = True
                upper_origin = {"time": candles[p]["time"], "price": ph, "slope": slope_ph}
        elif upper is not None:
            upper -= slope_ph

        # Lower trendline: lower := pl ? pl : lower + slope_pl
        if pivot_lo:
            slope_pl, lower = s, pl
            if i == n - 1:
                new_lower = True
                lower_origin = {"time": candles[p]["time"], "price": pl, "slope": slope_pl}
        elif lower is not None:
            lower += slope_pl

        upper_now = upper - slope_ph * length if upper is not None else None
        lower_now = lower + slope_pl * length if lower is not None else None

        c_open = candles[i]["open"]
        c_high = candles[i]["high"]
        c_low = candles[i]["low"]
        c_close = candles[i]["close"]

        # LuxAlgo state machine (exact Pine semantics):
        #   upos := ph ? 0 : close > line ? 1 : upos      'B' = upos rose 0 -> 1
        # On the bar where a new pivot is confirmed the state is forced to 0, so a 'B'
        # can never print on that bar (it can print on the next one).
        up_prev, dn_prev = upos, dnos
        if pivot_hi:
            upos = 0
        elif upper_now is not None and c_close > upper_now:
            upos = 1
        if pivot_lo:
            dnos = 0
        elif lower_now is not None and c_close < lower_now:
            dnos = 1

        # Only report signals for the latest closed candle
        if i == n - 1:
            up_break = upos > up_prev
            dn_break = dnos > dn_prev
            current_atr = atr[i] if atr[i] is not None else 15.0
            tol = max(4.0, current_atr * 0.20)  # Dynamic test tolerance

            # B. Support Bounce (CE Entry) - custom strategy, not a LuxAlgo label
            if lower_now is not None and dnos == 0:
                tested_support = c_low <= (lower_now + tol)
                closed_green_above = (c_close > lower_now) and (c_close > c_open)
                if tested_support and closed_green_above:
                    support_bounce = True

            # C. Resistance Rejection (PE Entry) - custom strategy, not a LuxAlgo label
            if upper_now is not None and upos == 0:
                tested_resistance = c_high >= (upper_now - tol)
                closed_red_below = (c_close < upper_now) and (c_close < c_open)
                if tested_resistance and closed_red_below:
                    resistance_reject = True

    return {
        "upper": upper_now,
        "lower": lower_now,
        "up_break": up_break,
        "dn_break": dn_break,
        "support_bounce": support_bounce,
        "resistance_reject": resistance_reject,
        "new_upper": new_upper,
        "new_lower": new_lower,
        "upper_origin": upper_origin,
        "lower_origin": lower_origin,
    }
