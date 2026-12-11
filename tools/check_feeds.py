#!/usr/bin/env python3
"""Smoke-test the undocumented sports feeds sport.py relies on: each must answer and still have the
fields the parsers read. Exit 1 if any feed broke (the weekly workflow then opens an issue)."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sport"))
os.environ.setdefault("SIDINGS_CONFIG", os.devnull)  # no personal config needed
from sportlib import common, sources  # noqa: E402

failures = []


def check(name, fn):
    try:
        note = fn()
        print(f"ok    {name}: {note}")
    except Exception as e:  # report every feed, not just the first failure
        print(f"FAIL  {name}: {type(e).__name__}: {e}")
        failures.append(name)


def espn():
    d = common.fetch(f"{common.SITE}rugby/scorepanel", 0)
    blocks = d["scores"]
    ev = next(e for b in blocks for e in b.get("events", []))
    ev["competitions"][0]["competitors"][0]["team"]["id"]
    return f"{len(blocks)} competitions"


def epcr():
    html = common.fetch_html(f"{sources.EPCR}champions-cup/matches", 0)
    fx = sources.nuxt_data(html)["fixtures-and-results-champions-cup"]
    m = fx[0]
    m["id"], m["date"], m["homeTeam"]["name"]
    return f"{len(fx)} fixtures"


def world_rugby():
    today = dt.date.today()
    d = common.fetch(f"{sources.WR_API}/match?startDate={today - dt.timedelta(days=7)}&endDate={today}&pageSize=10&page=0", 0)
    m = d["content"][0]
    m["matchId"], m["teams"][0]["name"], m["time"]["millis"]
    return f"{d['pageInfo']['numEntries']} matches this week"


def nrl():
    d = common.fetch(f"{sources.NRL_SITE}/draw/data?competition=111&season={dt.date.today().year}", 0)
    f = d["fixtures"][0]
    f["matchCentreUrl"], f["homeTeam"]["nickName"]
    return f"{len(d['fixtures'])} fixtures in the current round"


check("ESPN scorepanel", espn)
check("EPCR match pages", epcr)
check("World Rugby (pulselive)", world_rugby)
check("nrl.com draw", nrl)
sys.exit(1 if failures else 0)
