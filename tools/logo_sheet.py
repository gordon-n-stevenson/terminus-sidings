"""Collect every team logo the Sport screen can show -> patch.rb for a contact-sheet preview."""
import json
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sport"))
import sport
import datetime as dt
seen = {}
def add(sp, t, why):
    key = (sp, t.get("id") or t.get("name"))
    if key not in seen:
        seen[key] = dict(sport=sp, name=t.get("name"), abbr=t.get("abbr") or "", logo=t.get("logo") or "", why=why)
today = dt.date.today()
for L in sport.LEAGUES:
    if sport.in_window(L, today, slack=35):
        st = sport.standings(L)
        for r in (st or {}).get("rows", []):
            add(L["sport"], dict(id=r["id"], name=r["name"], abbr=r.get("abbr"), logo=r.get("logo")), L.get("short") or L["name"])
for sp in sport.SCOREPANELS:
    d = sport.fetch(f"{sport.SITE}{sp}/scorepanel", 3600)
    for blk in (d or {}).get("scores", []) or []:
        for e in sport.events_from(sp, blk, ""):
            if e["mine"]:
                for t in e["teams"]:
                    add(sp, t, "fixture")
for (sp, tid), nm in sport.MINE.items():
    if not any(k == (sp, tid) for k in seen):
        seen[(sp, tid)] = dict(sport=sp, name=nm, abbr="", logo="", why="followed (no data)")
items = sorted(seen.values(), key=lambda x: (x["logo"] != "", x["sport"], x["name"]))
print(f"{len(items)} teams, {sum(1 for x in items if not x['logo'])} without logo", file=sys.stderr)
for x in items:
    if not x["logo"]:
        print("  missing:", x["sport"], x["name"], x["why"], file=sys.stderr)
out = sys.argv[1]
with open(out, "w") as f:
    f.write("require 'json'\ndata['source_1'] = JSON.parse(<<~'J')\n" + json.dumps(dict(items=items)) + "\nJ\n")
