"""Cricket match detail (ESPN): who's batting and bowling, the last few overs ball by ball, the
partnership and last wicket, and at lunch/tea/innings breaks a summary of the session just played
with the forecast for the ground.

The pure functions (ball_chip, last_overs, session_summary, interval_from_notes, last_wicket,
situation) take plain dicts so the tests can feed them recorded data; cricket_detail() does the
fetching and glues them together.
"""
import datetime as dt
import html
import math
import re
from .common import *  # noqa: F401,F403
from .common import _surname  # noqa: F401
from .common import ordinal  # noqa: F401

PBP_PAGE = 240          # balls per play-by-play page: two pages cover a whole session
OVERS_SHOWN = 24   # enough for the runs-per-over chart (last 20)
# interval note prefix -> (label, usual length in minutes; None = no resume time to show)
INTERVALS = {"lunch": ("Lunch", 40), "tea": ("Tea", 20), "dinner": ("Dinner", 40),
             "innings break": ("Innings break", None), "end of day": ("Stumps", None),
             "stumps": ("Stumps", None)}
INNINGS_BREAK_MIN = {"t20": 20, "od": 30, "multi": 10}


def _name(a):
    a = (a or {}).get("athlete") or a or {}
    return a.get("lastName") or _surname(a.get("displayName") or a.get("name") or a.get("fullName") or "?")


def _overs_text(ov):
    """29.0 -> "29", 29.3 -> "29.3" (ESPN gives overs as a float in x.y notation)."""
    try:
        f = float(ov)
    except (TypeError, ValueError):
        return str(ov or "")
    return str(int(f)) if f == int(f) else f"{f:.1f}"


def _balls_to_overs(balls):
    return f"{balls // 6}" if balls % 6 == 0 else f"{balls // 6}.{balls % 6}"


# ---- ball by ball ---------------------------------------------------------------------------
def ball_chip(x):
    """One play-by-play item -> {"t": text, "k": kind}. Kinds: dot, run, four, six, w (wicket, "Out"),
    x (wide "W" / no-ball "NB": an extra delivery), lb (leg byes "LB" / byes "B")."""
    pt = ((x.get("playType") or {}).get("description") or "").lower()
    inn = x.get("innings") or {}
    total = int(inn.get("totalRuns") or x.get("scoreValue") or 0)
    if (x.get("dismissal") or {}).get("dismissal") or pt == "out":
        return dict(t="Out", k="w")
    if inn.get("wides") or "wide" in pt:   # W = wide, NB = no-ball, LB = leg byes, B = byes
        return dict(t="W" if total <= 1 else f"{total}W", k="x")
    if inn.get("noBalls") or "no ball" in pt:
        return dict(t="NB" if total <= 1 else f"{total}NB", k="x")
    if inn.get("legByes") or inn.get("byes") or "bye" in pt:
        tag = "LB" if inn.get("legByes") or "leg" in pt else "B"
        return dict(t=tag if total <= 1 else f"{total}{tag}", k="lb")
    if pt == "six" or total == 6:
        return dict(t="6", k="six")
    if pt == "four" or (total == 4 and pt != "run"):
        return dict(t="4", k="four")
    if total == 0:
        return dict(t="", k="dot")
    return dict(t=str(total), k="run")


def last_overs(items, n=OVERS_SHOWN):
    """Play-by-play items (oldest first) -> the last n overs of the current innings, newest first:
    [{"no": 149, "bowler": "Starc", "balls": [chips], "runs": 2, "wkts": 0, "done": False}]."""
    if not items:
        return []
    period = items[-1].get("period")
    overs = {}
    for x in items:
        if x.get("period") != period:
            continue
        no = (x.get("over") or {}).get("number")
        if no is None:
            continue
        o = overs.setdefault(no, dict(no=no, bowler=_name(x.get("bowler")), balls=[], runs=0, wkts=0, done=False))
        c = ball_chip(x)
        o["balls"].append(c)
        o["runs"] += int((x.get("innings") or {}).get("totalRuns") or 0)
        o["wkts"] += c["k"] == "w"
        o["done"] = bool((x.get("over") or {}).get("complete"))
    return [overs[k] for k in sorted(overs, reverse=True)[:n]]


def session_summary(items):
    """Balls of the latest (day, session) -> runs, wickets and overs in it, plus who did best."""
    if not items:
        return None
    last = items[-1].get("innings") or {}
    key = (last.get("day"), last.get("session"))
    balls = [x for x in items if ((x.get("innings") or {}).get("day"), (x.get("innings") or {}).get("session")) == key]
    runs = wkts = legal = 0
    bat, bowl = {}, {}
    for x in balls:
        inn = x.get("innings") or {}
        total = int(inn.get("totalRuns") or 0)
        runs += total
        out = bool((x.get("dismissal") or {}).get("dismissal"))
        wkts += out
        if not inn.get("wides") and not inn.get("noBalls"):
            legal += 1
        b = bat.setdefault(_name(x.get("batsman")), [0, 0])
        b[0] += int((x.get("batsman") or {}).get("runs") or 0)
        b[1] += 0 if inn.get("wides") else 1
        w = bowl.setdefault(_name(x.get("bowler")), [0, 0])
        dtext = ((x.get("dismissal") or {}).get("text") or "").lower()
        w[0] += out and "run out" not in dtext
        w[1] += total - int(inn.get("byes") or 0) - int(inn.get("legByes") or 0)
    top_bat = max(bat.items(), key=lambda kv: (kv[1][0], -kv[1][1]), default=None)
    top_bowl = max(bowl.items(), key=lambda kv: (kv[1][0], -kv[1][1]), default=None)
    mix = dict(dot=0, run=0, four=0, six=0, extra=0)
    for x in balls:
        k = ball_chip(x)["k"]
        mix["dot" if k in ("dot", "w") else "extra" if k in ("x", "lb") else k] += 1
    n = max(1, len(balls))
    shares = [dict(k=k, n=v, pct=round(100 * v / n)) for k, v in mix.items() if v]
    return dict(day=key[0], session=key[1], runs=runs, wkts=wkts, overs=_balls_to_overs(legal), mix=shares,
                dot_pct=round(100 * mix["dot"] / n), fours=mix["four"], sixes=mix["six"],
                bat=f"{top_bat[0]} {top_bat[1][0]} ({top_bat[1][1]})" if top_bat and top_bat[1][0] else "",
                bowl=f"{top_bowl[0]} {top_bowl[1][0]}/{top_bowl[1][1]}" if top_bowl and top_bowl[1][0] else "")


# ---- interval detection -------------------------------------------------------------------------
_NOTE = re.compile(r"^(?P<kind>[A-Za-z ]+?):\s*(?P<team>.+?)\s+-\s+(?P<runs>\d+)/(?P<wkts>\d+)\s+in\s+(?P<ov>[\d.]+)\s+overs")


def interval_from_notes(notes, batting=None, runs=None, wkts=None, fresh=False):
    """ESPN writes a match note at every break ("Lunch: New Zealand - 207/4 in 85.0 overs (...)").
    If the newest break note still matches the score, play hasn't restarted: return its label
    ("Lunch", "Tea", "Innings break", ...), else None. Drinks breaks are ignored. `fresh` means the
    current innings has had no balls yet (the side after an innings break hasn't started)."""
    for n in reversed(notes or []):
        if n.get("type") != "matchnote":
            continue
        m = _NOTE.match(n.get("text") or "")
        if not m:
            continue
        kind = m.group("kind").strip().lower()
        if kind == "drinks":
            return None
        if kind not in INTERVALS:
            continue
        same = (batting, runs, wkts) == (m.group("team"), int(m.group("runs")), int(m.group("wkts")))
        if same or (kind == "innings break" and fresh):
            return INTERVALS[kind][0]
        return None
    return None


# ---- scorecard bits ----------------------------------------------------------------------------
_DISMISSAL = re.compile(r"^(?P<who>.*?)\s+(?P<runs>\d+)\s+\((?P<balls>\d+)b")


def last_wicket(fow, items):
    """Last fall of wicket of the innings -> "Phillips b Rocchiccioli 79 (154)" (how out comes from
    the ball-by-ball when it is recent enough, else just the batter's score)."""
    if not fow:
        return ""
    f = fow[-1]
    nm = _name(f.get("athlete"))
    line = f"{nm} {f.get('runsScored', '')} ({f.get('ballsFaced', '')})"
    for x in reversed(items or []):
        d = x.get("dismissal") or {}
        if not d.get("dismissal"):
            continue
        m = _DISMISSAL.match(re.sub(r"\s+", " ", html.unescape(d.get("text") or "").replace("†", "")))   # † marks the keeper
        if m:
            how = re.sub(r"\b[A-Z]{1,3} (?=[A-Z][a-z'’])", "", m.group("who"))   # drop initials: "GD Phillips b ..."
            if nm in how:
                line = f"{how} {m.group('runs')} ({m.group('balls')})"
        break   # only the most recent dismissal can be the last wicket
    return line


def situation(kind, inn_stats, target, chasing_runs, summary):
    """The one-line match situation under the scores."""
    g = inn_stats or {}
    bits = []
    if summary:
        bits.append(summary)
    try:
        rr = float(g.get("runRate") or 0)
    except ValueError:
        rr = 0
    if kind != "multi" and target and chasing_runs is not None:
        left = g.get("remainingOvers")
        try:
            balls_left = round(float(left) // 1 * 6 + (float(left) % 1) * 10) if left not in (None, "") else None
        except ValueError:
            balls_left = None
        need = int(target) - int(chasing_runs)
        if balls_left and need > 0:
            bits.append(f"need {6 * need / balls_left:.2f} an over")
    if rr:
        bits.append(f"RR {rr:.2f}")
    ro, rr10, rw10 = g.get("recentOvers"), g.get("runInRecentOvers"), g.get("wicketInRecentOvers")
    if ro and rr10 not in (None, ""):
        bits.append(f"last {ro} ov {rr10}/{rw10 or 0}")
    return bits


# ---- venue forecast (Open-Meteo, no key) ------------------------------------------------------------
GEO = "https://geocoding-api.open-meteo.com/v1/search?count=5&language=en&format=json&name="
METEO = ("https://api.open-meteo.com/v1/forecast?hourly=temperature_2m,precipitation_probability,"
         "wind_speed_10m&forecast_hours=4&timezone=UTC&latitude={}&longitude={}")


def venue_forecast(city, country):
    """Next three hours at the ground -> {"text": "24°, 10% chance of rain, wind 18 km/h", ...}
    (the worst hour for rain and wind). {} if the place can't be found."""
    if not city:
        return {}
    import urllib.parse
    g = fetch(GEO + urllib.parse.quote(city), 30 * 86400) or {}
    hits = g.get("results") or []
    hit = next((h for h in hits if country and h.get("country") == country), hits[0] if hits else None)
    if not hit:
        return {}
    f = fetch(METEO.format(hit["latitude"], hit["longitude"]), 1800) or {}
    h = f.get("hourly") or {}
    temp, rain, wind = (h.get("temperature_2m") or [])[:3], (h.get("precipitation_probability") or [])[:3], (h.get("wind_speed_10m") or [])[:3]
    if not temp:
        return {}
    rain_max = max((r or 0 for r in rain), default=0)
    wind_max = round(max((w or 0 for w in wind), default=0))
    return dict(text=f"{round(temp[0])}°, {rain_max}% rain, wind {wind_max} km/h",
                rain=rain_max, temp=round(temp[0]), wind=wind_max)


# ---- the lot ------------------------------------------------------------------------------------------
def _stats(ls):
    out = {}
    for cat in ((ls.get("statistics") or {}).get("categories") or []):
        for s in cat.get("stats") or []:
            out[s.get("name")] = s.get("displayValue")
    return out


def play_by_play(e, count, live):
    """The last ~two pages of ball-by-ball, oldest first."""
    eid = e["id"].split(":", 1)[1]
    base = f"{SITE}cricket/{e['lg']}/playbyplay?event={eid}&limit={PBP_PAGE}"
    pages = max(1, math.ceil((count or 1) / PBP_PAGE))
    items = []
    for p in ([pages - 1] if pages > 1 else []) + [pages]:
        d = fetch(f"{base}&page={p}", 60 if live else 900, bust=live and p == pages) or {}
        items += (d.get("commentary") or {}).get("items") or []
    seen, out = set(), []
    for x in sorted(items, key=lambda x: x.get("sequence") or 0):
        if x.get("id") not in seen and x.get("shortText") and (x.get("innings") or {}).get("day"):  # skip blank placeholders
            seen.add(x.get("id"))
            out.append(x)
    return out


def cricket_detail(e, now_utc=None):
    """ESPN summary + play-by-play -> everything the cricket match screen shows. None on failure."""
    if e["sport"] != "cricket" or not e.get("lg"):
        return None
    live = e["state"] == "in"
    eid = e["id"].split(":", 1)[1]
    d = fetch(f"{SITE}cricket/{e['lg']}/summary?event={eid}", 60 if live else 900, bust=live)
    if not d:
        return None
    comp = ((d.get("header") or {}).get("competitions") or [{}])[0]
    kind = cricket_kind(e)
    teams, cur, cur_tid, last_done = {}, None, None, None
    for c in comp.get("competitors") or []:
        tid = str((c.get("team") or {}).get("id") or c.get("id"))
        inns = []
        for ls in c.get("linescores") or []:
            if not ls.get("isBatting") and not ls.get("runs") and not ls.get("wickets"):
                continue
            w = int(ls.get("wickets") or 0)
            score = f"{ls.get('runs', 0)}" + ("" if w == 10 else f"/{w}")
            if ls.get("description") == "declared" or "dec" in (ls.get("description") or ""):
                score += "d"
            inns.append(dict(score=score, ov=_overs_text(ls.get("overs")), cur=bool(ls.get("isCurrent")),
                             period=ls.get("period")))
            if ls.get("isCurrent"):
                cur, cur_tid = ls, tid
        teams[tid] = dict(inns=inns, name=(c.get("team") or {}).get("displayName") or "")
        for ls in c.get("linescores") or []:   # the latest finished innings (for innings-break lines)
            if not ls.get("isCurrent") and (ls.get("runs") or ls.get("wickets")) and (
                    not last_done or (ls.get("period") or 0) > last_done["period"]):
                lim = _stats(ls).get("overLimit")
                last_done = dict(period=ls.get("period") or 0, team=teams[tid]["name"], runs=int(ls.get("runs") or 0),
                                 wkts=int(ls.get("wickets") or 0), ov=_overs_text(ls.get("overs")),
                                 limit=_overs_text(lim) if lim not in (None, "", "0", "0.0") else "")
    items = play_by_play(e, comp.get("commentaryCount"), live) if comp.get("commentaryCount") else []
    out = dict(teams=teams, kind=kind, batting=cur_tid, period=(cur or {}).get("period"), overs=last_overs(items), crease=[], attack=[],
               partnership="", last_wkt="", status=(comp.get("status") or {}).get("session") or "")
    g = _stats(cur) if cur else {}
    if cur:
        p = (cur.get("partnerships") or [None])[-1]
        if p and p.get("fowType") != "out":
            balls = sum(int(b.get("balls") or 0) for b in p.get("batsmen") or [])
            out["partnership"] = f"{p.get('runs', 0)} ({balls})"
        out["last_wkt"] = last_wicket(cur.get("fow"), items)
    if items:
        x = items[-1]
        same_inns = cur is not None and x.get("period") == cur.get("period")
        if same_inns:
            for key in ("batsman", "otherBatsman"):
                b = x.get(key) or {}
                if not b.get("athlete"):
                    continue
                if key == "batsman" and (x.get("dismissal") or {}).get("dismissal"):
                    continue   # just out: the new batter hasn't faced yet
                out["crease"].append(dict(name=_name(b), r=b.get("totalRuns", 0), b=b.get("faced", 0),
                                          fours=b.get("fours", 0), sixes=b.get("sixes", 0)))
            for key in ("bowler", "otherBowler"):
                b = x.get(key) or {}
                if b.get("athlete"):
                    out["attack"].append(dict(name=_name(b), fig=f"{b.get('wickets', 0)}/{b.get('conceded', 0)}",
                                              ov=_overs_text(b.get("overs")), m=b.get("maidens", 0)))
        out["last_ball_ts"] = (x.get("bbbTimestamp") or 0) / 1000
    batting_name = teams.get(cur_tid, {}).get("name")
    notes = d.get("notes") or []
    fresh = cur is not None and not cur.get("overs") and int(cur.get("runs") or 0) == 0
    iv = interval_from_notes(notes, batting_name, int(cur["runs"]) if cur else None,
                             int(cur["wickets"]) if cur else None, fresh) if live else None
    if live and not iv and fresh and (cur.get("period") or 1) > 1:
        iv = "Innings break"
    out["interval"] = iv or ""
    target = g.get("target") if g.get("target") not in ("0", "", None) else None
    out["situation"] = situation(kind, g, target, int(cur["runs"]) if cur else None,
                                 (comp.get("status") or {}).get("summary") or "")
    if kind == "multi" and g.get("remainingOvers") not in (None, "", "0", "0.0") and not iv:
        out["situation"].append(f"{_overs_text(g['remainingOvers'])} ov left today")
    if iv:
        out["session"] = session_summary(items)
        mins = INTERVALS.get(iv.lower(), (iv, None))[1]
        if iv == "Innings break":
            mins = INNINGS_BREAK_MIN.get(kind)
        if mins and out.get("last_ball_ts"):
            out["resume"] = fmt_time(dt.datetime.fromtimestamp(out["last_ball_ts"] + mins * 60, UTC))
        v = ((d.get("gameInfo") or {}).get("venue") or {}).get("address") or {}
        out["forecast"] = venue_forecast(v.get("city"), v.get("country"))
        out["city"] = v.get("city") or ""
        out["tops"] = innings_tops(d.get("matchcards") or [])
        out["bowling"] = bowling_card(d.get("matchcards") or [])
        out["break_line"] = break_line(last_done, kind) if iv == "Innings break" else ""
    return out


def innings_tops(cards):
    """Best two batters and bowlers of the latest innings on the scorecard, shaped like the crease
    and attack rows so the screen can show them in the same place at an innings break."""
    bat = [c for c in cards if c.get("headline") == "Batting"]
    bowl = [c for c in cards if c.get("headline") == "Bowling"]
    out = dict(bat=[], bowl=[])
    if bat:
        ps = [p for p in bat[-1].get("playerDetails") or [] if str(p.get("runs") or "").isdigit()]
        ps.sort(key=lambda p: (-int(p["runs"]), int(p.get("ballsFaced") or 0)))
        out["bat"] = [dict(name=_surname(p["playerName"]) + ("*" if p.get("dismissal") == "not out" else ""),
                           r=int(p["runs"]), b=int(p.get("ballsFaced") or 0)) for p in ps[:2]]
    if bowl:
        ps = [p for p in bowl[-1].get("playerDetails") or [] if str(p.get("wickets") or "").isdigit()]
        ps.sort(key=lambda p: (-int(p["wickets"]), int(p.get("conceded") or 0)))
        out["bowl"] = [dict(name=_surname(p["playerName"]), fig=f"{p['wickets']}/{p['conceded']}",
                            ov=_overs_text(p.get("overs")), m=p.get("maidens")) for p in ps[:2]]
    return out


def break_line(done, kind):
    """At an innings break: "Australia 379 all out in 112.5 overs", or for a limited-overs first
    innings "Target 180 from 20 overs, 9.00 an over"."""
    if not done:
        return ""
    if kind != "multi" and done["period"] == 1:
        lim = done["limit"] or done["ov"]
        try:
            rate = f", {(done['runs'] + 1) / float(lim):.2f} an over"
        except (TypeError, ValueError, ZeroDivisionError):
            rate = ""
        return f"Target {done['runs'] + 1} from {lim} overs{rate}"
    how = "all out" if done["wkts"] == 10 else f"for {done['wkts']}"
    return f"{done['team']} {done['runs']} {how} in {done['ov']} overs"


def bowling_card(cards, n=6):
    """The latest innings' bowling figures, in bowling order: name, overs, maidens, runs, wickets."""
    bowl = [c for c in cards if c.get("headline") == "Bowling"]
    if not bowl:
        return []
    return [dict(name=_surname(p.get("playerName")), o=_overs_text(p.get("overs")), m=p.get("maidens") or "0",
                 r=p.get("conceded") or "0", w=p.get("wickets") or "0")
            for p in (bowl[-1].get("playerDetails") or [])[:n] if p.get("overs")]


def chart_top(overs, n=20):
    """The runs-per-over chart's scale: the biggest of the last n overs, at least 6, rounded up to even
    so the halfway mark is a whole number."""
    top = max([o["runs"] for o in overs[:n]] + [6])
    return top + top % 2


def manhattan(overs, n=20):
    """Newest-first overs -> the last n as bars (oldest first) with height as % of chart_top()."""
    top = chart_top(overs, n)
    return [dict(no=o["no"], runs=o["runs"], wkts=o["wkts"], h=round(100 * o["runs"] / top))
            for o in reversed(overs[:n])]


SESSION_NAMES = {1: "Morning session", 2: "Afternoon session", 3: "Evening session"}


def apply_cricket(card, cd, why=""):
    """Fold cricket_detail() into the match card: fresher scores (the summary runs ahead of the
    scorepanel), each side's earlier innings, and the `cr` block the template draws."""
    if not cd:
        return
    for side in ("a", "b"):
        t = (cd["teams"] or {}).get(str(card[side].get("id")))
        if not t or not t["inns"]:
            continue
        last = t["inns"][-1]
        if card["state"] != "pre":
            card[side]["score"] = last["score"]
            card[side]["sub"] = f"{last['ov']} ov" if last["ov"] else ""
        card[side]["prev"] = " & ".join(i["score"] for i in t["inns"][:-1])
        card[side]["bat"] = str(card[side].get("id")) == cd.get("batting")
    st = cd.get("status") or ""
    m = re.match(r"Day (\d+)\s+Session (\d+)", st)
    cr = dict(interval=cd.get("interval") or "", overs=cd.get("overs") or [], crease=cd.get("crease") or [],
              attack=cd.get("attack") or [], partnership=cd.get("partnership") or "", last_wkt=cd.get("last_wkt") or "",
              situation=" · ".join(cd.get("situation") or []), kind=cd.get("kind"),
              day=m.group(1) if m else "", session=m.group(2) if m else "",
              resume=cd.get("resume") or "", forecast=cd.get("forecast") or "", sess=cd.get("session") or {},
              tops=cd.get("tops") or {}, city=cd.get("city") or "",
              inns=ordinal(cd["period"]) if cd.get("period") else "")
    if cr["interval"] == "Innings break" and not cr["crease"]:   # nobody in yet: best of the innings just done
        cr["crease"], cr["attack"] = cr["tops"].get("bat") or [], cr["tops"].get("bowl") or []
        cr["tops_shown"] = True
    sess = cr["sess"]
    cr["sess_name"] = SESSION_NAMES.get(sess.get("session"), f"Session {sess.get('session')}") if sess else ""
    fc = cd.get("forecast") or {}
    cr["forecast"] = fc.get("text", "") if isinstance(fc, dict) else fc
    sit = cd.get("situation") or []
    cr["sit_main"], cr["sit_more"] = (sit[0] if sit else ""), " · ".join(sit[1:])
    cr["bars"], cr["bars_top"] = manhattan(cr["overs"]), chart_top(cr["overs"])
    cr["overs"] = cr["overs"][:1]   # the over in progress (or just finished)
    cr["break_line"] = cd.get("break_line") or ""
    cr["bowling"] = cd.get("bowling") or []
    cr["not_out"] = ", ".join(f"{x['name']} {x['r']}* ({x['b']})" for x in (cd.get("crease") or []))
    cr["wx"] = "rain" if isinstance(fc, dict) and fc.get("rain", 0) >= 30 else "sun"
    card["cr"] = cr
    card["cricket"] = True
