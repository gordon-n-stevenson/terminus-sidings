"""ESPN's public site API: events, tables, form/head-to-head, football and rugby match detail."""
import re
from .common import *  # noqa: F401,F403
from .logos import *  # noqa: F401,F403
from .common import _surname, _kind, _minute, _E  # noqa: F401  (underscore names skip import *)
from .rules import SOCCER_STAT_ROWS  # noqa: F401


def team_name(t):
    return t.get("shortDisplayName") or t.get("displayName") or t.get("name") or t.get("abbreviation") or "?"


def score_text(sport, comp):
    s = comp.get("score")
    if isinstance(s, dict):
        s = s.get("displayValue")
    s = (s or "").strip()
    if sport != "cricket":
        return s, ""
    # cricket: "220 (44.3/50 ov, target 356)" -> ("220", "44.3/50 ov, target 356")
    m = re.match(r"^([^()]*?)\s*\((.*)\)\s*$", s)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return s, ""


def norm_event(sport, e, comp_label, lg=""):
    comp_label = COMP_SHORT.get(comp_label, comp_label)
    c = e["competitions"][0]
    st = c.get("status", {}).get("type", {})
    teams = []
    for x in c.get("competitors", []):
        t = x.get("team", {})
        tid = str(t.get("id", ""))
        main, sub = score_text(sport, x)
        teams.append(dict(id=tid, name=MINE.get((sport, tid)) or team_name(t),
                          abbr=t.get("abbreviation") or "", home=x.get("homeAway") == "home",
                          logo=team_logo(t) or MINE_LOGOS.get((sport, tid), ""),
                          score=main, sub=sub, winner=x.get("winner") in (True, "true"),
                          mine=(sport, tid) in MINE))
    if sport != "cricket":  # football/rugby convention: home team first
        teams.sort(key=lambda t: not t["home"])
    mine = [t for t in teams if t["mine"]]
    desc = e.get("description") or c.get("description") or ""
    label = comp_label
    v = c.get("venue") or {}
    ground, city = (v.get("fullName") or "").strip(), ((v.get("address") or {}).get("city") or "").strip()
    venue = f"{ground}, {city}" if ground and city and city.lower() not in ground.lower() else ground or city
    if sport == "cricket" and desc:
        # "1st T20I (N), England tour of Australia at Melbourne, Nov 21 2026"
        m = re.match(r"^(.*?)(?: \([^)]*\))?, (.*?) at ([^,]+)", desc)
        if m:
            label = m.group(1)
            venue = venue or m.group(3)
    summary = (c.get("status") or {}).get("summary") or ""
    if not summary and sport == "cricket":
        summary = c.get("statusText") or ""
    return dict(
        id=f"{sport}:{e.get('id')}", sport=sport, start=parse_time(e["date"]),
        state=st.get("state") or "pre", detail=st.get("shortDetail") or st.get("detail") or "",
        completed=bool(st.get("completed")), comp=comp_label, label=label, venue=venue,
        teams=teams, mine=bool(mine), low=bool(mine) and all((sport, t["id"]) in LOW for t in mine),
        summary=summary, fmt=(c.get("class") or {}).get("generalClassCard") or "",
        lg=str(lg or ""), status=st.get("name") or "",
    )


def is_womens(ev, raw):
    """Women's cricket (format, series or team names say so)."""
    names = " ".join(t["name"] for t in ev["teams"])
    names += " " + " ".join((x.get("team") or {}).get("displayName") or ""
                            for x in raw["competitions"][0].get("competitors", []))
    text = f'{ev["fmt"]} {ev["comp"]} {ev["label"]} {names} {raw.get("name") or ""}'.lower()
    return "women" in text


def events_from(sport, data, comp_label, lg=""):
    out = []
    for e in (data or {}).get("events", []) or []:
        try:
            if e.get("competitions"):
                ev = norm_event(sport, e, comp_label, lg)
                if sport == "cricket" and SKIP_WOMENS_CRICKET and is_womens(ev, e):
                    continue
                out.append(ev)
        except Exception as ex:  # one odd event must not kill the run
            log(f"skip event {e.get('id')}: {ex}")
    return out


# ---- standings -------------------------------------------------------------------------
def standings(league):
    d = fetch(f"{STAND}{league['sport']}/{league['lg']}/standings", 3600)
    if not d:
        return None
    groups = d.get("children") or [d]
    tables = []
    for g in groups:
        entries = (g.get("standings") or {}).get("entries") or []
        if not entries:
            continue
        rows = []
        for en in entries:
            t = en.get("team", {})
            s = {x.get("name"): x.get("displayValue") for x in en.get("stats", [])}
            tid = str(t.get("id"))
            if league["sport"] == "soccer":
                cols = [s.get("gamesPlayed"), s.get("wins"), s.get("ties"), s.get("losses"),
                        s.get("pointDifferential"), s.get("points")]
            elif league["sport"] == "cricket":
                cols = [s.get("matchesPlayed"), s.get("matchesWon"), s.get("matchesLost"),
                        s.get("noresult"), "", s.get("matchPoints")]
            else:
                cols = [s.get("gamesPlayed"), s.get("gamesWon"), s.get("gamesDrawn"), s.get("gamesLost"),
                        s.get("pointsDifference"), s.get("points")]
            try:
                rank = int(s.get("rank") or 0)
            except ValueError:
                rank = 0
            rows.append(dict(rank=rank, name=t.get("shortDisplayName") or t.get("displayName") or "?", logo=team_logo(t),
                             abbr=t.get("abbreviation") or "",
                             id=tid, mine=(league["sport"], tid) in MINE,
                             cols=[c if c not in (None, "") else "" for c in cols], form=s.get("overall", "")))
        rows.sort(key=lambda r: (r["rank"] or 999))
        for i, r in enumerate(rows):
            r["rank"] = r["rank"] or i + 1
        tables.append(dict(name=g.get("name") or "", rows=rows))
    if not tables:
        return None
    # Prefer the group that contains one of our teams.
    tables.sort(key=lambda t: not any(r["mine"] for r in t["rows"]))
    tab = tables[0]
    season = ((d.get("season") or {}).get("displayName")) or ""
    m = re.match(r"\d{4}(-\d{2})?", season)
    season = m.group(0) if m else season[:9]
    played = sum(int(r["cols"][0] or 0) for r in tab["rows"] if str(r["cols"][0] or "0").isdigit())
    return dict(group=tab["name"], rows=tab["rows"], season=season, played=played)


def trim_rows(rows, n=10):
    if len(rows) <= n:
        return rows
    mine_out = [r for r in rows[n:] if r["mine"]]
    if not mine_out:
        return rows[:n]
    keep = n - len(mine_out) - 1
    return rows[:keep] + [dict(gap=True)] + mine_out


def card(e, now):
    day, tm = fmt_when(e["start"], now)
    a, b = (e["teams"] + [dict(name="?", score="", sub="", mine=False, winner=False, abbr="", logo="")] * 2)[:2]
    return dict(
        id=e["id"], sport=e["sport"], comp=e["comp"], label=e["label"], venue=e["venue"],
        day=day, time=tm, state=e["state"], detail=e["detail"] if e["state"] != "pre" else "",
        summary=e["summary"] if e["state"] != "pre" else "",
        a=a if e["state"] != "pre" else dict(a, score="", sub=""),
        b=b if e["state"] != "pre" else dict(b, score="", sub=""),
        low=e["low"],
        result=result_word(e),
        paused=False,
    )


def result_word(e):
    if e["state"] != "post":
        return ""
    mine = [t for t in e["teams"] if t["mine"]]
    if not mine:
        return ""
    if len(mine) > 1:  # e.g. Australia v England: no single side to cheer for
        return ""
    if any(t["winner"] for t in e["teams"]):
        return "W" if any(t["winner"] for t in mine) else "L"
    a, b = (e["teams"] + [{}, {}])[:2]
    if e["sport"] != "cricket" and a.get("score") and a.get("score") == b.get("score"):
        return "D"
    return ""


def diverse(evs, focus, per_comp=2):
    out, n = [], {}
    for e in evs:
        if focus and e["id"] == focus["id"]:
            continue
        if n.get(e["comp"], 0) >= per_comp:
            continue
        n[e["comp"]] = n.get(e["comp"], 0) + 1
        out.append(e)
    return out


# ---- football: goals, cards, subs, XI in formation, team stats (ESPN summary) ----------------
def _soccer_line(pos):
    """Position code -> (line from the back, left-to-right order). GK=0 ... forwards=5."""
    p = (pos or "").upper()
    side = 0 if p.endswith("-L") or p in ("LB", "LWB", "LM", "LW") else 2 if p.endswith("-R") or p in ("RB", "RWB", "RM", "RW") else 1
    if p.startswith("G"):
        return 0, side
    if p in ("LB", "RB", "LWB", "RWB") or p.startswith("CD") or p.startswith("D") or p.startswith("SW"):
        return 1, side
    if p.startswith("DM"):
        return 2, side
    if p.startswith("AM"):
        return 4, side
    if p.startswith("CF") or p.startswith("F") or p.startswith("S") or p in ("LW", "RW"):
        return 5, side
    return 3, side


def soccer_detail(e):
    if e["sport"] != "soccer" or not e.get("lg"):
        return None
    eid = e["id"].split(":", 1)[1]
    d = fetch(f"{SITE}soccer/{e['lg']}/summary?event={eid}", 60 if e["state"] == "in" else 900)
    if not d:
        return None
    out = {}
    for r in d.get("rosters") or []:
        tid = str((r.get("team") or {}).get("id"))
        starters, bench = [], []
        for p in r.get("roster") or []:
            a = p.get("athlete") or {}
            item = dict(n=p.get("jersey") or "", name=a.get("lastName") or _surname(a.get("displayName")),
                        c=bool(p.get("captain")), on=bool(p.get("subbedIn")), off=bool(p.get("subbedOut")),
                        pos=(p.get("position") or {}).get("abbreviation") or "")
            (starters if p.get("starter") else bench).append(item)
        starters.sort(key=lambda x: _soccer_line(x["pos"]))
        # group into lines from the back, using the formation string when it adds up
        try:
            counts = [1] + [int(x) for x in (r.get("formation") or "").split("-")]
        except ValueError:
            counts = []
        if sum(counts) != len(starters):
            counts, cur = [], None
            for x in starters:
                ln = _soccer_line(x["pos"])[0]
                if ln != cur:
                    counts.append(0)
                    cur = ln
                counts[-1] += 1
        lines, i = [], 0
        for c in counts:
            lines.append(starters[i:i + c])
            i += c
        out[tid] = dict(rows=list(reversed(lines)), bench=bench, has_xv=bool(starters), sep=-1,
                        formation=r.get("formation") or "", subs_on=[], subs_off=[], scores=[], cards=[], card_list=[])
    groups, latest = {}, None
    for x in d.get("keyEvents") or []:
        typ = ((x.get("type") or {}).get("type") or (x.get("type") or {}).get("text") or "").lower()
        tid = str((x.get("team") or {}).get("id"))
        mn = _minute(x.get("clock"))
        label = (x.get("clock") or {}).get("displayValue") or ""
        if mn is not None:
            latest = mn if latest is None else max(latest, mn)
        ps = [(_p.get("athlete") or {}).get("displayName") or "" for _p in x.get("participants") or []]
        if tid not in out:
            continue
        if "substitution" in typ:
            if ps:
                out[tid]["subs_on"].append(f"{_surname(ps[0])} {label}")
            if len(ps) > 1:
                out[tid]["subs_off"].append(f"{_surname(ps[1])} {label}")
            continue
        if "own-goal" in typ or "own goal" in typ:
            k = "og"
        elif "penalty" in typ and ("scored" in typ or "goal" in typ):
            k = "pgoal"
        elif "goal" in typ and "disallowed" not in typ:
            k = "goal"
        elif "yellow" in typ:
            k = "yc"
        elif "red" in typ:
            k = "rc"
        else:
            continue
        name = _surname(ps[0]) if ps else "?"
        if k in ("yc", "rc"):
            out[tid]["card_list"].append(dict(k=k, name=name, m=mn))
        g = groups.setdefault((tid, k, name), dict(k=k, name=name, mins=[], first=mn or 0))
        g["mins"].append(label)
    for (tid, k, _), g in sorted(groups.items(), key=lambda kv: (kv[1]["first"], kv[1]["k"])):
        out[tid]["cards" if k in ("yc", "rc") else "scores"].append(
            dict(k=k, name=g["name"], mins=", ".join(g["mins"]), n=len(g["mins"])))
    stats = {}
    for t in (d.get("boxscore") or {}).get("teams") or []:
        stats[str((t.get("team") or {}).get("id"))] = {x.get("name"): x.get("displayValue") for x in t.get("statistics") or []}
    for tid, st in stats.items():
        if tid in out:
            out[tid]["st"] = st
    comp = ((d.get("header") or {}).get("competitions") or [{}])[0]
    scores = {str((c.get("team") or {}).get("id")): str(c.get("score") or "").strip() for c in comp.get("competitors") or []}
    return dict(teams=out, latest=latest, scores=scores, source="espn", stat_rows=SOCCER_STAT_ROWS)


def rugby_detail(e):
    """ESPN match summary -> per-team scorers/cards (grouped by player), XV in formation, bench, subs."""
    if e["sport"] not in ("rugby", "rugby-league") or not e.get("lg"):
        return None
    eid = e["id"].split(":", 1)[1]
    d = fetch(f"{SITE}{e['sport']}/{e['lg']}/summary?event={eid}", 120 if e["state"] == "in" else 900)
    if not d:
        return None
    out = {}
    for r in d.get("rosters") or []:
        tid = str((r.get("team") or {}).get("id"))
        xv, bench = {}, []
        for p in r.get("roster") or []:
            try:
                j = int(p.get("jersey") or 0)
            except ValueError:
                j = 0
            a = p.get("athlete") or {}
            item = dict(n=j, name=a.get("lastName") or _surname(a.get("displayName")),
                        c=bool(p.get("captain")), on=bool(p.get("subbedIn")), off=bool(p.get("subbedOut")))
            if 1 <= j <= 15:
                xv[j] = item
            elif j > 15:
                bench.append(item)
        bench.sort(key=lambda x: x["n"])
        rows = [[xv.get(n, dict(n=n, name="", c=False, on=False, off=False)) for n in row] for row in FORMATION]
        out[tid] = dict(rows=rows, bench=bench, has_xv=bool(xv),
                        subs_on=[b["name"] for b in bench if b["on"]],
                        subs_off=[x["name"] for x in xv.values() if x["off"]],
                        scores=[], cards=[])
    comp = ((d.get("header") or {}).get("competitions") or [{}])[0]
    scores = {str((c.get("team") or {}).get("id") or c.get("id")): str(c.get("score") or "").strip()
              for c in comp.get("competitors") or []}
    latest = None
    groups = {}
    for x in comp.get("details") or []:
        k = _kind((x.get("type") or {}).get("text"))
        tid = str((x.get("team") or {}).get("id"))
        if not k or tid not in out and tid == "None":
            continue
        mn = _minute(x.get("clock"))
        if mn is not None:
            latest = mn if latest is None else max(latest, mn)
        who = ((x.get("participants") or [{}])[0].get("athlete") or {}).get("displayName") or ""
        name = "Penalty try" if k == "ptry" else _surname(who) if who else "?"
        if k in ("subon", "suboff"):
            t = out.get(tid)
            if t is not None:
                t.setdefault("ev_" + k, []).append(f"{name} {mn}'" if mn is not None else name)
            continue
        if k in ("yc", "rc") and tid in out:
            out[tid].setdefault("card_list", []).append(dict(k=k, name=name, m=mn))
        g = groups.setdefault((tid, k, name), dict(k=k, name=name, mins=[], first=mn or 0))
        if mn is not None:
            g["mins"].append(f"{mn}'")
    for (tid, k, _), g in sorted(groups.items(), key=lambda kv: (kv[1]["first"], kv[1]["k"])):
        t = out.setdefault(tid, dict(rows=[], bench=[], has_xv=False, subs_on=[], subs_off=[], scores=[], cards=[]))
        t["cards" if k in ("yc", "rc") else "scores"].append(dict(k=k, name=g["name"], mins=", ".join(g["mins"]), n=len(g["mins"])))
    for t in out.values():  # substitution events (with minutes) beat the roster's on/off flags
        if t.get("ev_subon"):
            t["subs_on"] = t.pop("ev_subon")
        if t.get("ev_suboff"):
            t["subs_off"] = t.pop("ev_suboff")
    return dict(teams=out, latest=latest, scores=scores)


def espn_extras(e):
    """Last five results, head-to-head and the pool/league table entry from ESPN's match summary."""
    if not e.get("lg"):
        return {}
    eid = e["id"].split(":", 1)[1]
    d = fetch(f"{SITE}{e['sport']}/{e['lg']}/summary?event={eid}", 1800 if e["state"] == "pre" else 300)
    if not d:
        return {}
    form = {}
    for blk in d.get("lastFiveGames") or []:
        tid = str((blk.get("team") or {}).get("id"))
        evs = sorted(blk.get("events") or [], key=lambda x: x.get("gameDate") or "")
        form[tid] = [dict(r=x.get("gameResult") or "", sc=x.get("score") or "", vs=(x.get("opponent") or {}).get("abbreviation") or "")
                     for x in evs][-5:]
    h2h = []
    for blk in d.get("headToHeadGames") or []:
        for x in blk.get("events") or []:
            h2h.append(dict(date=(x.get("gameDate") or "")[:10], score=x.get("score") or "",
                            home=str(x.get("homeTeamId")), res=x.get("gameResult") or ""))
        break
    tables = {}
    for g in (d.get("standings") or {}).get("children") or []:
        for en in (g.get("standings") or {}).get("entries") or []:
            stt = {x.get("name"): x.get("displayValue") for x in en.get("stats", [])}
            tables[str((en.get("team") or {}).get("id"))] = dict(group=g.get("name") or "", rank=stt.get("rank"),
                                                                pts=stt.get("points"), played=stt.get("gamesPlayed"))
    return dict(form=form, h2h=h2h[:1], tables=tables)
