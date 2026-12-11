"""Faster official feeds: EPCR (Champions/Challenge Cup), nrl.com (NRL), World Rugby (URC, Tests)."""
import datetime as dt
import json
import os
import re
from .common import *  # noqa: F401,F403
from .espn import *  # noqa: F401,F403
from .common import _surname, _kind, _minute, _E  # noqa: F401  (underscore names skip import *)


# ---- NRL: nrl.com match centre JSON (public, no key) -------------------------------------------
NRL_SITE = "https://www.nrl.com"
NRL_FORMATION = [[8, 9, 10], [11, 13, 12], [7, 6], [5, 4, 3, 2], [1]]
NRL_STAT_ROWS = [("Possession", "Possession %", "pct100"), ("Run metres", "All Run Metres", "n"),
                 ("Line breaks", "Line Breaks", "n"), ("Tackles", "Tackles Made", "n"),
                 ("Errors", "Errors", "n"), ("Penalties", "Penalties Conceded", "n")]


def nrl_badge(key):
    return f"{NRL_SITE}/.theme/{key}/badge-basic24-mono.svg" if key else ""


def nrl_detail(e):
    if e["sport"] != "rugby-league":
        return None
    try:
        rnd = os.environ.get("NRL_ROUND")  # testing: a past round
        url = f"{NRL_SITE}/draw/data?competition=111&season={e['start'].year}" + (f"&round={rnd}" if rnd else "")
        draw = fetch(url, 600)
        mine = [t["name"].lower() for t in e["teams"] if t["mine"]]
        fx = None
        for x in (draw or {}).get("fixtures") or []:
            ko = ((x.get("clock") or {}).get("kickOffTimeLong")) or ""
            names = ((x.get("homeTeam") or {}).get("nickName", "") + " " + (x.get("awayTeam") or {}).get("nickName", "")).lower()
            if ko and abs(parse_time(ko) - e["start"]) < dt.timedelta(hours=2) and any(n in names for n in mine):
                fx = x
                break
        if not fx:
            return None
        m = fetch(NRL_SITE + fx["matchCentreUrl"] + "data", 45 if e["state"] == "in" else 900)
    except Exception as ex:
        log(f"nrl failed {e['id']}: {ex}")
        return None
    if not m:
        return None
    espn = {("home" if t["home"] else "away"): t["id"] for t in e["teams"]}
    out, scores, players, logos = {}, {}, {}, {}
    for side, key in (("home", "homeTeam"), ("away", "awayTeam")):
        t = m.get(key) or {}
        tid = espn.get(side)
        byn, bench = {}, []
        for pl in t.get("players") or []:
            n = pl.get("number") or 0
            item = dict(n=n, name=pl.get("lastName") or "?", c=pl.get("playerId") == t.get("captainPlayerId"),
                        on=False, off=False)
            players[pl.get("playerId")] = (tid, item)
            if 1 <= n <= 13:
                byn[n] = item
            elif 14 <= n <= 17:
                bench.append(item)
        rows = [[byn.get(n, dict(n=n, name="", c=False, on=False, off=False)) for n in row] for row in NRL_FORMATION]
        out[tid] = dict(rows=rows, bench=sorted(bench, key=lambda x: x["n"]), has_xv=bool(byn), sep=2,
                        subs_on=[], subs_off=[], scores=[], cards=[], card_list=[], st={})
        scores[tid] = str(t.get("score") if t.get("score") is not None else "")
        logos[tid] = nrl_badge((t.get("theme") or {}).get("key"))
    groups = {}
    for x in m.get("timeline") or []:
        typ, title = x.get("type") or "", (x.get("title") or "").lower()
        mn = (x.get("gameSeconds") or 0) // 60
        label = f"{mn}'"
        tid, item = players.get(x.get("playerId"), (None, None))
        if typ == "Interchange":
            off = players.get(x.get("offPlayerId"), (None, None))[1]
            if item and tid in out and "hia cleared" not in title:
                item["on"] = True
                out[tid]["subs_on"].append(f"{item['name']} {label}")
                if off:
                    off["off"] = True
                    out[tid]["subs_off"].append(f"{off['name']} {label}")
            continue
        k = ("try" if typ == "Try" else "con" if "conversion-made" in title else "pen" if "penalty shot-made" in title
             else "drop" if "field goal" in title and "made" in title else "yc" if typ == "SinBin" else "rc" if typ == "SendOff" else "")
        if not k or tid not in out:
            continue
        name = item["name"] if item else "?"
        if k in ("yc", "rc"):
            out[tid]["card_list"].append(dict(k=k, name=name, m=mn))
        g = groups.setdefault((tid, k, name), dict(k=k, name=name, mins=[], first=mn))
        g["mins"].append(label)
    for (tid, k, _), g in sorted(groups.items(), key=lambda kv: (kv[1]["first"], kv[1]["k"])):
        out[tid]["cards" if k in ("yc", "rc") else "scores"].append(
            dict(k=k, name=g["name"], mins=", ".join(g["mins"]), n=len(g["mins"])))
    for grp in (m.get("stats") or {}).get("groups") or []:
        for st in grp.get("stats") or []:
            for side, tid in espn.items():
                v = (st.get(f"{side}Value") or {}).get("value")
                if tid in out and v is not None:
                    out[tid]["st"][st.get("title")] = v
    state = (m.get("matchState") or "").lower()
    return dict(teams=out, latest=(m.get("gameSeconds") or 0) // 60, scores=scores, ht=state in ("halftime", "half time"),
                source="nrl", stat_rows=NRL_STAT_ROWS, logos=logos)


# ---- World Rugby (pulselive): URC and Tests. Public, no key; freshness during live URC/Tests is
# unproven (it lagged badly for a Champions Cup match), so it is only used when it is not behind ESPN.
WR_API = "https://api.wr-rims-prod.pulselive.com/rugby/v3"
WR_COMPS = {"URC": "URC", "Six Nations": "Six Nations", "Nations Championship": "", "International": "", "Test": ""}
WR_STAT_ROWS = [("Possession", "Possession", "pct"), ("Territory", "Territory", "pct"), ("Metres", "Metres", "n"),
                ("Line breaks", "CleanBreaks", "n"), ("Tackles", "Tackles", "n"), ("Penalties", "PenaltiesConceded", "n")]


def wr_detail(e):
    if e["sport"] != "rugby":
        return None
    want = next((v for k, v in WR_COMPS.items() if k.lower() in e["comp"].lower()), None)
    if want is None:
        return None
    try:
        a = (e["start"] - dt.timedelta(days=1)).date()
        b = (e["start"] + dt.timedelta(days=1)).date()
        lst = fetch(f"{WR_API}/match?startDate={a}&endDate={b}&pageSize=100&page=0", 1800)
        mine = [t["name"].lower() for t in e["teams"] if t["mine"]]
        hit = None
        for m in (lst or {}).get("content") or []:
            label = " ".join(ev.get("label") or "" for ev in m.get("events") or [])
            if "women" in label.lower() or "celtic challenge" in label.lower() or "sevens" in label.lower():
                continue
            if want and want.lower() not in label.lower():
                continue
            names = " ".join(t.get("name") or "" for t in m.get("teams") or []).lower()
            when = dt.datetime.fromtimestamp(((m.get("time") or {}).get("millis") or 0) / 1000, UTC)
            if abs(when - e["start"]) < dt.timedelta(hours=2) and any(n in names for n in mine):
                hit = m
                break
        if not hit:
            return None
        mid = hit["matchId"]
        ttl = 45 if e["state"] == "in" else 900
        m = fetch(f"{WR_API}/match/{mid}", ttl)
        su = fetch(f"{WR_API}/match/{mid}/summary", 3600 if e["state"] != "post" else 900)
        tl = fetch(f"{WR_API}/match/{mid}/timeline", ttl)
        stt = fetch(f"{WR_API}/match/{mid}/stats", ttl)
    except Exception as ex:
        log(f"world rugby failed {e['id']}: {ex}")
        return None
    if not m:
        return None
    # team index (0/1) -> ESPN team id: our team by name, the other one is the opponent
    wr_names = [(t.get("name") or "").lower() for t in m.get("teams") or []]
    idx = {}
    for i, n in enumerate(wr_names):
        for t in e["teams"]:
            if t["name"].lower() in n or n in t["name"].lower():
                idx[i] = t["id"]
    if len(idx) < 2:
        mine_i = next((i for i in idx), None)
        other = next((t["id"] for t in e["teams"] if t["id"] not in idx.values()), None)
        if mine_i is None or other is None:
            return None
        idx[1 - mine_i] = other
    out, players, scores = {}, {}, {}
    for i, t in enumerate((su or {}).get("teams") or []):
        tid = idx.get(i)
        tl_ = t.get("teamList") or {}
        caps = set(tl_.get("captainIds") or []) | set(tl_.get("captainAltIds") or [])
        xv, bench = {}, []
        for x in tl_.get("list") or []:
            pl = x.get("player") or {}
            try:
                n = int(x.get("number") or 0)
            except ValueError:
                n = 0
            nm = ((pl.get("name") or {}).get("last") or {}).get("known") or "?"
            item = dict(n=n, name=nm, c=pl.get("id") in caps or pl.get("altId") in caps, on=False, off=False)
            for pid in (pl.get("id"), pl.get("altId")):
                if pid:
                    players[str(pid)] = (tid, item)
            if 1 <= n <= 15:
                xv[n] = item
            elif n > 15:
                bench.append(item)
        rows = [[xv.get(n, dict(n=n, name="", c=False, on=False, off=False)) for n in row] for row in FORMATION]
        out[tid] = dict(rows=rows, bench=sorted(bench, key=lambda y: y["n"]), has_xv=bool(xv), subs_on=[], subs_off=[],
                        scores=[], cards=[], card_list=[], st={})
    for i, sc in enumerate(m.get("scores") or []):
        if idx.get(i):
            scores[idx[i]] = str(sc)
    groups = {}
    for x in (tl or {}).get("timeline") or []:
        lab = (x.get("typeLabel") or "").lower()
        tid = idx.get(x.get("teamIndex"))
        secs = ((x.get("time") or {}).get("secs")) or 0
        mn = secs // 60 + (1 if secs % 60 else 0)
        label = f"{mn}'"
        _, item = players.get(str(x.get("playerAltId")), players.get(str(x.get("playerId")), (None, None)))
        if lab.startswith("replacement"):
            if item and tid in out:
                off = lab.endswith("off")
                item["off" if off else "on"] = True
                out[tid]["subs_off" if off else "subs_on"].append(f"{item['name']} {label}")
            continue
        k = _kind(lab)
        if not k or tid not in out:
            continue
        name = "Penalty try" if k == "ptry" else (item["name"] if item else "?")
        if k in ("yc", "rc"):
            out[tid]["card_list"].append(dict(k=k, name=name, m=mn))
        g = groups.setdefault((tid, k, name), dict(k=k, name=name, mins=[], first=mn))
        g["mins"].append(label)
    for (tid, k, _), g in sorted(groups.items(), key=lambda kv: (kv[1]["first"], kv[1]["k"])):
        out[tid]["cards" if k in ("yc", "rc") else "scores"].append(
            dict(k=k, name=g["name"], mins=", ".join(g["mins"]), n=len(g["mins"])))
    for i, ts in enumerate((stt or {}).get("teamStats") or []):
        if idx.get(i) in out:
            out[idx[i]]["st"] = ts.get("stats") or {}
    status = (m.get("status") or "").upper()
    clock = ((m.get("clock") or {}).get("secs") or 0) // 60
    return dict(teams=out, latest=clock or None, scores=scores, ht="HT" in status, source="worldrugby",
                stat_rows=WR_STAT_ROWS, trusted=False)


# ---- EPCR (Champions Cup / Challenge Cup): the official match page, ~20 s behind live ----------
# The pages embed their data as Nuxt "devalue" JSON in <script id="__NUXT_DATA__">. Undocumented, so
# everything here is best-effort: any failure returns None and the caller falls back to ESPN.
EPCR = "https://www.epcrugby.com/"
EPCR_COMPS = {"Champions Cup": "champions-cup", "Challenge Cup": "challenge-cup"}


def nuxt_data(html):
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    arr = json.loads(m.group(1))
    wrappers = {"Reactive", "ShallowReactive", "Ref", "ShallowRef", "EmptyRef", "EmptyShallowRef"}
    memo = {}

    def h(i):
        if not isinstance(i, int) or isinstance(i, bool):
            return i
        if i < 0:
            return None
        if i in memo:
            return memo[i]
        v = arr[i]
        if isinstance(v, list):
            if v and isinstance(v[0], str) and v[0] in wrappers:
                out = h(v[1]) if len(v) > 1 else None
            elif v and isinstance(v[0], str) and v[0] == "Date":
                out = v[1]
            else:
                out = []
                memo[i] = out
                out.extend(h(x) for x in v)
                return out
        elif isinstance(v, dict):
            out = {}
            memo[i] = out
            for k, x in v.items():
                out[k] = h(x)
            return out
        else:
            out = v
        memo[i] = out
        return out
    return h(0).get("data") or {}


def epcr_detail(e):
    slug = EPCR_COMPS.get(e["comp"])
    if not slug:
        return None
    try:
        fx = nuxt_data(fetch_html(f"{EPCR}{slug}/matches", 6 * 3600)).get(f"fixtures-and-results-{slug}") or []
        mine = [t["name"].lower() for t in e["teams"] if t["mine"]]
        mid = None
        for m in fx:
            when = parse_time(m["date"])
            names = (m["homeTeam"]["name"] + " " + m["awayTeam"]["name"]).lower()
            if abs(when - e["start"]) < dt.timedelta(hours=2) and any(n in names for n in mine):
                mid = m["id"]
                break
        if not mid:
            return None
        m = nuxt_data(fetch_html(f"{EPCR}{slug}/matches/{mid}", 45 if e["state"] == "in" else 900))[f"match-{mid}"]["data"]
    except Exception as ex:
        log(f"epcr failed {e['id']}: {ex}")
        return None
    # ESPN team id for EPCR home/away
    espn = {("home" if t["home"] else "away"): t["id"] for t in e["teams"]}
    players, out, scores = {}, {}, {}
    for side, key in (("home", "homeTeam"), ("away", "awayTeam")):
        t = m.get(key) or {}
        tid = espn.get(side)
        xv, bench = {}, []
        for pl in t.get("players") or []:
            n = pl.get("positionId") or 0
            item = dict(n=n, name=pl.get("lastName") or _surname(pl.get("name")), c=bool(pl.get("captain")), on=False, off=False)
            players[pl.get("id")] = (tid, item)
            if 1 <= n <= 15:
                xv[n] = item
            elif n > 15:
                bench.append(item)
        bench.sort(key=lambda x: x["n"])
        rows = [[xv.get(n, dict(n=n, name="", c=False, on=False, off=False)) for n in row] for row in FORMATION]
        out[tid] = dict(rows=rows, bench=bench, has_xv=bool(xv), subs_on=[], subs_off=[], scores=[], cards=[], card_list=[],
                        st=t.get("stats") or {})
        if t.get("score") is not None:
            scores[tid] = str(t["score"])
    groups, latest, types = {}, None, []
    for x in m.get("events") or []:
        typ = (x.get("type") or "").lower()
        types.append(typ)
        if typ.startswith("missed"):
            continue
        tid, item = players.get(x.get("playerId"), (None, None))
        mn = x.get("minute")
        label = f"{x.get('optaMinute') or mn}'"
        if mn is not None and typ not in ("first half end", "second half end"):
            latest = mn if latest is None else max(latest, mn)
        if "sub" in typ or "replacement" in typ:
            if item and tid in out:
                off = "off" in typ
                item["off" if off else "on"] = True
                out[tid]["subs_off" if off else "subs_on"].append(f"{item['name']} {label}")
            continue
        k = _kind(typ)
        if not k or tid not in out:
            if k == "ptry":  # penalty tries have no player
                tid = str(x.get("teamId")) and espn.get("home" if x.get("teamId") == (m.get("homeTeam") or {}).get("id") else "away")
            if not k or tid not in out:
                continue
        name = "Penalty try" if k == "ptry" else (item["name"] if item else "?")
        if k in ("yc", "rc"):
            out[tid]["card_list"].append(dict(k=k, name=name, m=mn))
        g = groups.setdefault((tid, k, name), dict(k=k, name=name, mins=[], first=mn or 0))
        g["mins"].append(label)
    for (tid, k, _), g in sorted(groups.items(), key=lambda kv: (kv[1]["first"], kv[1]["k"])):
        out[tid]["cards" if k in ("yc", "rc") else "scores"].append(
            dict(k=k, name=g["name"], mins=", ".join(g["mins"]), n=len(g["mins"])))
    last = types[-1] if types else ""
    ht = last == "first half end" or (m.get("status") or "").lower() in ("half time", "halftime")
    clock = m.get("minute") if m.get("minute") is not None else latest
    if m.get("timerRunning") and m.get("timerTimestamp") and m.get("minute") is not None:
        try:  # the clock was minute:second at timerTimestamp and is still running
            run = (dt.datetime.now(UTC) - parse_time(m["timerTimestamp"])).total_seconds()
            clock = int((m["minute"] * 60 + (m.get("second") or 0) + max(0, run)) // 60)
        except Exception:
            pass
    return dict(teams=out, latest=clock, scores=scores, ht=ht, source="epcr")
