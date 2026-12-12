"""Team logo URLs and how each one survives greyscale on the e-ink panel."""
import os
import re
import urllib.request
from .common import *  # noqa: F401,F403
from .common import _surname, _kind, _minute, _E  # noqa: F401  (underscore names skip import *)


def team_logo(t):
    """ESPN logo URL, shrunk through ESPN's image combiner (500px originals are needlessly big)."""
    u = t.get("logo") or next((l.get("href") for l in t.get("logos") or [] if l.get("href")), "") or ""
    m = re.match(r"https://a\.espncdn\.com(/i/teamlogos/.+\.png)$", u)
    return f"https://a.espncdn.com/combiner/i?img={m.group(1)}&w=160&h=160" if m else u


TONE_FILE = os.path.join(CACHE_DIR, "logo-tone.json")


# Hand-checked logos the automatic check gets wrong (path inside ESPN's teamlogos URL -> tone).
TONE_OVERRIDE = {
    "cricket/500/509667.png": "faint",   # Adelaide Strikers: thin wordmark
    "cricket/500/509671.png": "faint",   # Melbourne Renegades: thin wordmark
    "soccer/500/257.png": "dark",        # Rangers: navy crest goes solid black
}


def logo_tone(url, tones):
    """How a logo will survive greyscale on the panel: "light" (darken it), "dark" (lighten it),
    "faint" (too little ink to read: use an initials badge instead) or "ok". Cached per URL."""
    if not url:
        return "ok"
    for path, tone in TONE_OVERRIDE.items():
        if path in url:
            return tone
    if isinstance(tones.get(url), str):
        return tones[url]
    try:
        from PIL import Image
        import io
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (terminus-sidings)"})
        with urllib.request.urlopen(req, timeout=15) as r:
            im = Image.open(io.BytesIO(r.read())).convert("RGBA").resize((64, 64))
        px = [(0.299 * r + 0.587 * g + 0.114 * b) for r, g, b, a in im.getdata() if a > 128]
        ink = [v for v in px if v < 235]           # ignore white background
        cover = len(ink) / (64 * 64)
        mean = sum(ink) / len(ink) if ink else 255
        tone = "faint" if cover < 0.06 else "light" if mean > 150 else "dark" if mean < 55 else "ok"
    except Exception as e:
        log(f"logo tone failed {url}: {e}")
        return "ok"
    tones[url] = tone
    return tone


def mark_logos(obj, tones):
    """Walk the screen data: tag each logo with its tone; drop unreadable ones (initials badge instead)."""
    if isinstance(obj, dict):
        if obj.get("logo") and not obj.get("lt"):
            tone = logo_tone(obj["logo"], tones)
            obj["lt"] = tone
            if tone == "faint":
                obj["logo"] = ""
        for v in obj.values():
            mark_logos(v, tones)
    elif isinstance(obj, list):
        for v in obj:
            mark_logos(v, tones)
