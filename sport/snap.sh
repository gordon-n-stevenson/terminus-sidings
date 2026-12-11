#!/usr/bin/env bash
# Copy the Sport screen's current PNG to $1.
HERE="$(cd "$(dirname "$0")" && pwd)"
CFG="$(dirname "$HERE")/scripts/cfg.py"
TERMINUS="$(python3 "$CFG" terminus.dir "$HOME/terminus")"
cd "$TERMINUS" || exit 1
EXT="$(python3 "$CFG" sport.ext_id)"
ID=$(docker compose exec -T database psql -U terminus -d terminus -At -c \
  "select s.image_data->>'id' from screen s join extension e on s.name = 'extension-' || e.name where e.id = $EXT;")
docker compose cp "web:/app/public/uploads/$ID" "$1" >/dev/null 2>&1
