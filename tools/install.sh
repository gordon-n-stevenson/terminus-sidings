#!/usr/bin/env bash
# Install a template file as an extension's template and re-render its screen.
#   install.sh <ext_id> <template.liquid>
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CFG="$(dirname "$HERE")/scripts/cfg.py"
TERMINUS="$(python3 "$CFG" terminus.dir "$HOME/terminus")"
DEVICE="$(python3 "$CFG" terminus.device_id 1)"
cd "$TERMINUS"
docker compose cp "$2" web:/tmp/install.liquid >/dev/null 2>&1
docker compose exec -T -e I_EXT="$1" -e I_DEV="$DEVICE" web bundle exec ruby -e '
require "hanami/boot"
id = Integer(ENV["I_EXT"])
Hanami.app["repositories.extension"].update id, template: File.read("/tmp/install.liquid")
Terminus::Jobs::Extensions::Screen.new.perform id, nil, Integer(ENV["I_DEV"])
puts "OUT installed #{id}"' 2>/dev/null | grep '^OUT' || { echo "install failed" >&2; exit 1; }
