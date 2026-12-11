# Designing for a 2-bit e-ink panel

Rules the screens in this repo follow. They come from rendering every screen on an 800×480 TRMNL
panel and reading it from across a room.

## Four greys, used carefully

The panel shows `#000`, `#555`, `#aaa` and `#fff`. Anything else is dithered.

- **Black and white carry everything that matters**: times, scores, temperatures, names.
- **`#555` only for text 16px and larger.** Smaller dark-grey text breaks up.
- **`#aaa` never for text.** It washes out to near-white. Use it for fills: inactive bars, a
  struck-through player, the losing side of a stats bar.

## Type

- Inter throughout (it ships with Terminus), with `font-feature-settings: "tnum" 1` so times and
  scores keep their width as digits change.
- **One heavy numeral per screen**: the next train, the score, the temperature. Everything else stays
  quieter.
- **13px is the floor.** 12px and below does not survive the panel.
- **Sentence case, no letter-spacing** for labels ("Next train to Central", "Platform 1", "Bench").
  Tracked ALL-CAPS labels are harder to read at a distance than they look on a monitor.

## Layout

- The same header on every screen: title on the left, then time, WiFi and battery on the right.
  A white "Data 07:40" badge replaces the time when a feed is stale.
- Fit text to its box rather than letting it overflow: `white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis` on anything with a variable-length name.
- Logos go through a greyscale filter tuned per logo (light ones darkened, dark ones lightened,
  unreadable ones replaced by an initials badge). See `sport/sportlib/logos.py`.

## Checking your work

Render through Terminus itself rather than a desktop browser: `tools/preview.sh` draws a template
with live data into a throwaway screen and copies the PNG out without touching what the panel shows.
