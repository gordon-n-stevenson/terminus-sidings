#!/usr/bin/env bash
# Switch the panel between time-of-day modes (playlist, refresh rate, which feed polls).
# Modes come from config.json "modes.schedule"; see config.example.json.
#   mode.sh            pick the mode for the current day/time ("auto")
#   mode.sh NAME       force a mode, e.g. mode.sh evening
#   mode.sh boot       bring Terminus up, wait until healthy, then "auto"
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
CFG="$HERE/cfg.py"
PROJECT="$(python3 "$CFG" terminus.dir "$HOME/terminus")"
DEVICE="$(python3 "$CFG" terminus.device_id 1)"
LOG="$ROOT/var/mode.log"
mkdir -p "$ROOT/var"
MODE="${1:-auto}"

if [[ "$MODE" == "boot" ]]; then
  cd "$PROJECT"
  docker compose up -d >/dev/null 2>&1 || true
  for _ in $(seq 1 60); do
    if docker compose ps --format '{{.Service}} {{.Status}}' 2>/dev/null | grep '^web .*healthy' >/dev/null; then break; fi
    sleep 5
  done
  MODE=auto
fi

PLAN="$(python3 "$CFG" --mode "$MODE")"
NAME="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["name"])' "$PLAN")"
cd "$PROJECT"
docker compose exec -T -e M_PLAN="$PLAN" -e M_DEV="$DEVICE" web bundle exec ruby -e '
require "hanami/boot"
require "json"
plan  = JSON.parse(ENV["M_PLAN"]); dev = Integer(ENV["M_DEV"])
dr    = Hanami.app["repositories.device"]
er    = Hanami.app["repositories.extension"]
sched = Hanami.app["aspects.jobs.schedule"]
active, iv = Integer(plan["active"]), Integer(plan["interval"])
dr.update dev, playlist_id: Integer(plan["playlist"]), refresh_rate: Integer(plan["refresh"])
# Only the mode-relevant feed polls; the others are parked (or slowed) to save API calls.
plan["managed"].each do |id, parked|
  id = Integer(id)
  next if id <= 0
  interval = id == active ? iv : parked
  if interval then er.update id, interval: Integer(interval), unit: "minute"
  else er.update id, interval: 1, unit: "none" end
  name, opts = er.find(id).to_schedule
  sched.upsert(name, opts)
end
Terminus::Jobs::Extensions::Screen.new.perform active, nil, dev if active > 0   # redraw the new screen now
d = dr.find dev
puts "playlist=#{d.playlist_id} refresh=#{d.refresh_rate} active_ext=#{active}@#{iv}m"
' 2>"$ROOT/var/mode.err" | grep -E '^playlist=' | while read -r line; do
  echo "$(date '+%Y-%m-%d %H:%M:%S') mode=$NAME $line" | tee -a "$LOG"
done
