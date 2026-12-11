#!/usr/bin/env python3
"""Zip each extensions/<name>/ (configuration.yml + template.html.liquid) into dist/<name>.zip,
the format Terminus imports (Extensions > Import). Sport's template is synced from sport/sport.liquid."""
import os
import shutil
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT, DIST = os.path.join(ROOT, "extensions"), os.path.join(ROOT, "dist")
os.makedirs(DIST, exist_ok=True)
shutil.copy(os.path.join(ROOT, "sport", "sport.liquid"), os.path.join(EXT, "sport", "template.html.liquid"))
for name in sorted(os.listdir(EXT)):
    d = os.path.join(EXT, name)
    if not os.path.isfile(os.path.join(d, "configuration.yml")):
        continue
    out = os.path.join(DIST, f"{name}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in ("configuration.yml", "template.html.liquid"):
            z.write(os.path.join(d, f), f)
    print(out)
