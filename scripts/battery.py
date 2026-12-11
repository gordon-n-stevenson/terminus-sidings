#!/usr/bin/env python3
"""TRMNL battery logger + runtime estimate.

Cron every 30 min. Appends the panel's battery voltage to var/battery.csv, estimates days left
from the discharge since the last charge, and stores it as `battery_days` in the `data` of the
extensions listed in config.json "battery.extensions", where Liquid reads it as
extension.data.battery_days. Run with --show to print the estimate without writing.
Stdlib only.
"""
import csv
import datetime as dt
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV = os.path.join(ROOT, "var", "battery.csv")
try:
    CFG = json.load(open(os.environ.get("SIDINGS_CONFIG") or os.path.join(ROOT, "config.json")))
except FileNotFoundError:
    raise SystemExit("No config.json: copy config.example.json to config.json, or run tools/setup.py")
TERMINUS = os.path.expanduser((CFG.get("terminus") or {}).get("dir") or "~/terminus")
DEVICE = int((CFG.get("terminus") or {}).get("device_id") or 1)
EXTS = tuple(int(x) for x in (CFG.get("battery") or {}).get("extensions", []))
# Same LiPo curve as terminus/patches/battery-lipo-curve.diff
CURVE = [(4.20, 100), (4.15, 95), (4.11, 90), (4.08, 85), (4.02, 80), (3.98, 75), (3.95, 70),
         (3.91, 65), (3.87, 60), (3.85, 55), (3.84, 50), (3.82, 45), (3.80, 40), (3.79, 35),
         (3.77, 30), (3.75, 25), (3.73, 20), (3.71, 15), (3.69, 10), (3.61, 5), (3.27, 0)]
MIN_SPAN_H = 36      # need this much discharge history before showing an estimate
MIN_DROP_PCT = 3     # ...and at least this much measured drop
CHARGE_JUMP_V = 0.06 # a rise this big between samples = it was charged


def pct(v):
    if v >= CURVE[0][0]:
        return 100.0
    for (v1, p1), (v2, p2) in zip(CURVE, CURVE[1:]):
        if v2 <= v <= v1:
            return p2 + (p1 - p2) * (v - v2) / (v1 - v2)
    return 0.0


def psql(sql):
    r = subprocess.run(["docker", "compose", "exec", "-T", "database", "psql", "-U", "terminus",
                        "-d", "terminus", "-At", "-c", sql], cwd=TERMINUS, capture_output=True,
                       text=True, timeout=60)
    if r.returncode:
        raise SystemExit(f"psql failed: {r.stderr.strip()}")
    return r.stdout.strip()


def load():
    if not os.path.exists(CSV):
        return []
    with open(CSV) as f:
        return [dict(t=dt.datetime.fromisoformat(r["time"]), v=float(r["voltage"]))
                for r in csv.DictReader(f)]


def estimate(rows):
    """Least-squares slope of % over time since the last charge -> days until 0 %."""
    start = 0
    for i in range(1, len(rows)):
        if rows[i]["v"] - rows[i - 1]["v"] >= CHARGE_JUMP_V:
            start = i
    seg = rows[start:]
    # skip the first 2 h after a charge: the voltage sags off the charger quickly
    if seg:
        seg = [r for r in seg if r["t"] - seg[0]["t"] >= dt.timedelta(hours=2)] or seg
    seg = [r for r in seg if r["t"] > rows[-1]["t"] - dt.timedelta(days=10)]
    if len(seg) < 6:
        return None, None
    span_h = (seg[-1]["t"] - seg[0]["t"]).total_seconds() / 3600
    xs = [(r["t"] - seg[0]["t"]).total_seconds() / 86400 for r in seg]
    ys = [pct(r["v"]) for r in seg]
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return None, None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den  # % per day
    drop = max(ys[:3]) - min(ys[-3:])
    if span_h < MIN_SPAN_H or drop < MIN_DROP_PCT or slope >= -0.1:
        return None, -slope
    return max(0, min(365, round(pct(rows[-1]["v"]) / -slope))), -slope


def main():
    show = "--show" in sys.argv
    row = psql(f"select battery_voltage, playlist_id, refresh_rate from device where id={DEVICE};")
    v, pl, rr = row.split("|")
    v = float(v)
    now = dt.datetime.now().replace(microsecond=0)
    rows = load()
    if not show and v > 0:
        new = not os.path.exists(CSV)
        with open(CSV, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "voltage", "percent", "playlist", "refresh"])
            w.writerow([now.isoformat(), v, round(pct(v), 1), pl, rr])
        rows.append(dict(t=now, v=v))
    days, rate = estimate(rows)
    print(f"{now:%Y-%m-%d %H:%M} {v:.2f}V {pct(v):.0f}% samples={len(rows)} "
          f"rate={'%.1f%%/day' % rate if rate else 'n/a'} days_left={days if days is not None else 'not enough data yet'}")
    if show or not EXTS:
        return
    ids = ",".join(map(str, EXTS))
    if days is None:
        psql(f"update extension set data = data - 'battery_days' where id in ({ids}) and data ? 'battery_days';")
    else:
        psql(f"update extension set data = jsonb_set(data, '{{battery_days}}', '{int(days)}'::jsonb) "
             f"where id in ({ids}) and (data->>'battery_days') is distinct from '{int(days)}';")


if __name__ == "__main__":
    main()
