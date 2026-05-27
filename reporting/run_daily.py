import os
import sys
import time

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from reporting.generate import generate_outputs, save_outputs
from research.ingest import ingest_market, ingest_news, ingest_onchain
from research.research import build_argument_map
from utils import ensure_dirs, load_dotenv, load_yaml, now_in_tz, resolve_path, save_json


def main() -> None:
    load_dotenv(resolve_path(".env"))
    settings = load_yaml(resolve_path("config/settings.yaml"))
    sources = load_yaml(resolve_path("config/sources.yaml"))

    app = settings["app"]
    ensure_dirs(resolve_path(app["raw_dir"]), resolve_path(app["cleaned_dir"]), resolve_path(app["output_dir"]))

    news = ingest_news(sources.get("news", []), settings)
    market = ingest_market(sources.get("market", []))
    onchain = ingest_onchain(sources.get("onchain", []))

    date_key = now_in_tz(app["timezone"]).strftime("%Y-%m-%d")
    save_json(os.path.join(resolve_path(app["raw_dir"]), f"news_{date_key}.json"), news)
    save_json(os.path.join(resolve_path(app["raw_dir"]), f"market_{date_key}.json"), market)
    save_json(os.path.join(resolve_path(app["raw_dir"]), f"onchain_{date_key}.json"), onchain)

    argument_map = build_argument_map(news, market, onchain, settings)
    save_json(os.path.join(resolve_path(app["cleaned_dir"]), f"argument_{date_key}.json"), argument_map)

    max_attempts = int(app.get("run_retry", 1))
    sleep_seconds = float(app.get("run_retry_sleep_seconds", 0))
    attempt = 0
    outputs = None
    last_error: ValueError | None = None
    while attempt < max_attempts:
        attempt += 1
        try:
            outputs = generate_outputs(argument_map, settings)
            last_error = None
            break
        except ValueError as exc:
            last_error = exc
            if attempt < max_attempts and sleep_seconds > 0:
                time.sleep(sleep_seconds)

    if last_error is not None or outputs is None:
        outputs = generate_outputs(argument_map, settings, allow_fallback_on_failure=True)

    paths = save_outputs(outputs, settings, date_key)

    print(f"[run_daily] report: {paths['report']}")
    print(f"[run_daily] checklist: {paths['checklist']}")


if __name__ == "__main__":
    main()
