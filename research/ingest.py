from __future__ import annotations

import os
import sys
from datetime import datetime
from typing import Any, Dict, List

import feedparser
import requests

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils import (
    coerce_list,
    get_by_path,
    load_yaml,
    load_dotenv,
    now_in_tz,
    parse_dt,
    resolve_mapping_env,
    resolve_path,
    save_json,
    within_lookback,
)


def _http_get(url: str, params: Dict[str, Any] | None = None, headers: Dict[str, Any] | None = None) -> Any:
    resp = requests.get(url, params=params, headers=headers, timeout=30)
    resp.raise_for_status()
    content_type = resp.headers.get("content-type", "")
    if "application/json" in content_type:
        return resp.json()
    return resp.text


def ingest_news(sources: List[Dict[str, Any]], settings: Dict[str, Any]) -> List[Dict[str, Any]]:
    now = now_in_tz(settings["app"]["timezone"])
    lookback = int(settings["app"]["lookback_hours"])
    results: List[Dict[str, Any]] = []

    for source in sources:
        name = source.get("name", "unknown")
        url = source.get("url", "")
        if not url:
            print(f"[ingest] skip news source without url: {name}")
            continue
        stype = source.get("type", "rss")
        trust = float(source.get("trust", 0.5))

        try:
            if stype == "rss":
                feed = feedparser.parse(url)
                for entry in feed.entries:
                    published = entry.get("published") or entry.get("updated") or ""
                    dt = parse_dt(published)
                    if not within_lookback(dt, now, lookback):
                        continue
                    results.append(
                        {
                            "title": entry.get("title", ""),
                            "url": entry.get("link", ""),
                            "published": published,
                            "summary": entry.get("summary", ""),
                            "source": name,
                            "trust": trust,
                        }
                    )
            elif stype == "api":
                params = resolve_mapping_env(source.get("params", {}))
                headers = resolve_mapping_env(source.get("headers", {}))
                data = _http_get(url, params=params, headers=headers)
                items_path = source.get("items_path", "")
                items = get_by_path(data, items_path, data)
                items = coerce_list(items)
                fields = source.get("fields", {})
                for item in items:
                    published = get_by_path(item, fields.get("published", ""), "")
                    dt = parse_dt(published)
                    if published and not within_lookback(dt, now, lookback):
                        continue
                    results.append(
                        {
                            "title": get_by_path(item, fields.get("title", ""), ""),
                            "url": get_by_path(item, fields.get("url", ""), ""),
                            "published": published,
                            "summary": get_by_path(item, fields.get("summary", ""), ""),
                            "source": get_by_path(item, fields.get("source", ""), name) or name,
                            "trust": trust,
                        }
                    )
            else:
                print(f"[ingest] unknown news source type: {stype} ({name})")
        except Exception as exc:
            print(f"[ingest] error {name}: {exc}")

    return results


def ingest_market(sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for source in sources:
        name = source.get("name", "unknown")
        url = source.get("url", "")
        if not url:
            print(f"[ingest] skip market source without url: {name}")
            continue
        stype = source.get("type", "api")
        trust = float(source.get("trust", 0.5))
        try:
            if stype != "api":
                print(f"[ingest] unknown market source type: {stype} ({name})")
                continue
            params = resolve_mapping_env(source.get("params", {}))
            headers = resolve_mapping_env(source.get("headers", {}))
            data = _http_get(url, params=params, headers=headers)
            results.append({"source": name, "trust": trust, "data": data})
        except Exception as exc:
            print(f"[ingest] error {name}: {exc}")
    return results


def ingest_onchain(sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for source in sources:
        name = source.get("name", "unknown")
        url = source.get("url", "")
        if not url:
            print(f"[ingest] skip onchain source without url: {name}")
            continue
        stype = source.get("type", "api")
        trust = float(source.get("trust", 0.5))
        try:
            if stype != "api":
                print(f"[ingest] unknown onchain source type: {stype} ({name})")
                continue
            params = resolve_mapping_env(source.get("params", {}))
            headers = resolve_mapping_env(source.get("headers", {}))
            data = _http_get(url, params=params, headers=headers)
            results.append({"source": name, "trust": trust, "data": data})
        except Exception as exc:
            print(f"[ingest] error {name}: {exc}")
    return results


def main() -> None:
    load_dotenv(resolve_path(".env"))
    settings = load_yaml(resolve_path("config/settings.yaml"))
    sources = load_yaml(resolve_path("config/sources.yaml"))
    news = ingest_news(sources.get("news", []), settings)
    market = ingest_market(sources.get("market", []))
    onchain = ingest_onchain(sources.get("onchain", []))

    date_key = now_in_tz(settings["app"]["timezone"]).strftime("%Y-%m-%d")
    save_json(os.path.join(resolve_path(settings["app"]["raw_dir"]), f"news_{date_key}.json"), news)
    save_json(os.path.join(resolve_path(settings["app"]["raw_dir"]), f"market_{date_key}.json"), market)
    save_json(os.path.join(resolve_path(settings["app"]["raw_dir"]), f"onchain_{date_key}.json"), onchain)

    print(f"[ingest] news items: {len(news)}")
    print(f"[ingest] market sources: {len(market)}")
    print(f"[ingest] onchain sources: {len(onchain)}")


if __name__ == "__main__":
    main()
