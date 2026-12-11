#!/usr/bin/env bash
# Nightly (cron, just before the panel's sleep window):
#   1. redraw the sleep screen so its battery % and tomorrow's forecast are current
#   2. pg_dump the Terminus database into var/backups/, keeping the newest 14
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
PROJECT="$(python3 "$HERE/cfg.py" terminus.dir "$HOME/terminus")"
DEVICE="$(python3 "$HERE/cfg.py" terminus.device_id 1)"
LOG="$ROOT/var/nightly.log"
BK="$ROOT/var/backups"
say() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }
cd "$PROJECT" || exit 1

out=$(docker compose exec -T -e N_DEV="$DEVICE" web bundle exec ruby -e '
require "hanami/boot"
sr = Hanami.app["repositories.screen"]
d  = Hanami.app["repositories.device"].find Integer(ENV["N_DEV"])
sr.where(name: d.screen_name("sleep")).each { |s| sr.delete s.id }
Hanami.app["aspects.screens.interrupts.sleep"].call d
puts "OUT sleep screen redrawn (battery #{d.battery_percentage.round}%)"
' 2>/dev/null | grep '^OUT' | cut -c5-)
say "${out:-sleep screen redraw FAILED}"

mkdir -p "$BK"
f="$BK/terminus-$(date +%Y%m%d).dump"
if docker compose exec -T database pg_dump -U terminus -Fc terminus > "$f.tmp" && [ -s "$f.tmp" ]; then
  mv "$f.tmp" "$f"
  ls -1t "$BK"/terminus-*.dump | tail -n +15 | xargs -r rm --
  say "db backup $(basename "$f") $(du -h "$f" | cut -f1), $(ls "$BK"/*.dump | wc -l) kept"
else
  rm -f "$f.tmp"; say "db backup FAILED"
fi
