from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable

import yaml
from dateutil import parser as date_parser
from dateutil import tz

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def load_yaml(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_json(path: str, payload: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=True, indent=2)


def resolve_path(*parts: str) -> str:
    return os.path.join(BASE_DIR, *parts)


def load_dotenv(path: str) -> None:
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw in f.readlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except Exception:
        return


def ensure_dirs(*dirs: str) -> None:
    for d in dirs:
        os.makedirs(d, exist_ok=True)


def now_in_tz(tz_name: str) -> datetime:
    zone = tz.gettz(tz_name)
    if zone is None:
        zone = tz.UTC
    return datetime.now(tz=zone)


def parse_dt(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return date_parser.parse(value)
    except Exception:
        return None


def within_lookback(dt: datetime | None, now: datetime, hours: int) -> bool:
    if dt is None:
        return False
    return dt >= now - timedelta(hours=hours)


def resolve_env_value(value: Any) -> Any:
    if isinstance(value, str) and value.startswith("env:"):
        env_key = value.split("env:", 1)[1]
        return os.environ.get(env_key, "")
    return value


def resolve_mapping_env(data: Dict[str, Any]) -> Dict[str, Any]:
    resolved = {}
    for k, v in (data or {}).items():
        resolved[k] = resolve_env_value(v)
    return resolved


def get_by_path(obj: Any, path: str, default: Any = "") -> Any:
    if not path:
        return default
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part, default)
        elif isinstance(cur, list):
            try:
                idx = int(part)
                cur = cur[idx]
            except Exception:
                return default
        else:
            return default
    return cur


def coerce_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]
