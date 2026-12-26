"""The universes' YAML as one JSON file, for seed.py: python universes_json.py <out.json>"""

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent / "universes"
out = {
    slug: {p.stem.replace("_", "-"): yaml.safe_load(p.read_text()) for p in sorted((ROOT / slug / "story").glob("*.yaml"))}
    for slug in ("bean-forge", "unicorn-inc", "provisional-bureau")
}
Path(sys.argv[1]).write_text(json.dumps(out, default=str))
