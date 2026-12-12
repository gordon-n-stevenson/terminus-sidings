# terminus-sidings

Extra screens for [Terminus](https://github.com/usetrmnl/terminus), the self-hosted server for
[TRMNL](https://usetrmnl.com) e-ink displays: weather, Sydney Trains departures and trips home, and a
live sport screen with scorers, cards, team sheets and stats. All designed for an 800×480 2-bit panel
read from across a room.

*Sidings* are the tracks beside the main line. These are add-ons parked next to Terminus.

**Website:** https://gordon-n-stevenson.github.io/terminus-sidings/

| | |
|---|---|
| ![Weather](docs/screens/weather.png) | ![Train departures](docs/screens/trains-departures.png) |
| **Weather**: now, 12-hour temperature and rain, 4-day outlook | **Trains: departures**: next trains, platform, delays, service alerts, local weather |
| ![Trips home](docs/screens/trains-home.png) | ![Live rugby](docs/screens/sport-live.png) |
| **Trains: trips home**: arrival times, progress, tonight and tomorrow's weather | **Sport, live**: score, minute, scorers with icons, sin-bin, latest subs |
| ![Half time](docs/screens/sport-halftime.png) | ![Full time](docs/screens/sport-fulltime.png) |
| **Sport, half time**: both team sheets in formation, who's on and off, match stats | **Sport, full time**: result, bonus points and table position, stats |
| ![Live cricket](docs/screens/sport-cricket.png) | ![Cricket interval](docs/screens/sport-cricket-interval.png) |
| **Cricket, live**: batters, bowlers, runs per over for the last 20 overs, this over ball by ball | **Cricket, lunch/tea/innings break**: bowling figures, the session just played, when play restarts, forecast at the ground |
| ![Table](docs/screens/sport-table.png) | ![Sleep](docs/screens/sleep.png) |
| **Sport, between matches**: league table, your fixtures and results | **Sleep screen**: wake time, battery, tomorrow's forecast |

## Install

Set `TZ` (for example `TZ: Australia/Sydney`) for the `web` and `worker` services in your Terminus
`compose.override.yml`. Without it, screens show UTC times. See [Terminus gotchas](docs/terminus-gotchas.md).

### Just one screen

Download a zip from the [latest release](../../releases/latest) and import it in Terminus
(**Extensions → Import**), then fill in its settings:

| Screen | Needs |
|---|---|
| `weather.zip` | Latitude, longitude and a place name. No key. |
| `trains-departures.zip` | Sydney only. A free [TfNSW Open Data](https://opendata.transport.nsw.gov.au/) API key, your station's stop id, and the destinations you care about. |
| `trains-home.zip` | Sydney only. The same key, plus origin and destination stop ids. |
| `sport.zip` | The companion script below. Importing it alone gives an empty screen. |

Train settings include two optional station lists for the alert banner: stations on your trip (show
alerts naming them) and stations to ignore (alerts that only mention those are hidden).

### Everything, with the setup script

On the machine running Terminus (needs Python 3 and Docker):

```sh
git clone https://github.com/gordon-n-stevenson/terminus-sidings
cd terminus-sidings
python3 tools/setup.py                 # asks which screens, imports them, asks for settings
python3 tools/setup.py --install-cron  # same, and adds the cron jobs
```

The script imports the screens into Terminus, stores their settings there (API keys never touch
this folder), creates `config.json` from [`config.example.json`](config.example.json), and prints or
installs the cron lines. Then add the screens to a playlist in the Terminus UI.

## Sport

`sport/sport.py` runs from cron every minute. It reads your teams and leagues from `config.json`,
builds the Sport screen's data and pushes it into Terminus. During a match it switches the panel to a
"match day" playlist and refreshes every 60 seconds (15 minutes at half time), then hands back.

- **Rugby union**: the official EPCR match pages for Champions Cup and Challenge Cup (about 20 s
  behind live), World Rugby's feed for URC and Tests (used only when it isn't behind ESPN), ESPN for
  everything else.
- **Rugby league**: nrl.com's match centre, with ESPN as the fallback.
- **Football**: ESPN.
- **Cricket**: ESPN's match summary and ball-by-ball. Shows who's batting and bowling, a
  runs-per-over chart of the last 20 overs with wickets marked, and the current over ball by ball (dots,
  runs, boundaries, W for wides, NB for no-balls, LB for leg byes, wickets). At lunch, tea and innings
  breaks it switches to the bowling figures and a summary of the session or innings (runs, wickets,
  dot-ball and boundary mix, best batter and bowler), an estimated restart time and the next three hours' forecast at the ground
  ([Open-Meteo](https://open-meteo.com), no key). Refreshes every 2 minutes in T20s and ODIs, 3 in
  Tests, 15 during breaks. Test matches only count as live during each day's play.
- A live score never goes down because a feed is stale. A drop is accepted when the official source
  reports it, or when it lasts four minutes (a try disallowed by the TMO).
- Logos for every team, adjusted per logo so each one survives greyscale.

Find a team's ESPN id in its espn.com URL and add it to `sport.follow` in `config.json`.

These feeds are public but undocumented, so they can change without notice. Each source falls back
to ESPN when it fails, and a weekly workflow checks the feeds still look the way the code expects.

## Also in here

- [`scripts/`](scripts): `mode.sh` switches playlists and refresh rates by time of day (commute
  screens in the morning and evening, weather otherwise), `battery.py` logs the battery and estimates
  days left, `nightly.sh` redraws the sleep screen and backs up the Terminus database.
- [`terminus/`](terminus): the night-scene sleep screen override and a LiPo battery-curve patch.
- [`tools/`](tools): `preview.sh` renders a template to PNG through Terminus without touching your
  panel, `install.sh` installs a template, `logo_sheet.py` renders every team logo for checking.
- [`docs/`](docs): [designing for a 2-bit panel](docs/design.md),
  [Seeed TRMNL DIY kit notes](docs/seeed-diy-kit.md) (ESP32-S3 firmware, flashing, battery), and
  [Terminus gotchas](docs/terminus-gotchas.md).

## Development

```sh
python3 -m unittest discover -s sport/tests   # rule tests (offline)
python3 tools/check_feeds.py                  # are the live feeds still in shape?
tests/e2e/run.sh                              # install into a throwaway Terminus and check it renders
```

`tests/e2e/run.sh` starts a separate Terminus (`docker compose` project `sidings-test`, port 2399,
its own database), runs the setup script against it, checks every screen renders, and removes it.

Releases are built by GitHub Actions: pushing a `v*` tag builds the import zips from `extensions/`
and attaches them to a release.

## Privacy

Everything personal lives in `config.json` (teams, leagues, ids, paths) and in Terminus's own
settings (stations, location, API keys). Neither is in git. The shipped extensions carry neutral
defaults, and CI fails if one ever includes settings values.

## Licence

MIT. Team logos are fetched at render time from the data providers and belong to their owners.
