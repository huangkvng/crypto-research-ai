from __future__ import annotations
import os
import sys
import json
from datetime import datetime

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from reporting.generate import generate_outputs, save_outputs
from research.research import build_argument_map
from utils import load_yaml, resolve_path, now_in_tz, ensure_dirs

def main():
    settings = load_yaml(resolve_path("config/settings.yaml"))
    app = settings["app"]
    # Force date to today in target timezone
    date_key = now_in_tz(app["timezone"]).strftime("%Y-%m-%d")
    print(f"Regenerating for {date_key}")
    
    raw_dir = resolve_path(app["raw_dir"])
    
    def load_j(name):
        path = os.path.join(raw_dir, name)
        if not os.path.exists(path):
            print(f"File not found: {path}")
            return []
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    news = load_j(f"news_{date_key}.json")
    market = load_j(f"market_{date_key}.json")
    onchain = load_j(f"onchain_{date_key}.json")
    
    print(f"Loaded {len(news)} news, {len(market)} market, {len(onchain)} onchain items")

    argument_map = build_argument_map(news, market, onchain, settings)
    
    # We want to force allow_fallback_on_failure to see if fallback logic works
    # But we ALSO want to see if valid output is accepted.
    try:
        outputs = generate_outputs(argument_map, settings, allow_fallback_on_failure=True)
        paths = save_outputs(outputs, settings, date_key)
        print(f"Report: {paths['report']}")
        print(f"Checklist: {paths['checklist']}")
    except Exception as e:
        print(f"Error generating outputs: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
