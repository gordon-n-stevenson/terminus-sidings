#!/usr/bin/env bash
# Render a TRMNL extension template to a PNG WITHOUT touching the live screen.
#   preview.sh <ext_id> <template.liquid> <out.png> [patch.rb]
# Uses the extension's current data (exchanges, or static_body for static extensions).
# patch.rb (optional) is Ruby evaluated with `data` (the Liquid source hash) in scope,
# e.g. to inject a fake alert. Renders into a throwaway screen "preview-<id>" that is in
# no playlist, copies the PNG out, then deletes that screen.
set -euo pipefail
EXT=${1:?ext id}; TPL=$(realpath "${2:?template}"); OUT=$(realpath "${3:?out png}"); PATCH=${4:+$(realpath "$4")}
HERE="$(cd "$(dirname "$0")" && pwd)"
CFG="$(dirname "$HERE")/scripts/cfg.py"
TERMINUS="$(python3 "$CFG" terminus.dir "$HOME/terminus")"
DEVICE="$(python3 "$CFG" terminus.device_id 1)"
cd "$TERMINUS"
docker compose cp "$TPL" web:/tmp/preview.liquid >/dev/null 2>&1
if [ -n "$PATCH" ]; then docker compose cp "$PATCH" web:/tmp/preview_patch.rb >/dev/null 2>&1
else docker compose exec -T web sh -c 'rm -f /tmp/preview_patch.rb'; fi
ID=$(docker compose exec -T -e P_EXT="$EXT" -e P_DEV="$DEVICE" web bundle exec ruby -e '
require "hanami/boot"
app = Hanami.app
ext = app["repositories.extension"].find Integer(ENV["P_EXT"])
ctx = app["aspects.extensions.contextualizer"].call(ext, model_id: nil, device_id: Integer(ENV["P_DEV"]))
data = if ext.kind.to_s == "static" then {"source_1" => ext.static_body}
       else Terminus::Aspects::Extensions::Exchanges::Coalescer.call(app["repositories.extension_exchange"].where(extension_id: ext.id)) end
eval File.read("/tmp/preview_patch.rb") if File.exist?("/tmp/preview_patch.rb")
html = app["superfluid.sanitize"].call(File.read("/tmp/preview.liquid"), ctx.merge(data))
content = app["views.extensions.dynamic"].call(screen_variables: ctx["screen_variables"], content: html)
name = "preview-#{ext.id}"
sr = app["repositories.screen"]
sr.where(name:).each { |s| sr.delete s.id }
r = app["aspects.screens.upserter"].call(model_id: nil, device_id: Integer(ENV["P_DEV"]), content: String.new(content), label: "Preview #{ext.id}", name:)
abort "render failed: #{r.failure.inspect}" if r.failure?
s = sr.where(name:).first
puts "OUT #{s.id}"
' 2>"${TMPDIR:-/tmp}/sidings-preview.err" | grep -E '^OUT' )
case "$ID" in OUT*) ;; *) echo "render failed" >&2; exit 1;; esac
read -r _ SID <<<"$ID"
IMG=$(docker compose exec -T database psql -U terminus -d terminus -At -c "select image_data->>'id' from screen where id=$SID;")
docker compose cp "web:/app/public/uploads/$IMG" "$OUT" >/dev/null 2>&1
docker compose exec -T -e P_SID="$SID" web bundle exec ruby -e 'require "hanami/boot"; Hanami.app["repositories.screen"].delete Integer(ENV["P_SID"])' >/dev/null 2>&1
echo "$OUT"
