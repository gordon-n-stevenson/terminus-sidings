"""Settings (from config.json), fetching with a disk cache, time helpers."""
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import time
import urllib.request
from zoneinfo import ZoneInfo


UTC = dt.timezone.utc
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(HERE, "cache")
STATE_FILE = os.path.join(HERE, "state.json")
LOG_FILE = os.path.join(HERE, "sport.log")
# All personal settings (teams, leagues, Terminus ids, paths) live in config.json at the repo root.
# It is git-ignored; copy config.example.json to start.
CONF_FILE = os.environ.get("SIDINGS_CONFIG") or os.path.join(os.path.dirname(HERE), "config.json")


def _load_config():
    try:
        with open(CONF_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


CONFIG = _load_config()


def _local_zone():
    """config.json "timezone", else $TZ, else the machine's zone (/etc/timezone or /etc/localtime), else UTC."""
    names = [CONFIG.get("timezone"), os.environ.get("TZ")]
    try:
        with open("/etc/timezone") as f:
            names.append(f.read().strip())
    except OSError:
        pass
    link = os.path.realpath("/etc/localtime")
    if "zoneinfo/" in link:
        names.append(link.split("zoneinfo/", 1)[1])
    for n in names:
        try:
            if n:
                return ZoneInfo(n.lstrip(":"))
        except Exception:
            continue
    return ZoneInfo("UTC")


SYD = _local_zone()  # local time for every displayed time (name kept from the original Sydney-only version)
SPORT_CONF = CONFIG.get("sport") or {}
TERMINUS = os.path.expanduser((CONFIG.get("terminus") or {}).get("dir") or "~/terminus")
DEVICE_ID = int((CONFIG.get("terminus") or {}).get("device_id") or 1)
MODE_SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "mode.sh")
SITE = "https://site.api.espn.com/apis/site/v2/sports/"
STAND = "https://site.api.espn.com/apis/v2/sports/"

# ---- who we follow (config.json "sport.follow") --------------------------------------------
# (sport, ESPN team id) -> short label. "low" teams only take over when no main team plays.
MINE = {(t["sport"], str(t["id"])): t["name"] for t in SPORT_CONF.get("follow", [])}
LOW = {(t["sport"], str(t["id"])) for t in SPORT_CONF.get("follow", []) if t.get("low")}
_E = "https://a.espncdn.com/combiner/i?img=/i/teamlogos/{}&w=160&h=160"
# fallback logos for followed teams (used when a feed carries none, e.g. no fixture yet)
MINE_LOGOS = {(t["sport"], str(t["id"])): t["logo"] for t in SPORT_CONF.get("follow", []) if t.get("logo")}
SKIP_WOMENS_CRICKET = bool(SPORT_CONF.get("skip_womens_cricket"))

# Leagues with tables. windows = [from_month, from_day, to_month, to_day], may wrap the year.
LEAGUES = [dict(L, windows=[tuple(w) for w in L["windows"]]) for L in SPORT_CONF.get("leagues", [])]
# Fixture-only feeds (no table page), e.g. national football teams.
FIXTURE_FEEDS = SPORT_CONF.get("fixture_feeds", [])
SCOREPANELS = ["rugby", "rugby-league", "soccer", "cricket"]
COMP_SHORT = {"European Rugby Champions Cup": "Champions Cup", "European Rugby Challenge Cup": "Challenge Cup",
              "United Rugby Championship": "URC", "English Premiership": "Premiership", "Top 14": "Top 14",
              "Scottish Premiership": "SPFL", "English Premier League": "Premier League", "Australian Premiership": "NRL",
              "Investec Champions Cup": "Champions Cup", "EPCR Challenge Cup": "Challenge Cup"}

# Takeover timing
PRE_MATCH = dt.timedelta(minutes=30)     # take over this long before kick-off
POST_MATCH = dt.timedelta(minutes=45)    # keep the final score up this long
REFRESH = {"cricket": 300, "rugby": 60, "rugby-league": 60, "soccer": 180}
CRICKET_REFRESH = {"t20": 120, "od": 120, "multi": 180}  # live cricket by format
HALF_TIME_REFRESH = 900                  # panel refresh while it's half time (nothing changes)
HOT_BEFORE = 40 * 60                     # run every minute from this long before a followed kick-off
MAX_LIVE = {"cricket": dt.timedelta(hours=9), "rugby": dt.timedelta(hours=3),
            "rugby-league": dt.timedelta(hours=3), "soccer": dt.timedelta(hours=3)}
MULTIDAY_PLAY = dt.timedelta(hours=8)   # Test/first-class: daily playing window from start time
T20_MAX = dt.timedelta(hours=4, minutes=30)  # T20s are done in ~3.5h; ODIs use MAX_LIVE (9h)


def cricket_kind(e):
    """ESPN's generalClassCard -> "multi" (Test, First-class), "t20", or "od" (ODI and the rest)."""
    f = (e.get("fmt") or "").lower()
    if "test" in f or "first-class" in f:  # (women's matches are dropped earlier)
        return "multi"
    if "t20" in f or "twenty20" in f:
        return "t20"
    return "od"


def log(msg):
    line = f"{dt.datetime.now(SYD):%Y-%m-%d %H:%M:%S} {msg}"
    print(line)
    try:
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


# ---- fetch with a small disk cache -----------------------------------------------------
def fetch(url, ttl, bust=False):
    """GET JSON with a disk cache of `ttl` seconds. bust=True adds a throwaway query parameter to the
    network request only (not the cache key): ESPN's CDN sometimes serves hours-old copies otherwise."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, hashlib.sha1(url.encode()).hexdigest() + ".json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        try:
            with open(path) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    try:
        net = f"{url}{'&' if '?' in url else '?'}_={int(time.time()) // 30}" if bust else url
        req = urllib.request.Request(net, headers={"User-Agent": "Mozilla/5.0 (terminus-sidings)",
                                                   "Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read()
        if body[:2] == b"\x1f\x8b":
            body = gzip.decompress(body)
        data = json.loads(body)
        with open(path + ".tmp", "w") as f:
            json.dump(data, f)
        os.replace(path + ".tmp", path)
        return data
    except Exception as e:  # network or HTTP error: fall back to a stale copy if we have one
        if os.path.exists(path):
            try:
                with open(path) as f:
                    return json.load(f)
            except (OSError, ValueError):
                pass
        log(f"fetch failed {url}: {e}")
        return None


def months_around(now, back=1, fwd=1):
    y, m = now.year, now.month
    out = []
    for k in range(-back, fwd + 1):
        mm = m + k
        yy = y + (mm - 1) // 12
        mm = (mm - 1) % 12 + 1
        out.append((yy, mm, k))
    return out


def in_window(league, day, slack=0):
    """True if `day` falls in one of the league's (possibly year-wrapping) windows +/- slack days."""
    pad = dt.timedelta(days=slack)
    for fm, fd, tm, td in league["windows"]:
        for y in (day.year - 1, day.year):
            a = dt.date(y, fm, fd)
            b = dt.date(y if (tm, td) >= (fm, fd) else y + 1, tm, td)
            if a - pad <= day <= b + pad:
                return True
    return False


# ---- normalise ESPN events -------------------------------------------------------------
def parse_time(s):
    s = s.replace("Z", "+00:00")
    if re.match(r".*T\d\d:\d\d\+", s):
        s = s.replace("+", ":00+", 1)
    return dt.datetime.fromisoformat(s).astimezone(UTC)


# ---- the run ---------------------------------------------------------------------------
def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    with open(path + ".tmp", "w") as f:
        json.dump(data, f, indent=1, default=str)
    os.replace(path + ".tmp", path)


def fmt_time(t):
    t = t.astimezone(SYD)
    h = t.hour % 12 or 12
    return f"{h}:{t.minute:02d}{'am' if t.hour < 12 else 'pm'}" if t.minute else f"{h}{'am' if t.hour < 12 else 'pm'}"


def fmt_when(t, now):
    t = t.astimezone(SYD)
    days = (t.date() - now.date()).days
    if days == 0:
        day = "Today"
    elif days == 1:
        day = "Tomorrow"
    elif days == -1:
        day = "Yesterday"
    elif 1 < days < 7:
        day = f"{t:%a}"
    else:
        day = f"{t:%a} {t.day} {t:%b}"
    return day, fmt_time(t)


# ---- rugby: scorers, cards, team sheets -------------------------------------------------
FORMATION = [[1, 2, 3], [4, 5], [6, 8, 7], [9, 10], [12, 13], [11, 15, 14]]


def _surname(name):
    parts = (name or "?").split()
    return " ".join(parts[1:]) if len(parts) > 1 else (parts[0] if parts else "?")


def _kind(text):
    t = (text or "").lower()
    if "substitute on" in t:
        return "subon"
    if "substituted" in t:
        return "suboff"
    if "penalty try" in t:
        return "ptry"
    if "try" in t:
        return "try"
    if "conversion" in t:
        return "con"
    if "drop" in t:
        return "drop"
    if "penalty" in t:
        return "pen"
    if "yellow" in t:
        return "yc"
    if "red" in t:
        return "rc"
    return ""


def _minute(clock):
    m = re.match(r"\s*(\d+)", str((clock or {}).get("displayValue") or ""))
    return int(m.group(1)) if m else None


def fetch_html(url, ttl):
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, hashlib.sha1(url.encode()).hexdigest() + ".html")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        with open(path) as f:
            return f.read()
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (terminus-sidings)", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read()
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    html = body.decode("utf-8", "replace")
    with open(path + ".tmp", "w") as f:
        f.write(html)
    os.replace(path + ".tmp", path)
    return html


def ordinal(n):
    n = int(n)
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
