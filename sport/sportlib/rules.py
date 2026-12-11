"""Pure rules: stats band, result points, live-score guard, card expiry / sin-bin."""
from .common import *  # noqa: F401,F403
from .common import _surname, _kind, _minute, _E  # noqa: F401  (underscore names skip import *)


STAT_ROWS = [  # (label, key, kind) kind: pct = 0..1 share, n = count
    ("Possession", "possession", "pct"), ("Territory", "territory", "pct"), ("Metres", "metres", "n"),
    ("Line breaks", "cleanBreaks", "n"), ("Tackles", "tackles", "n"), ("Penalties", "penaltiesConceded", "n"),
]


SOCCER_STAT_ROWS = [
    ("Possession", "possessionPct", "pct100"), ("Shots", "totalShots", "n"), ("On target", "shotsOnTarget", "n"),
    ("Corners", "wonCorners", "n"), ("Fouls", "foulsCommitted", "n"), ("Saves", "saves", "n"),
]


def stats_band(sa, sb, rows_def=None):
    """Two teams' stat dicts -> rows for the two-sided bars (a share drives the bar split)."""
    rows = []
    for label, key, kind in rows_def or STAT_ROWS:
        a, b = sa.get(key), sb.get(key)
        if a is None or b is None:
            continue
        try:
            a, b = float(a), float(b)
        except (TypeError, ValueError):
            continue
        tot = a + b
        share = int(round(100 * a / tot)) if tot else 50
        if kind == "pct" and (a > 1 or b > 1):
            kind = "pct100"
        fmt = ((lambda v: f"{round(v * 100)}%") if kind == "pct" else (lambda v: f"{round(v)}%") if kind == "pct100"
               else (lambda v: f"{int(round(v))}"))
        rows.append(dict(label=label, a=fmt(a), b=fmt(b), share=share))
    return rows


def rugby_impact(card, tries, tables):
    """'Leinster 5 pts (win + try bonus) · Pool 1: 1st on 10 pts' for each followed side."""
    out = []
    try:
        sa, sb = int(card["a"]["score"]), int(card["b"]["score"])
    except (TypeError, ValueError):
        return out
    for me, them, myscore, their in (("a", "b", sa, sb), ("b", "a", sb, sa)):
        t = card[me]
        if not t.get("mine"):
            continue
        if card["sport"] in ("soccer", "rugby-league"):  # football 3/1/0, NRL 2/1/0, no bonus points
            win = 3 if card["sport"] == "soccer" else 2
            pts = win if myscore > their else 1 if myscore == their else 0
            line = f"{t['name']} {pts} pt{'s' if pts != 1 else ''}"
            tb = tables.get(str(t.get("id")))
            if tb and tb.get("rank"):
                line += f" · {tb['group'] or card['comp']}: {ordinal(tb['rank'])} on {tb['pts']} pts"
            out.append(line)
            continue
        base = 4 if myscore > their else 2 if myscore == their else 0
        why = ["win" if base == 4 else "draw" if base == 2 else "loss"]
        pts = base
        if tries.get(me, 0) >= 4:
            pts += 1
            why.append("try bonus")
        if myscore < their and their - myscore <= 7:
            pts += 1
            why.append("losing bonus")
        line = f"{t['name']} {pts} pt{'s' if pts != 1 else ''} ({' + '.join(why)})"
        tb = tables.get(str(t.get("id")))
        if tb and tb.get("rank"):
            line += f" · {tb['group'] or 'Table'}: {ordinal(tb['rank'])} on {tb['pts']} pts"
        out.append(line)
    return out


def card_state(card_list, sport, state, ht, now_min):
    """-> (bin, cards). bin: players off the field now (rugby yellows for 10 min, any red).
    cards: the card rows still worth showing. Rugby: reds, and yellows whose 10 minutes aren't up
    (none at full time). Football: all cards stay up (a booking matters all match). Either way a
    yellow later upgraded to red shows as the red only."""
    rugby = sport != "soccer"
    reds = {c["name"] for c in card_list if c["k"] == "rc"}
    bin_ = [dict(k="rc", name=c["name"], back="") for c in card_list if c["k"] == "rc"]
    for c in card_list:
        if (c["k"] == "yc" and c["name"] not in reds and rugby and state == "in" and not ht
                and c["m"] is not None and now_min is not None and now_min < c["m"] + 10):
            bin_.append(dict(k="yc", name=c["name"], back=f"{c['m'] + 10}'"))
    keep = []
    for c in card_list:
        if c["k"] == "yc":
            if c["name"] in reds:
                continue
            if rugby and (state == "post" or (c["m"] is not None and now_min is not None and now_min >= c["m"] + 10)):
                continue
        keep.append(c)
    cards = [dict(k=c["k"], name=c["name"], n=1,
                  mins=f"{c['m']}'" + (f" · back {c['m'] + 10}'" if rugby and c["k"] == "yc" and c["m"] is not None else ""))
             for c in keep]
    return bin_, cards


def guard_scores(state, focus_card, authoritative, now_ts):
    """Never let a live score go down because of a stale feed. A drop is accepted when the official
    source (EPCR) reports it, or when it persists for 4 minutes (e.g. a try chalked off by the TMO)."""
    if focus_card["sport"] == "cricket" or focus_card["state"] == "pre":
        return
    hs = state.setdefault("hiscore", {})
    for k in [k for k in hs if k != focus_card["id"]]:
        del hs[k]
    rec = hs.setdefault(focus_card["id"], {})
    for side in ("a", "b"):
        cur = str(focus_card[side].get("score") or "")
        if not cur.isdigit():
            continue
        prev = rec.get(side)
        if authoritative or not prev or int(cur) >= prev["s"]:
            rec[side] = dict(s=int(cur))
        else:
            since = prev.setdefault("low_since", now_ts)
            if now_ts - since >= 240:
                rec[side] = dict(s=int(cur))
                log(f"score drop accepted {focus_card['id']} {side}: {prev['s']} -> {cur}")
            else:
                focus_card[side]["score"] = str(prev["s"])
