#!/usr/bin/env python3
"""Read a value from config.json for shell scripts:  cfg.py terminus.dir  /  cfg.py --mode [auto|NAME]"""
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.environ.get("SIDINGS_CONFIG") or os.path.join(ROOT, "config.json")
try:
    cfg = json.load(open(CONF))
except FileNotFoundError:
    sys.exit("No config.json: copy config.example.json to config.json, or run tools/setup.py")


def get(path, default=""):
    cur = cfg
    for k in path.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def in_days(spec, dow):  # spec "1-5" (Mon-Fri) or "6,7"
    for part in str(spec).split(","):
        a, _, b = part.partition("-")
        if int(a) <= dow <= int(b or a):
            return True
    return False


if sys.argv[1] == "--mode":
    modes = get("modes.schedule", [])
    want = sys.argv[2] if len(sys.argv) > 2 else "auto"
    now = dt.datetime.now()
    hm = now.hour * 100 + now.minute
    pick = None
    for m in modes:
        if want != "auto":
            if m["name"] == want:
                pick = m
        elif m.get("default") is not True and in_days(m.get("days", "1-7"), now.isoweekday()) \
                and int(m["from"]) <= hm < int(m["to"]):
            pick = m
            break
    if not pick and want == "auto":
        pick = next((m for m in modes if m.get("default")), None)
    if not pick:
        sys.exit(f"unknown mode {want!r}")
    managed = {str(k): v for k, v in get("modes.parked_interval", {}).items()}
    print(json.dumps(dict(name=pick["name"], playlist=pick["playlist"], refresh=pick["refresh"],
                          active=pick["active"], interval=pick["interval"], managed=managed)))
else:
    v = get(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "")
    print(json.dumps(v) if isinstance(v, (dict, list)) else os.path.expanduser(str(v)))
