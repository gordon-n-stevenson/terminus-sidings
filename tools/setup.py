#!/usr/bin/env python3
"""Install terminus-sidings screens into a running Terminus.

    python3 tools/setup.py                       interactive
    python3 tools/setup.py --answers a.json      non-interactive (see tests/e2e/answers.json)
    python3 tools/setup.py --install-cron        also add the cron lines (idempotent)

Steps: check Terminus -> build the extension zips -> import the screens you pick -> ask for each
screen's settings (written into Terminus only; API keys never touch this repo) -> create/update
config.json with the new ids -> print (or install) the cron lines.
Stdlib only. Talks to Terminus through `docker compose exec` in the Terminus directory.
"""
import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.environ.get("SIDINGS_CONFIG") or os.path.join(ROOT, "config.json")
EXAMPLE = os.path.join(ROOT, "config.example.json")
SCREENS = {  # dir -> (Terminus name after import, what it needs)
    "weather": ("sidings_weather", "latitude/longitude; no key"),
    "trains-departures": ("sidings_trains_departures", "Sydney only: free TfNSW API key + your station's stop id"),
    "trains-home": ("sidings_trains_home", "Sydney only: free TfNSW API key + origin/destination stop ids"),
    "sport": ("sidings_sport", "your teams in config.json + cron for sport/sport.py"),
}
SECRET_KEYS = {"api_key"}
CRON_TAG = "# terminus-sidings"


def say(msg):
    print(f"  {msg}")


class Terminus:
    def __init__(self, directory, project=None):
        self.dir = os.path.expanduser(directory)
        self.base = ["docker", "compose"] + (["-p", project] if project else [])

    def ruby(self, code, env=None, stdin=None):
        cmd = self.base + ["exec", "-T"]
        for k, v in (env or {}).items():
            cmd += ["-e", f"{k}={v}"]
        cmd += ["web", "bundle", "exec", "ruby", "-e", 'require "hanami/boot"\n' + code]
        r = subprocess.run(cmd, cwd=self.dir, input=stdin, text=True, capture_output=True, timeout=300)
        out = [line[4:] for line in r.stdout.splitlines() if line.startswith("OUT ")]
        if r.returncode:
            raise SystemExit(f"Terminus call failed:\n{r.stderr.strip()[-1500:]}")
        return out

    def copy_in(self, src, dst):
        subprocess.run(self.base + ["cp", src, f"web:{dst}"], cwd=self.dir, check=True, capture_output=True)


def ask(prompt, default="", secret=False, answers=None, key=None):
    if answers is not None:
        return str(answers.get(key, default))
    shown = "" if secret else (f" [{default}]" if default != "" else "")
    reader = getpass.getpass if secret else input
    val = reader(f"    {prompt}{shown}: ").strip()
    return val or default


def load_yaml_fields(screen):
    """Read the field list from extensions/<screen>/configuration.yml without needing PyYAML."""
    try:
        import yaml  # noqa: F401
        with open(os.path.join(ROOT, "extensions", screen, "configuration.yml")) as f:
            return yaml.safe_load(f).get("fields") or []
    except ImportError:
        print("  (PyYAML not installed: fill in this screen's settings in the Terminus UI instead)")
        return []


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--terminus", help="Terminus directory (default: config.json terminus.dir or ~/terminus)")
    ap.add_argument("--project", help="docker compose project name, if not the directory default")
    ap.add_argument("--answers", help="JSON file with answers (non-interactive)")
    ap.add_argument("--install-cron", action="store_true", help="add the cron lines to your crontab")
    args = ap.parse_args()
    answers = json.load(open(args.answers)) if args.answers else None

    if not os.path.exists(CONF):
        shutil.copy(EXAMPLE, CONF)
        print(f"Created {CONF} from the example. Edit it to follow your own teams.")
    cfg = json.load(open(CONF))
    tdir = args.terminus or (answers or {}).get("terminus_dir") or (cfg.get("terminus") or {}).get("dir") or "~/terminus"
    t = Terminus(tdir, args.project or (answers or {}).get("project"))

    print("1. Checking Terminus")
    devices = t.ruby('Hanami.app["repositories.device"].all.each { |d| puts "OUT #{d.id}|#{d.label}" }')
    say(f"reachable at {t.dir}; devices: {', '.join(devices) or 'none yet (screens still install)'}")

    print("2. Building extension zips")
    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_extensions.py")], check=True, capture_output=True)

    print("3. Choosing screens")
    picked = []
    for screen, (_, needs) in SCREENS.items():
        if (answers or {}).get("screens") is not None:
            yes = screen in answers["screens"]
        else:
            yes = ask(f"Install {screen}? ({needs}) y/n", "y").lower().startswith("y")
        if yes:
            picked.append(screen)
    if not picked:
        print("Nothing to install.")
        return

    print("4. Importing")
    ids = {}
    for screen in picked:
        name = SCREENS[screen][0]
        t.copy_in(os.path.join(ROOT, "dist", f"{screen}.zip"), f"/tmp/sidings-{screen}.zip")
        out = t.ruby('''
er = Hanami.app["repositories.extension"]
found = er.all.find { |x| x.name == ENV["X_NAME"] }
if found
  puts "OUT exists #{found.id}"
else
  r = File.open(ENV["X_ZIP"], "rb") { |io| Hanami.app["aspects.extensions.importers.local.creator"].call io }
  e = er.all.find { |x| x.name == ENV["X_NAME"] }
  puts(r.success? && e ? "OUT created #{e.id}" : "OUT failed #{r.inspect[0, 300]}")
end''', env={"X_NAME": name, "X_ZIP": f"/tmp/sidings-{screen}.zip"})
        status, _, rest = (out[-1] if out else "failed no output").partition(" ")
        if status == "failed":
            raise SystemExit(f"Import of {screen} failed: {rest}")
        ids[screen] = int(rest)
        say(f"{screen}: extension {ids[screen]} ({'already there, kept' if status == 'exists' else 'imported'})")

    print("5. Settings (stored in Terminus only)")
    for screen in picked:
        fields = load_yaml_fields(screen)
        if not fields:
            continue
        print(f"  {screen}:")
        values = {}
        for f in fields:
            key = f.get("keyname")
            if not key:
                continue
            secret = key in SECRET_KEYS
            values[key] = ask(f.get("name") or key, str(f.get("default") or ""), secret,
                              (answers or {}).get("settings", {}).get(screen) if answers else None, key)
        t.ruby('''
require "json"
er = Hanami.app["repositories.extension"]
id = Integer(ENV["X_ID"]); e = er.find(id)
d = (e.data || {}).to_h
d["values"] = (d["values"] || {}).merge(JSON.parse($stdin.read).reject { |_, v| v.to_s.empty? })
er.update id, data: d
dev = ENV["X_DEV"].to_s.empty? ? nil : Integer(ENV["X_DEV"])
Terminus::Jobs::Extensions::Screen.new.perform id, nil, dev if dev   # draw it for the panel now
puts "OUT ok"''', env={"X_ID": ids[screen], "X_DEV": devices[0].split("|")[0] if devices else ""},
                stdin=json.dumps(values))
        say("saved" + (" (API key stored in Terminus, not in this repo)" if "api_key" in values else ""))

    print("6. config.json")
    cfg.setdefault("terminus", {})["dir"] = tdir
    if devices:
        cfg["terminus"]["device_id"] = int(ask("Which device id should mode/sport control?", devices[0].split("|")[0],
                                               answers=answers, key="device_id"))
    if "sport" in ids:
        sp = cfg.setdefault("sport", {})
        sp["ext_id"] = ids["sport"]
        say("sport.ext_id set. Add the Sport screen to a playlist, and set sport.match_playlist_id /"
            " day_playlist_id if you want match-day takeover.")
    battery = [ids[s] for s in ("trains-departures", "trains-home", "weather") if s in ids]
    # time-of-day modes: commute screens in the morning/evening, weather otherwise
    modes = cfg.setdefault("modes", {})
    for m in modes.get("schedule", []):
        screen = {"morning": "trains-departures", "evening": "trains-home"}.get(m.get("name"), "weather")
        if screen in ids:
            m["active"] = ids[screen]
    modes["parked_interval"] = {str(ids[s]): (60 if s == "weather" else None)
                                for s in ("trains-departures", "trains-home", "weather") if s in ids}
    if battery:
        cfg.setdefault("battery", {})["extensions"] = battery
    with open(CONF, "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    say(f"written {CONF}")

    print("7. Cron")
    lines = []
    if "sport" in ids:
        lines.append(f"* * * * * /usr/bin/flock -n {ROOT}/sport/.lock /usr/bin/python3 {ROOT}/sport/sport.py >/dev/null 2>&1")
    if battery:
        lines.append(f"*/30 * * * * /usr/bin/python3 {ROOT}/scripts/battery.py >> {ROOT}/var/battery.log 2>&1")
    lines.append(f"20 22 * * * {ROOT}/scripts/nightly.sh >/dev/null 2>&1")
    if any(s in ids for s in ("trains-departures", "trains-home")):
        say("mode.sh switches playlists by time of day: set modes.schedule[].playlist in config.json first")
        lines.append(f"*/15 * * * * {ROOT}/scripts/mode.sh auto >/dev/null 2>&1")
        lines.append(f"@reboot {ROOT}/scripts/mode.sh boot >/dev/null 2>&1")
    if args.install_cron:
        cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
        kept = [line for line in cur.splitlines() if not line.endswith(CRON_TAG)]
        new = "\n".join(kept + [f"{line} {CRON_TAG}" for line in lines]) + "\n"
        subprocess.run(["crontab", "-"], input=new, text=True, check=True)
        say("installed (re-running replaces them, nothing is duplicated)")
    else:
        say("add these with `crontab -e` (or re-run with --install-cron):")
        for line in lines:
            print(f"    {line}")
    print("Done. Add the new screens to a playlist in the Terminus UI.")


if __name__ == "__main__":
    os.makedirs(os.path.join(ROOT, "var"), exist_ok=True)
    main()
