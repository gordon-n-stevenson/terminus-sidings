#!/usr/bin/env python3
"""Sport screen + match-day takeover for the TRMNL panel (Terminus).

Runs from cron every minute (most minutes it exits at once unless a match is on). Each run:
  1. pulls fixtures/results/standings from ESPN's public site API (cached on disk),
  2. builds the data for the "Sport" static extension in Terminus,
  3. pushes it to Terminus and re-renders the screen only when the content changed,
  4. decides whether one of the followed teams is playing and, if so, switches the
     panel to the "Match day" playlist (never during commute modes or the sleep window);
     when the match is over it hands back to scripts/mode.sh auto.

Usage:  sport.py            normal cron run
        sport.py --dry      build + print the data, touch nothing in Terminus
        sport.py --force    push + re-render even if nothing changed
Stdlib only (the host has no python venv).
"""
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sportlib.common import *  # noqa: F401,F403
from sportlib.common import _surname, _kind, _minute, _E  # noqa: F401
from sportlib.logos import *  # noqa: F401,F403
from sportlib.espn import *  # noqa: F401,F403
from sportlib.espn import _soccer_line  # noqa: F401
from sportlib.sources import *  # noqa: F401,F403
from sportlib.rules import *  # noqa: F401,F403
from sportlib.cricket import cricket_detail, apply_cricket  # noqa: F401


def main():
    dry = "--dry" in sys.argv
    force = "--force" in sys.argv
    now_utc = dt.datetime.now(UTC)
    now = now_utc.astimezone(SYD)
    today = now.date()
    state = load_json(STATE_FILE, {})
    # Cron runs every minute. Outside match time only every 5th minute does real work.
    if not (dry or force or "--body" in sys.argv) and now.minute % 5:
        nxt = state.get("next_start") or 0
        hot = (state.get("last_mode") or [None])[0] == "match" or 0 <= nxt - time.time() <= HOT_BEFORE
        if not hot:
            return
    if os.path.isdir(CACHE_DIR):  # drop cache files nobody has refreshed for 3 weeks
        for fn in os.listdir(CACHE_DIR):
            fp = os.path.join(CACHE_DIR, fn)
            if time.time() - os.path.getmtime(fp) > 21 * 86400:
                os.remove(fp)
    conf = SPORT_CONF

    events = {}

    def add(evs):
        for e in evs:
            events[e["id"]] = e

    # 1. scorepanels: everything on around now, all leagues. Also discovers cricket series.
    series = state.get("series", {})
    for sp in SCOREPANELS:
        d = fetch(f"{SITE}{sp}/scorepanel", 300)
        for blk in (d or {}).get("scores", []) or []:
            lg = (blk.get("leagues") or [{}])[0]
            name = re.sub(r"\s+\d{4}(/\d{2})?$", "", lg.get("name") or lg.get("abbreviation") or "")
            evs = events_from(sp, blk, name, lg.get("slug") or lg.get("id") or "")
            add(evs)
            if sp == "cricket" and any(e["mine"] for e in evs):
                lid = str(lg.get("id") or lg.get("slug"))
                series[lid] = dict(name=name, seen=today.isoformat())
    # forget series not seen for 3 weeks
    series = {k: v for k, v in series.items()
              if (today - dt.date.fromisoformat(v["seen"])).days <= 21}
    state["series"] = series

    # 2. month scoreboards for leagues near their season window (prev, this, next month)
    pages = []
    for L in LEAGUES:
        if not in_window(L, today, slack=35):
            continue
        for y, m, k in months_around(now):
            ttl = 300 if k == 0 else 6 * 3600
            add(events_from(L["sport"], fetch(f"{SITE}{L['sport']}/{L['lg']}/scoreboard?dates={y}{m:02d}", ttl),
                            L.get("short") or L["name"], L["lg"]))
        if in_window(L, today):
            st = standings(L)
            if st and st["rows"]:
                pages.append(dict(kind="table", key=L["key"], title=L["name"], short=L.get("short") or L["name"],
                                  sport=L["sport"], low=bool(L.get("low")), group=st["group"],
                                  season=st["season"], rows=trim_rows(st["rows"]),
                                  cols=(["P", "W", "D", "L", "GD", "Pts"] if L["sport"] == "soccer" else
                                        ["P", "W", "L", "NR", "", "Pts"] if L["sport"] == "cricket" else
                                        ["P", "W", "D", "L", "PD", "Pts"])))
    for F in FIXTURE_FEEDS:
        for y, m, k in months_around(now, back=0, fwd=1):
            ttl = 900 if k == 0 else 12 * 3600
            evs = events_from(F["sport"], fetch(f"{SITE}{F['sport']}/{F['lg']}/scoreboard?dates={y}{m:02d}", ttl),
                              F["short"])
            add([e for e in evs if e["mine"]])

    # 3. cricket series pages (Australia / England tours)
    for lid, s in series.items():
        evs = []
        for y, m, k in months_around(now, back=1, fwd=1):
            ttl = 300 if k == 0 else 6 * 3600
            evs += events_from("cricket", fetch(f"{SITE}cricket/{lid}/scoreboard?dates={y}{m:02d}", ttl), s["name"], lid)
        add(evs)
        evs = sorted({e["id"]: e for e in evs if e["mine"]}.values(), key=lambda e: e["start"])
        if not evs:
            continue
        tally = {}
        for e in evs:
            if e["state"] != "post" or not e["fmt"] or e["label"].lower().startswith("tour"):
                continue
            w = next((t["name"] for t in e["teams"] if t["winner"]), None)
            f = tally.setdefault(e["fmt"], {})
            if w:
                f[w] = f.get(w, 0) + 1
        names = []
        for e in evs:
            for t in e["teams"]:
                if t["name"] not in names and not e["label"].lower().startswith("tour"):
                    names.append(t["name"])
        names = names[:2]
        tallies = [dict(fmt=f, a=v.get(names[0], 0) if names else 0,
                        b=v.get(names[1], 0) if len(names) > 1 else 0) for f, v in tally.items()]
        matches = [card(e, now) for e in evs if not e["label"].lower().startswith("tour")][-7:]
        pages.append(dict(kind="series", key=f"cri{lid}", title=s["name"], short="Cricket", sport="cricket",
                          low=False, names=names, tallies=tallies, matches=matches))

    if os.environ.get("SPORT_FAKE_LIVE"):  # testing only: pretend the next main fixture is live
        nxt = sorted((e for e in events.values() if e["mine"] and not e["low"] and e["state"] == "pre"),
                     key=lambda e: e["start"])
        if nxt:
            nxt[0].update(state="in", start=now_utc - dt.timedelta(minutes=20), detail="TEST")

    # 4. our teams: next fixtures + recent results
    mine = sorted((e for e in events.values() if e["mine"]), key=lambda e: e["start"])
    upcoming = [e for e in mine if e["state"] == "pre" and e["start"] > now_utc - dt.timedelta(hours=1)]
    def is_live(e):
        if e["state"] != "in":
            return False
        kind = cricket_kind(e) if e["sport"] == "cricket" else ""
        if kind == "t20":
            return now_utc - e["start"] < T20_MAX
        if kind == "multi":  # multi-day: live unless at stumps
            if "stumps" in (e["detail"] + " " + e["summary"]).lower():
                return False
            # ESPN keeps saying "Live" overnight between days, so only count the daily
            # playing window: play starts at the same time each day and lasts ~8h.
            return (now_utc - e["start"]) % dt.timedelta(days=1) < MULTIDAY_PLAY
        return now_utc - e["start"] < MAX_LIVE.get(e["sport"], dt.timedelta(hours=4))
    live = [e for e in mine if is_live(e)]
    paused = [e for e in mine if e["state"] == "in" and e not in live and e["sport"] == "cricket"
              and cricket_kind(e) == "multi"]
    recent = [e for e in mine if e["state"] == "post" and now_utc - e["start"] < dt.timedelta(days=10)]
    recent.sort(key=lambda e: e["start"], reverse=True)

    # remember when each followed match was first seen finished (to keep the final up a while)
    fin = state.get("finished", {})
    for e in recent:
        fin.setdefault(e["id"], now_utc.isoformat())
    fin = {k: v for k, v in fin.items() if now_utc - dt.datetime.fromisoformat(v) < dt.timedelta(days=12)}
    state["finished"] = fin
    live_ids = {e["id"] for e in live}
    seen_live = {i for i in set(state.get("seen_live", [])) | live_ids if i in fin or i in live_ids}
    state["seen_live"] = sorted(seen_live)[-50:]

    # 5. match-day focus
    def focus_pick(main_only):
        pool = [e for e in mine if (not e["low"]) or not main_only]
        # most recently started first: a rugby/football match beats an all-day Test
        lv = sorted((e for e in pool if e in live), key=lambda e: e["start"], reverse=True)
        if lv:
            return lv[0], "live"
        soon = [e for e in pool if e["state"] == "pre" and dt.timedelta(0) <= e["start"] - now_utc <= PRE_MATCH]
        if soon:
            return soon[0], "soon"
        just = [e for e in pool if e["state"] == "post" and e["id"] in seen_live and e["id"] in fin
                and now_utc - dt.datetime.fromisoformat(fin[e["id"]]) < POST_MATCH]
        if just:
            return just[0], "final"
        return None, None

    focus, why = focus_pick(main_only=True)
    if not focus:
        focus, why = focus_pick(main_only=False)
    if dry and os.environ.get("SPORT_FOCUS") in events:  # testing: show any event as the match screen
        focus, why = events[os.environ["SPORT_FOCUS"]], "test"

    # overnight results: followed matches that started between 9pm and 6am, shown 05:45-10:00
    overnight = []
    if dt.time(5, 45) <= now.time() < dt.time(10, 0):
        start_win = dt.datetime.combine(today - dt.timedelta(days=1), dt.time(21, 0), SYD)
        end_win = dt.datetime.combine(today, dt.time(6, 0), SYD)
        overnight = [e for e in recent if start_win <= e["start"].astimezone(SYD) <= end_win]

    mode = "table"
    if focus:
        mode = "match"
    elif overnight:
        mode = "overnight"

    # 6. rotate the table page hourly
    pages.sort(key=lambda p: p["low"])  # main leagues before SPFL
    page = None
    if pages:
        page = pages[(int(now_utc.timestamp()) // 3600) % len(pages)]
        want_key = os.environ.get("SPORT_PAGE")  # testing: force a page, e.g. SPORT_PAGE=nrl
        page = next((p for p in pages if p["key"].startswith(want_key)), page) if want_key else page

    def paused_card(e):
        c = card(e, now)
        day_no = (now_utc - e["start"]).days + 1
        nxt = e["start"] + dt.timedelta(days=day_no)
        c["day"], c["time"] = fmt_when(nxt, now)
        when = f"from {c['time']}" if c["day"] == "Today" else f"{c['day']} {c['time']}"
        c.update(paused=True, detail=f"Day {day_no + 1} · {when}")
        return c

    focus_card = card(focus, now) if focus else None
    if focus_card and focus["sport"] == "cricket" and cricket_kind(focus) == "multi" and why == "live":
        focus_card["detail"] = f"Day {(now_utc - focus['start']).days + 1}"
    if focus_card and focus["sport"] == "cricket":
        apply_cricket(focus_card, cricket_detail(focus), why)
    elif focus_card:
        rd = epcr_detail(focus) if focus["sport"] == "rugby" else nrl_detail(focus) if focus["sport"] == "rugby-league" else None
        if not rd and focus["sport"] == "rugby":
            wr = wr_detail(focus)
            if wr:
                def total(sc):
                    return sum(int(v) for v in sc if str(v).isdigit())
                espn_total = total(t["score"] for t in focus["teams"])
                if total(wr["scores"].values()) >= espn_total:
                    rd = wr
                else:
                    log(f"world rugby behind ESPN for {focus['id']}; using ESPN")
        authoritative = bool(rd) and rd.get("trusted", True)
        rd = rd or (soccer_detail(focus) if focus["sport"] == "soccer" else rugby_detail(focus))
        if rd:
            ft = rd["teams"]
            for side in ("a", "b"):
                tid = str(focus_card[side].get("id"))
                focus_card[side]["r"] = ft.get(tid)
                if (rd.get("logos") or {}).get(tid):
                    focus_card[side]["logo"] = rd["logos"][tid]
                    focus_card[side]["lt"] = "inv"   # nrl.com mono badges are white: invert to black
                sc = rd["scores"].get(tid, "")
                cur = str(focus_card[side]["score"] or "0")
                if focus["state"] != "pre" and sc.isdigit() and (authoritative or not cur.isdigit() or int(sc) > int(cur)):
                    focus_card[side]["score"] = sc  # summary feed is ahead of the scorepanel
            ht = rd.get("ht") or focus["status"] == "STATUS_HALFTIME" or focus["detail"].strip().lower() in ("ht", "half time", "halftime")
            focus_card["ht"] = ht
            focus_card["rugby"] = True
            # ESPN's match clock often lags; use the latest scoring minute if it is later
            cm = re.match(r"\s*(\d+)", focus["detail"] or "")
            if focus["state"] == "in" and not ht and rd["latest"] is not None and (authoritative or not cm or int(cm.group(1)) < rd["latest"]):
                focus_card["detail"] = f"{rd['latest']}'"
            mm = re.match(r"\s*(\d+)", focus_card["detail"] or "")
            now_min = int(mm.group(1)) if mm else rd.get("latest")
            for side in ("a", "b"):
                r = focus_card[side].get("r")
                if not r:
                    continue
                r["bin"], r["cards"] = card_state(r.get("card_list", []), focus["sport"], focus["state"], ht, now_min)
                # subs line: just the latest two on (newest first) and how much of the bench is used
                r["subs_recent"] = list(reversed(r.get("subs_on", [])))[:2]
                r["subs_n"] = len(r.get("subs_on", []))
                r["bench_n"] = len(r.get("bench", [])) or 8
            has_xv = all((focus_card[s].get("r") or {}).get("has_xv") for s in ("a", "b"))
            focus_card["sheet"] = bool(has_xv and (focus["state"] == "pre" or ht))
            if focus_card["sheet"]:  # badge players in the formation with what they've done
                for side in ("a", "b"):
                    r = focus_card[side].get("r") or {}
                    done = {}
                    for ev in r.get("scores", []) + r.get("cards", []):
                        done.setdefault(ev["name"], []).append(dict(k=ev["k"], n=ev["n"]))
                    for x in [x for row in r.get("rows", []) for x in row] + r.get("bench", []):
                        x["ev"] = done.get(x["name"], [])
            focus_card["src"] = rd.get("source", "espn")
            ra, rb = focus_card["a"].get("r") or {}, focus_card["b"].get("r") or {}
            focus_card["stats"] = stats_band(ra.get("st") or {}, rb.get("st") or {}, rd.get("stat_rows"))
            for r in (ra, rb):
                r.pop("st", None)
            ex = espn_extras(focus)
            for side in ("a", "b"):
                focus_card[side]["form"] = (ex.get("form") or {}).get(str(focus_card[side].get("id")), [])
            h = (ex.get("h2h") or [None])[0]
            if h and h["score"]:
                focus_card["h2h"] = f"Last met {h['date'][:7]}: {h['score']}"
            if focus["state"] == "post":
                tries = {side: sum(x["n"] for x in (focus_card[side].get("r") or {}).get("scores", [])
                                   if x["k"] in ("try", "ptry")) for side in ("a", "b")}
                tables = ex.get("tables") or {}
                if not tables:  # fall back to the league tables already loaded for the rotation pages
                    for pg in pages:
                        if pg["kind"] == "table" and pg["sport"] == focus["sport"]:
                            for r in pg["rows"]:
                                if r.get("id"):
                                    tables.setdefault(str(r["id"]), dict(group=pg["short"], rank=r["rank"], pts=r["cols"][-1]))
                focus_card["impact"] = rugby_impact(focus_card, tries, tables)
        guard_scores(state, focus_card, authoritative, time.time())

    body = dict(
        mode=mode,
        why=why or "",
        updated=fmt_time(now), date=f"{now:%a} {now.day} {now:%b}",
        page=page,
        pages=len(pages),
        focus=focus_card,
        others=[card(e, now) for e in live if focus and e["id"] != focus["id"]][:2],
        next=([paused_card(e) for e in paused if not focus or e["id"] != focus["id"]]
              + [card(e, now) for e in diverse(upcoming, focus)])[:5],
        results=[card(e, now) for e in recent][:4],
        overnight=[card(e, now) for e in overnight][:4],
    )
    tones = load_json(TONE_FILE, {})
    mark_logos(body, tones)
    save_json(TONE_FILE, tones)
    sig = hashlib.sha1(json.dumps({k: v for k, v in body.items() if k != "updated"},
                                  sort_keys=True, default=str).encode()).hexdigest()
    push = force or sig != state.get("sig") or (
        mode == "match" and time.time() - state.get("pushed_at", 0) > 600)

    want = "none"
    refresh = 900
    if mode == "match":
        want, refresh = "match", REFRESH.get(focus["sport"], 300)
        cr = focus_card.get("cr") or {}
        if focus["sport"] == "cricket" and focus["state"] == "in":
            # intervals: nothing changes for 20-40 min; limited overs move faster than Tests
            refresh = HALF_TIME_REFRESH if cr.get("interval") else CRICKET_REFRESH.get(cricket_kind(focus), 300)
        elif focus["sport"] != "cricket" and (focus_card.get("ht") or focus["status"] == "STATUS_HALFTIME"):
            refresh = HALF_TIME_REFRESH
        elif focus["state"] == "post":
            refresh = 600   # final score: nothing changes
    elif mode == "overnight" and now.weekday() >= 5 and now.time() < dt.time(9, 30):
        want, refresh = "match", 900   # weekend mornings: results up first

    if "--body" in sys.argv:  # preview: push a hand-made body, no takeover logic
        with open(sys.argv[sys.argv.index("--body") + 1]) as f:
            body = json.load(f)
        push, want, mode, sig = True, "none", "preview", "preview"
    if dry:
        print(json.dumps(body, indent=1, default=str))
        print(f"push={push} want={want} refresh={refresh}")
        return

    if not conf.get("ext_id"):
        log("config.json has no sport.ext_id (see config.example.json)")
        return

    ruby = r'''
require "hanami/boot"
require "json"
ext   = Integer(ENV["S_EXT"]); mpl = Integer(ENV["S_MPL"]); day = Integer(ENV["S_DAY"])  # mpl -1 = no takeover
want  = ENV["S_WANT"]; refresh = Integer(ENV["S_REFRESH"])
er = Hanami.app["repositories.extension"]
dr = Hanami.app["repositories.device"]
if ENV["S_PUSH"] == "1"
  er.update ext, static_body: JSON.parse($stdin.read)
  Terminus::Jobs::Extensions::Screen.new.perform ext, nil, Integer(ENV["S_DEV"])
  puts "OUT pushed"
end
dev = Integer(ENV["S_DEV"]); d = dr.find dev
mins = ->(t) { t ? t.hour * 60 + t.min : nil }
now = Time.now; n = now.hour * 60 + now.min
a = mins.(d.sleep_start_at); b = mins.(d.sleep_stop_at)
asleep = a && b && (a < b ? (n >= a && n < b) : (n >= a || n < b))
if want == "match" && mpl < 0
  puts "OUT takeover off (no sport.match_playlist_id)"
elsif want == "match"
  if asleep
    puts "OUT asleep"
  elsif [day, mpl].include?(d.playlist_id)
    if d.playlist_id != mpl || d.refresh_rate != refresh
      dr.update dev, playlist_id: mpl, refresh_rate: refresh
      puts "OUT takeover refresh=#{refresh}"
    end
  else
    puts "OUT yield playlist=#{d.playlist_id}"
  end
elsif mpl >= 0 && d.playlist_id == mpl
  puts "OUT restore"
end
'''
    env = dict(os.environ, S_EXT=str(conf["ext_id"]), S_MPL=str(conf.get("match_playlist_id") or -1),
               S_DAY=str(conf.get("day_playlist_id") or 1), S_DEV=str(DEVICE_ID), S_WANT=want, S_REFRESH=str(refresh),
               S_PUSH="1" if push else "0")
    cmd = ["docker", "compose", "exec", "-T"]
    for k in ("S_EXT", "S_MPL", "S_DAY", "S_DEV", "S_WANT", "S_REFRESH", "S_PUSH"):
        cmd += ["-e", f"{k}={env[k]}"]
    cmd += ["web", "bundle", "exec", "ruby", "-e", ruby]
    r = subprocess.run(cmd, cwd=TERMINUS, input=json.dumps(body, default=str), text=True,
                       capture_output=True, timeout=180)
    outs = [l[4:] for l in r.stdout.splitlines() if l.startswith("OUT ")]
    if r.returncode != 0:
        log(f"terminus call failed rc={r.returncode}: {r.stderr.strip()[:1500]}")
        return
    if push:
        state["sig"] = sig
        state["pushed_at"] = time.time()
    for o in outs:
        if o == "restore":
            subprocess.run([MODE_SCRIPT, "auto"], capture_output=True, timeout=180)
    prev = state.get("last_mode")
    if outs or prev != [mode, want]:
        f = focus
        what = f" {f['teams'][0]['name']} v {f['teams'][1]['name'] if len(f['teams']) > 1 else '?'} ({why})" if f else ""
        log(f"mode={mode} want={want}{what} -> {', '.join(outs) or 'no change'}")
    state["last_mode"] = [mode, want]
    soon = [e["start"].timestamp() for e in upcoming if not e["low"]]
    state["next_start"] = min(soon) if soon else 0
    save_json(STATE_FILE, state)


def failsafe():
    """If a run crashes, never leave the panel parked on the Match day playlist."""
    try:
        conf = SPORT_CONF
        r = subprocess.run(["docker", "compose", "exec", "-T", "database", "psql", "-U", "terminus", "-d",
                            "terminus", "-At", "-c", f"select playlist_id from device where id={DEVICE_ID};"],
                           cwd=TERMINUS, capture_output=True, text=True, timeout=60)
        if r.stdout.strip() == str(conf.get("match_playlist_id")):
            subprocess.run([MODE_SCRIPT, "auto"], capture_output=True, timeout=180)
            log("failsafe: crashed while on Match day playlist -> scripts/mode.sh auto")
    except Exception as e:
        log(f"failsafe failed: {e}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        log("CRASH " + traceback.format_exc().strip().replace("\n", " | "))
        failsafe()
        sys.exit(1)
