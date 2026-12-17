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
then UPSTOX_ACCESS_TOKEN, then the hardcoded fallback below.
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
