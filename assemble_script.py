#!/usr/bin/env python3
"""Assemble luxalgo_upstox_multi_tf.py from .script_parts/ (one-time bootstrap)."""
from pathlib import Path
parts = sorted(Path(".script_parts").glob("part*.txt"))
if not parts:
    raise SystemExit("no parts found")
out = Path("luxalgo_upstox_multi_tf.py")
data = "".join(p.read_text(encoding="utf-8") for p in parts)
out.write_text(data, encoding="utf-8")
print(f"Wrote {out} ({len(data)} bytes) from {len(parts)} parts")
