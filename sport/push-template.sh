#!/usr/bin/env bash
# Install sport/sport.liquid as the Sport extension's template, then re-render.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CFG="$(dirname "$HERE")/scripts/cfg.py"
TERMINUS="$(python3 "$CFG" terminus.dir "$HOME/terminus")"
DEVICE="$(python3 "$CFG" terminus.device_id 1)"
EXT="$(python3 "$CFG" sport.ext_id)"
cd "$TERMINUS"
docker compose cp "$HERE/sport.liquid" web:/tmp/sport.liquid >/dev/null 2>&1
docker compose exec -T -e S_EXT="$EXT" -e S_DEV="$DEVICE" web bundle exec ruby -e '
require "hanami/boot"
ext = Integer(ENV["S_EXT"])
Hanami.app["repositories.extension"].update ext, template: File.read("/tmp/sport.liquid")
Terminus::Jobs::Extensions::Screen.new.perform ext, nil, Integer(ENV["S_DEV"])
puts "OUT template installed"
' 2>/dev/null | grep '^OUT' || { echo "template install failed" >&2; exit 1; }
