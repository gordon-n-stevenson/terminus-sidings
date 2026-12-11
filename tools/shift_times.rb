# preview patch: move every ISO timestamp in the train data so the first departure is ~5 min from now.
require "time"
iso = /\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\z/
times = []
walk = ->(o) { case o when Hash then o.each_value { walk.(it) } when Array then o.each { walk.(it) } when String then times << Time.parse(o) if o.match?(iso) end }
walk.(data["source_1"])
first = times.select { it > Time.now - 86_400 * 3 }.min
off = first ? (Time.now + 300 - first) : 0
fix = ->(o) { case o
  when Hash then o.transform_values! { fix.(it) }
  when Array then o.map! { fix.(it) }
  when String then o.match?(iso) ? (Time.parse(o) + off).utc.strftime("%Y-%m-%dT%H:%M:%SZ") : o
  else o end }
fix.(data["source_1"])
