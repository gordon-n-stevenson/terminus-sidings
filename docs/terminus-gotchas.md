# Terminus gotchas

Things about self-hosted [Terminus](https://github.com/usetrmnl/terminus) that are not obvious and
are expensive to discover on a live panel.

## `API_URI` is not cosmetic

Terminus writes `API_URI` (from `.env`) verbatim into the `image_url` and `firmware_url` it hands
the device. If the host's IP changes, the panel can still reach Terminus and still show nothing,
because it fetches images from the old address.

After changing `API_URI`, recreate `web` and `worker`, **and** re-onboard the device: its saved server
URL is stale too.

## Re-running device setup does not hand back the API key

The provisioner matches devices by MAC. For a device it already knows, it returns a **blank**
`api_key` unless that device row has `firmware_reset = true`. A panel that registers with a blank
key never authenticates.

## ...but `firmware_reset` wipes the panel's credentials

Terminus also sends `reset_firmware: <firmware_reset>` in **every** `/api/display` response, and the
panel then **erases its credentials**. So:

- Only set `firmware_reset` when the panel has **no** key and is about to call `/api/setup` (for
  example right after erasing NVS with esptool).
- Never set it while the panel can still check in.
- A panel holding a blank key keeps calling `/api/display` (404, shown as "WiFi connected but can't
  connect to API") and never re-runs setup on a power cycle. The fix is to erase NVS over USB, set the
  flag, and redo the phone WiFi portal.

The flag is one-shot: the next `/api/setup` clears it.

## Set the timezone

Terminus containers run in UTC unless you set `TZ` for `web` **and** `worker` (in
`compose.override.yml`, e.g. `TZ: Australia/Sydney`). Without it every screen shows UTC times, and
anything time-of-day based (sunrise versus sunset, "tonight") is wrong.

## `source_1`, `source_2` are numbered by the feeds that answered

When an extension has several feeds, Terminus names their data `source_1`, `source_2`, ... in order,
but only counts feeds that **returned data**. If the first feed fails, the second one's data arrives
as `source_1`. A template that hard-codes `source_2` for its weather then shows "unavailable" whenever
the first feed is down. Identify sources by their content instead
(`{% if source_1.current %}...`).

## Compose only forwards variables it lists

`docker compose` passes a variable from `.env` into a container only if the compose file names it.
Setting `FIRMWARE_SYNCHRONIZER=false` in `.env` does nothing until a `compose.override.yml` lists it
under `environment:` for `web` and `worker`.

## Re-rendering screens from a script

Ruby run via `docker compose exec web bundle exec ruby -e` must `require "hanami/boot"` (not
`hanami/prepare`), or screen re-renders fail with a Redis `localhost:6379` error: replacing a screen's
image goes through Sidekiq.

## Templates

- The Liquid sanitiser strips the SVG `text-anchor` attribute. Centre SVG text with CSS
  (`text { text-anchor: middle }` in a `<style>` block).
- Short class names such as `.a` or `.b` can collide with the CSS framework Terminus wraps around
  each screen. Prefix your classes.
- `{{ n | prepend: "0" }}` on an Integer raises `Unsupported type: Integer`. Use
  `{% if n < 10 %}0{% endif %}{{ n }}`.
- `{% render %}` partials cannot see the caller's variables. Pass them explicitly.
