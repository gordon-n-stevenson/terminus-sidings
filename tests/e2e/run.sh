#!/usr/bin/env bash
# End-to-end install test: a throwaway Terminus (docker compose project "sidings-test", port 2399,
# fresh database) -> tools/setup.py with answers.json -> check the screens import and render -> tear down.
# Never touches another Terminus on the same machine. Needs docker; pulls Terminus if not present.
#   tests/e2e/run.sh            run and tear down
#   KEEP=1 tests/e2e/run.sh     leave it running (http://localhost:2399) to look around
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
WORK="$(mktemp -d)"
export TERMINUS_VERSION="${TERMINUS_VERSION:-0.85.0}"
cp "$HERE/compose.yml" "$WORK/compose.yml"
rnd() { python3 -c 'import secrets; print(secrets.token_hex(48))'; }
cat > "$WORK/.env" <<ENV
HANAMI_PORT=2399
API_URI=http://localhost:2399
APP_SECRET=$(rnd)
DATABASE_NAME=terminus
DATABASE_PASSWORD=$(rnd)
DATABASE_PORT=5432
DATABASE_USER=terminus
KEYVALUE_DATABASE=0
KEYVALUE_PASSWORD=$(rnd)
KEYVALUE_PORT=6379
TERMINUS_VERSION=$TERMINUS_VERSION
ENV
cleanup() {
  if [[ "${KEEP:-}" != 1 ]]; then (cd "$WORK" && docker compose -p sidings-test down -v >/dev/null 2>&1); rm -rf "$WORK"; fi
}
trap cleanup EXIT
cd "$WORK"
echo "== starting throwaway Terminus $TERMINUS_VERSION on :2399"
docker compose -p sidings-test up -d --quiet-pull 2>&1 | grep -v -E "^ *(Container|Network|Volume|✔)" || true
for _ in $(seq 1 60); do
  docker compose -p sidings-test ps --format '{{.Service}} {{.Status}}' | grep '^web .*healthy' >/dev/null && break; sleep 5
done
docker compose -p sidings-test ps --format '{{.Service}} {{.Status}}' | grep '^web .*healthy' >/dev/null || { echo "Terminus did not start"; exit 1; }

CONF="$WORK/config.json"
echo "== setup.py (config: $CONF)"
SIDINGS_CONFIG="$CONF" python3 "$ROOT/tools/setup.py" --terminus "$WORK" --project sidings-test --answers "$HERE/answers.json"

echo "== checking"
SIDINGS_CONFIG="$CONF" python3 - "$CONF" <<'PY'
import json, sys
c = json.load(open(sys.argv[1]))
assert c["sport"]["ext_id"], "sport.ext_id not set"
assert c["battery"]["extensions"], "battery.extensions not set"
print("  config.json ok:", {"sport.ext_id": c["sport"]["ext_id"], "battery": c["battery"]["extensions"]})
PY
docker compose -p sidings-test exec -T web bundle exec ruby -e '
require "hanami/boot"
er = Hanami.app["repositories.extension"]
models = Hanami.app["repositories.model"].all
model = models.find { |m| m.name == "og_plus" } || models.first
%w[sidings_weather sidings_trains_departures sidings_trains_home sidings_sport].each do |n|
  e = er.all.find { |x| x.name == n }
  next puts("OUT missing #{n}") unless e
  r = Hanami.app["aspects.extensions.screen_upserter"].call(e, model_id: model.id, device_id: nil)
  puts "OUT render error #{n}: #{r.failure.inspect[0, 160]}" unless r.success?
  puts "OUT values #{n}: #{(e.data || {}).fetch("values", {}).keys.sort.join(",")}"
end' 2>/dev/null | grep '^OUT' | cut -c5-
# the image is the proof: ask the database which screens have one
result=PASS
for n in sidings_weather sidings_trains_departures sidings_trains_home sidings_sport; do
  has=$(docker compose -p sidings-test exec -T database psql -U terminus -d terminus -At \
        -c "select count(*) from screen where name = 'extension-$n' and image_data ? 'id'")
  if [ "$has" = "1" ]; then echo "  ok    $n rendered"; else echo "  FAIL  $n has no image"; result=FAIL; fi
done
echo "result $result" | tee "$WORK/result.txt"
grep -q '^result PASS' "$WORK/result.txt"
