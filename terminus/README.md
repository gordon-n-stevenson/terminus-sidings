# Terminus overrides and patches

Optional changes to Terminus itself. They replace files inside the Terminus image, so check them
against each new Terminus release (the weekly `upstream-watch` workflow does this and opens an issue
when an overridden file changes upstream).

## Night-scene sleep screen with tomorrow's forecast

Replaces Terminus's sleep screen (upstream shows a single emoji, which renders as a blank box) with a
moon-and-sea scene, the wake time, battery level and tomorrow's forecast.

Copy this folder's `overrides/` next to your Terminus `compose.yml`
(`cp -r terminus/overrides ~/terminus/`), then mount the two files into `web` and
`worker` in `compose.override.yml`:

```yaml
services:
  web:
    environment:
      SIDINGS_WEATHER_EXTENSION: sidings_weather   # the weather extension's name
    volumes:
      - ./overrides/app/templates/screens/interrupts/sleep/show.html.erb:/app/app/templates/screens/interrupts/sleep/show.html.erb:ro
      - ./overrides/app/views/screens/interrupts/sleep/show.rb:/app/app/views/screens/interrupts/sleep/show.rb:ro
  worker:
    environment:
      SIDINGS_WEATHER_EXTENSION: sidings_weather
    volumes:
      - ./overrides/app/templates/screens/interrupts/sleep/show.html.erb:/app/app/templates/screens/interrupts/sleep/show.html.erb:ro
      - ./overrides/app/views/screens/interrupts/sleep/show.rb:/app/app/views/screens/interrupts/sleep/show.rb:ro
```

Then `docker compose up -d`. Terminus caches the sleep screen, so `scripts/nightly.sh` redraws it each
evening to keep the battery level and forecast current.

## LiPo battery curve

`patches/battery-lipo-curve.diff` changes how Terminus turns battery voltage into a percentage.
Upstream uses a linear scale, which reads 67 % at 3.80 V when a LiPo cell is really nearer 40 %, then
drops quickly near the end. The patch interpolates over a standard single-cell LiPo discharge curve.

Apply it to a copy of `app/structs/device.rb` from your Terminus version (run in your Terminus
directory; `SIDINGS` is where you cloned this repo):

```sh
mkdir -p overrides/app/structs
docker compose cp web:/app/app/structs/device.rb overrides/app/structs/device.rb
patch overrides/app/structs/device.rb < "$SIDINGS/terminus/patches/battery-lipo-curve.diff"
```

then mount it into `web` and `worker` next to the sleep files:

```yaml
      - ./overrides/app/structs/device.rb:/app/app/structs/device.rb:ro
```

The patch was made against Terminus 0.84.0 and applies unchanged to 0.85.0.
