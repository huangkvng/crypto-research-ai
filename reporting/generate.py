import os
import sys
import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from llm import (
    generate as llm_generate,
    get_last_error,
)
from utils import resolve_path, load_yaml


def _read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _render_template(template: str, context: Dict[str, Any]) -> str:
    out = template
    for k, v in context.items():
        out = out.replace("{{" + k + "}}", str(v))
    return out


def _load_json(path: str) -> Any | None:
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _prev_date_str(date_str: str) -> str | None:
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").date()
        return (dt - timedelta(days=1)).strftime("%Y-%m-%d")
    except Exception:
        return None


def _extract_global(market_raw: List[Dict[str, Any]]) -> Dict[str, Any] | None:
    for src in market_raw:
        data = src.get("data")
        if not isinstance(data, dict):
            continue
        if src.get("source") == "CoinGecko Global" and "data" in data:
            return data.get("data", {})
        if "market_cap_percentage" in data:
            return data
        if "data" in data and isinstance(data.get("data"), dict) and "market_cap_percentage" in data["data"]:
            return data["data"]
    return None


def _classify_news(item: Dict[str, Any]) -> Dict[str, str]:
    title = (item.get("title") or "").lower()
    source = (item.get("source") or "").lower()
    text = f"{title} {source}"

    regulatory = ["sec", "cftc", "doj", "regulation", "regulatory", "bill", "senate", "court", "enforcement"]
    macro = ["fed", "ecb", "bank of england", "boe", "bis", "bls", "inflation", "cpi", "rate"]
    price = ["price", "sinks", "surge", "drops", "rally", "selloff", "stocks lower", "markets"]
    ecosystem = ["testnet", "launch", "roadmap", "protocol", "application layer", "upgrade"]
    sentiment = ["says", "predicts", "expects", "bullish", "bearish", "notes", "believes"]

    if any(k in text for k in regulatory):
        return {"tag": "Regulatory", "hardness": "hard"}
    if any(k in text for k in macro):
        return {"tag": "Macro", "hardness": "hard"}
    if any(k in text for k in price):
        return {"tag": "Price", "hardness": "hard"}
    if any(k in text for k in ecosystem):
        return {"tag": "Ecosystem", "hardness": "medium"}
    if any(k in text for k in sentiment):
        return {"tag": "Sentiment", "hardness": "soft"}
    return {"tag": "General", "hardness": "soft"}


def _build_evidence_items(
    argument_map: Dict[str, Any],
    settings: Dict[str, Any],
    news: List[Dict[str, Any]],
    snapshot: Dict[str, Any] | None = None,
) -> List[Dict[str, Any]]:
    if snapshot is None:
        snapshot = _market_snapshot(argument_map, settings)
    items: List[Dict[str, Any]] = []

    if snapshot.get("btc") and snapshot.get("eth"):
        btc = snapshot["btc"]
        eth = snapshot["eth"]
        items.append(
            {
                "title": (
                    f"Price action: BTC {btc['change_24h']} (24h), {btc['change_7d']} (7d), "
                    f"Vol {btc['volume_24h']}; ETH {eth['change_24h']} (24h), {eth['change_7d']} (7d), "
                    f"Vol {eth['volume_24h']}."
                ),
                "source": "Market data (CoinGecko)",
                "published": argument_map.get("date", ""),
                "url": "",
                "summary": "",
                "tag": "Price",
                "hardness": "hard",
            }
        )

    if snapshot.get("dominance") is not None:
        dom = snapshot["dominance"]
        change = snapshot.get("dominance_change", "n/a")
        items.append(
            {
                "title": f"BTC dominance: {dom} (Δ {change} vs yesterday).",
                "source": "Market data (CoinGecko Global)",
                "published": argument_map.get("date", ""),
                "url": "",
                "summary": "",
                "tag": "Flow",
                "hardness": "hard",
            }
        )

    if snapshot.get("tvl") is not None:
        tvl = snapshot["tvl"]
        change = snapshot.get("tvl_change", "n/a")
        items.append(
            {
                "title": f"DeFi TVL (Top-15): {tvl} (Δ {change} vs yesterday).",
                "source": "On-chain (DefiLlama)",
                "published": argument_map.get("date", ""),
                "url": "",
                "summary": "",
                "tag": "On-chain",
                "hardness": "hard",
            }
        )

    for item in news:
        meta = _classify_news(item)
        items.append(
            {
                "title": (item.get("title") or "").strip(),
                "url": (item.get("url") or "").strip(),
                "source": (item.get("source") or "").strip(),
                "published": (item.get("published") or "").strip(),
                "summary": (item.get("summary") or "").strip(),
                "tag": meta["tag"],
                "hardness": meta["hardness"],
            }
        )

    for idx, item in enumerate(items, start=1):
        item["id"] = f"E{idx}"
    return items


def _filter_evidence_layer1(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    core: List[Dict[str, Any]] = []
    etf_item: Dict[str, Any] | None = None
    for item in items:
        tag = (item.get("tag") or "").lower()
        title = (item.get("title") or "").lower()
        if tag in {"price", "flow", "on-chain"}:
            core.append(item)
            continue
        if etf_item is None and "etf" in title and tag == "regulatory":
            etf_item = item
    # keep only price/dominance/tvl in order, plus optional ETF
    filtered = core[:3]
    if etf_item:
        filtered.append(etf_item)
    # reindex evidence IDs
    for idx, item in enumerate(filtered, start=1):
        item = dict(item)
        item["id"] = f"E{idx}"
        filtered[idx - 1] = item
    return filtered


def _evidence_block(evidence: List[Dict[str, Any]]) -> str:
    lines = []
    for item in evidence:
        title = item.get("title", "")
        url = item.get("url", "")
        source = item.get("source", "")
        published = item.get("published", "")
        summary = item.get("summary", "")
        tag = item.get("tag", "General")
        hardness = item.get("hardness", "soft")
        hardness_code = {"hard": "H", "medium": "M", "soft": "S"}.get(hardness, "S")
        lines.append(f"- [{item['id']}][{hardness_code}][{tag}] {title} ({source}, {published})")
        if url:
            lines.append(f"  Source: {url}")
        if summary:
            lines.append(f"  Note: {summary[:200].strip()}")
    return "\n".join(lines)


def _truncate(text: str, max_chars: int) -> str:
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3] + "..."


def _sanitize_text(text: str) -> str:
    if not text:
        return ""
    # Remove CJK characters that sometimes leak from the model
    text = re.sub(r"[\u3400-\u4dbf\u4e00-\u9fff]", "", text)
    # Remove replacement characters
    text = text.replace("\ufffd", "")
    # Normalize evidence IDs: (E1) -> [E1]
    text = re.sub(r"\(E(\d+)\)", r"[E\1]", text)
    # Collapse excessive whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def _format_pct(value: Any) -> str:
    num = _safe_float(value)
    if num is None:
        return "n/a"
    return f"{num:+.2f}%"


def _format_price(value: Any) -> str:
    num = _safe_float(value)
    if num is None:
        return "n/a"
    if abs(num) >= 1:
        return f"${num:,.2f}"
    return f"${num:,.6f}"


def _format_compact_usd(value: Any, signed: bool = False) -> str:
    num = _safe_float(value)
    if num is None:
        return "n/a"
    abs_num = abs(num)
    sign = "+" if signed and num > 0 else ""
    if abs_num >= 1_000_000_000_000:
        return f"{sign}${num/1_000_000_000_000:.2f}T"
    if abs_num >= 1_000_000_000:
        return f"{sign}${num/1_000_000_000:.2f}B"
    if abs_num >= 1_000_000:
        return f"{sign}${num/1_000_000:.2f}M"
    if abs_num >= 1_000:
        return f"{sign}${num:,.0f}"
    return f"{sign}${num:.2f}"


def _extract_coingecko(market_raw: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    for src in market_raw:
        data = src.get("data")
        if isinstance(data, list) and data:
            return data
    return []


def _find_coin(coins: List[Dict[str, Any]], symbol_or_id: str) -> Dict[str, Any] | None:
    key = symbol_or_id.lower()
    for coin in coins:
        if str(coin.get("id", "")).lower() == key:
            return coin
        if str(coin.get("symbol", "")).lower() == key:
            return coin
    return None


def _market_snapshot(argument_map: Dict[str, Any], settings: Dict[str, Any]) -> Dict[str, Any]:
    market_raw = argument_map.get("market_raw", [])
    onchain_raw = argument_map.get("onchain_raw", [])
    app = settings.get("app", {})
    focus_assets = [a.lower() for a in app.get("focus_assets", [])]
    date_key = argument_map.get("date", "")

    coins = _extract_coingecko(market_raw)
    global_data = _extract_global(market_raw)
    snapshot: Dict[str, Any] = {}

    def _coin_snapshot(coin: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "price": _format_price(coin.get("current_price")),
            "change_24h": _format_pct(coin.get("price_change_percentage_24h")),
            "change_7d": _format_pct(coin.get("price_change_percentage_7d_in_currency")),
            "volume_24h": _format_compact_usd(coin.get("total_volume")),
            "high_24h": _format_price(coin.get("high_24h")),
            "low_24h": _format_price(coin.get("low_24h")),
            "market_cap": _format_compact_usd(coin.get("market_cap")),
        }

    if coins and focus_assets:
        for asset in focus_assets:
            coin = _find_coin(coins, asset)
            if coin:
                snapshot[asset] = _coin_snapshot(coin)

    # Dominance (from global data if available)
    if global_data and isinstance(global_data, dict):
        dom = global_data.get("market_cap_percentage", {}).get("btc")
        if dom is not None:
            snapshot["dominance"] = f"{dom:.2f}%"
            # Look back up to 10 days for previous dominance
            for i in range(1, 11):
                past_date = (datetime.strptime(date_key, "%Y-%m-%d").date() - timedelta(days=i)).strftime("%Y-%m-%d")
                prev_market = _load_json(resolve_path("data/raw", f"market_{past_date}.json")) or []
                prev_global = _extract_global(prev_market) or {}
                prev_dom = prev_global.get("market_cap_percentage", {}).get("btc")
                if prev_dom is not None:
                    delta = dom - float(prev_dom)
                    suffix = f" ({i}d change)" if i > 1 else ""
                    snapshot["dominance_change"] = f"{delta:+.2f}pp{suffix}"
                    break

    # On-chain / DeFi TVL snapshot
    chains = []
    for src in onchain_raw:
        if src.get("source") == "DefiLlama":
            data = src.get("data")
            if isinstance(data, list):
                chains = data
                break
    if chains:
        def _chain_name(item: Dict[str, Any]) -> str:
            for key in ("chain", "name", "gecko_id"):
                value = item.get(key)
                if value is None:
                    continue
                text = str(value).strip()
                if text and text.lower() != "none":
                    return text
            return "unknown"

        sorted_chains = sorted(chains, key=lambda c: _safe_float(c.get("tvl")) or 0.0, reverse=True)
        total_tvl = sum(_safe_float(c.get("tvl")) or 0.0 for c in sorted_chains[:15])
        top = sorted_chains[:3]
        snapshot["tvl"] = _format_compact_usd(total_tvl)
        snapshot["tvl_top"] = [
            {"name": _chain_name(c), "tvl": _format_compact_usd(c.get("tvl"))} for c in top
        ]

        # Look back up to 10 days for previous TVL
        for i in range(1, 11):
            past_date = (datetime.strptime(date_key, "%Y-%m-%d").date() - timedelta(days=i)).strftime("%Y-%m-%d")
            prev_onchain = _load_json(resolve_path("data/raw", f"onchain_{past_date}.json")) or []
            prev_chains = []
            for src in prev_onchain:
                if src.get("source") == "DefiLlama":
                    data = src.get("data")
                    if isinstance(data, list):
                        prev_chains = data
                        break
            if prev_chains:
                prev_sorted = sorted(prev_chains, key=lambda c: _safe_float(c.get("tvl")) or 0.0, reverse=True)
                prev_total = sum(_safe_float(c.get("tvl")) or 0.0 for c in prev_sorted[:15])
                if prev_total:
                    delta = (total_tvl - prev_total) / prev_total * 100.0
                    suffix = f" ({i}d Δ)" if i > 1 else ""
                    snapshot["tvl_change"] = f"{delta:+.2f}%{suffix}"
                    break

    # Extract Funding and OI from market_raw
    funding_data = next((m for m in market_raw if m["source"] == "Binance Funding"), None)
    oi_data = next((m for m in market_raw if m["source"] == "Binance OI"), None)
    if funding_data and funding_data.get("data"):
        fr = _safe_float(funding_data["data"].get("lastFundingRate"))
        if fr is not None:
            snapshot["funding_rate"] = f"{fr * 100:.4f}%"
    if oi_data and oi_data.get("data"):
        oi = _safe_float(oi_data["data"].get("openInterest"))
        if oi is not None:
            snapshot["open_interest"] = _format_compact_usd(oi)

    # Extract Stablecoin Net Flow from onchain_raw
    stable_src = next((o for o in onchain_raw if o["source"] == "DefiLlama Stablecoins"), None)
    if stable_src and stable_src.get("data"):
        # List of dicts with 'totalCirculatingUSD' -> 'peggedUSD'
        history = stable_src["data"]
        if isinstance(history, list) and len(history) >= 2:
            current = history[-1].get("totalCirculatingUSD", {})
            prev = history[-2].get("totalCirculatingUSD", {})
            current_mcap = _safe_float(current.get("peggedUSD"))
            prev_mcap = _safe_float(prev.get("peggedUSD"))
            if current_mcap and prev_mcap:
                net_flow = current_mcap - prev_mcap
                snapshot["stablecoin_marketcap"] = _format_compact_usd(current_mcap)
                snapshot["stablecoin_net_flow"] = _format_compact_usd(net_flow, signed=True)

    # Risk regime heuristic
    btc = snapshot.get("btc")
    eth = snapshot.get("eth")
    regime = "Neutral"
    try:
        if btc and eth:
            btc_24 = float(str(btc["change_24h"]).replace("%", ""))
            eth_24 = float(str(eth["change_24h"]).replace("%", ""))
            btc_7d = float(str(btc["change_7d"]).replace("%", ""))
            eth_7d = float(str(eth["change_7d"]).replace("%", ""))
            
            # Simple heuristic
            if btc_24 > 3 and eth_24 > 3:
                regime = "Risk-on"
            elif btc_24 < -3 and eth_24 < -3:
                regime = "Risk-off"
            elif btc_24 > 1 and eth_24 > 1 and btc_7d > 0:
                regime = "Cautious Bullish"
            elif btc_24 < -1 and eth_24 < -1 and btc_7d < 0:
                regime = "Cautious Bearish"
    except (ValueError, KeyError, TypeError):
        pass
    snapshot["risk_regime"] = regime

    return snapshot


def _summarize_market(
    argument_map: Dict[str, Any],
    settings: Dict[str, Any],
    snapshot: Dict[str, Any] | None = None,
) -> str:
    if snapshot is None:
        snapshot = _market_snapshot(argument_map, settings)
    lines: List[str] = []

    btc = snapshot.get("btc")
    eth = snapshot.get("eth")
    if btc:
        lines.append(
            f"BTC: {btc['price']} ({btc['change_24h']} 24h, {btc['change_7d']} 7d), "
            f"Vol 24h {btc['volume_24h']}, 24h H/L {btc['high_24h']} / {btc['low_24h']}"
        )
    if eth:
        lines.append(
            f"ETH: {eth['price']} ({eth['change_24h']} 24h, {eth['change_7d']} 7d), "
            f"Vol 24h {eth['volume_24h']}, 24h H/L {eth['high_24h']} / {eth['low_24h']}"
        )

    dom = snapshot.get("dominance")
    if dom:
        change = snapshot.get("dominance_change", "n/a")
        lines.append(f"BTC Dominance: {dom} (Δ {change} vs yesterday)")

    tvl = snapshot.get("tvl")
    if tvl:
        change = snapshot.get("tvl_change", "n/a")
        top = snapshot.get("tvl_top", [])
        if top:
            top_str = ", ".join(f"{t['name']}: {t['tvl']}" for t in top)
            lines.append(f"DeFi TVL Top Chains: {top_str}")
        lines.append(f"DeFi TVL (Top-15): {tvl} (Δ {change} vs yesterday)")

    funding = snapshot.get("funding_rate", "unavailable")
    oi = snapshot.get("open_interest", "unavailable")
    lines.append(f"Funding/OI: {funding} / {oi}")
    
    stable_mcap = snapshot.get("stablecoin_marketcap", "unavailable")
    stable_flow = snapshot.get("stablecoin_net_flow", "n/a")
    lines.append(f"Stablecoin MarketCap: {stable_mcap} (Δ {stable_flow} 24h)")
    
    lines.append(f"Risk regime: {snapshot.get('risk_regime', 'Neutral')}")

    return "\n".join(f"- {line}" for line in lines)


def _evidence_brief(evidence: List[Dict[str, Any]]) -> str:
    lines = []
    for item in evidence:
        title = item.get("title", "")
        source = item.get("source", "")
        published = item.get("published", "")
        tag = item.get("tag", "General")
        hardness = item.get("hardness", "soft")
        hardness_code = {"hard": "H", "medium": "M", "soft": "S"}.get(hardness, "S")
        line = f"{item['id']}[{hardness_code}][{tag}]: {title} ({source}, {published})"
        lines.append(line)
    return "\n".join(lines)


def _format_list(items: List[str]) -> str:
    clean = [i.strip() for i in items if isinstance(i, str) and i.strip()]
    if not clean:
        return ""
    return "\n".join(f"- {item}" for item in clean)


def _format_scenarios(items: List[Dict[str, Any]], valid_ids: List[str] | None = None) -> str:
    clean: List[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        scenario = _sanitize_text(str(item.get("scenario", "")).strip())
        because = _sanitize_text(str(item.get("because", "")).strip())
        short_term = _sanitize_text(str(item.get("short_term", "")).strip())
        long_term = _sanitize_text(str(item.get("long_term", "")).strip())
        trigger = _sanitize_text(str(item.get("trigger", "")).strip())
        confirm = _sanitize_text(str(item.get("confirm", "")).strip())
        evidence_ids = item.get("evidence_ids", [])
        
        valid_evidence = []
        if isinstance(evidence_ids, list):
            for eid in evidence_ids:
                if isinstance(eid, str):
                    eid = eid.strip()
                    if eid:
                        if valid_ids is not None:
                            if eid in valid_ids:
                                valid_evidence.append(eid)
                        else:
                            valid_evidence.append(eid)
        
        tokens = " ".join(f"[{eid}]" for eid in valid_evidence)
        
        line = (
            f"Scenario: {scenario} "
            f"Because: {because} "
            f"Short-term impact: {short_term} "
            f"Long-term impact: {long_term} "
            f"Trigger: {trigger} "
            f"Confirm: {confirm} "
            f"{tokens}"
        ).strip()
        if line:
            clean.append(line)
    if not clean:
        return ""
    return "\n".join(f"- {item}" for item in clean)


def _strip_evidence_tokens(text: str) -> str:
    text = re.sub(r"\[E\d+\]", "", text)
    text = re.sub(r"\bE\d+\b", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _clean_scenario_text(text: str) -> str:
    text = re.sub(r"^Scenario\s*\d+\s*:\s*", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"\bscenario\s*:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\btrigger\s*:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bconfirm\s*:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\[\s*\]", "", text)
    return text.strip()


def _default_trigger_lines(snapshot: Dict[str, Any]) -> List[str]:
    btc = snapshot.get("btc")
    if btc:
        low = btc.get("low_24h", "n/a")
        vol = btc.get("volume_24h", "n/a")
        return [
            f"Trigger: BTC closes below {low} (24h low).",
            f"Confirm: Daily close below {low} with 24h volume above {vol}.",
        ]
    return [
        "Trigger: downside follow-through after a risk-off session.",
        "Confirm: consecutive red closes with rising volume.",
    ]


def _ensure_scenario_structure(text: str, snapshot: Dict[str, Any]) -> str:
    text = _clean_scenario_text(text)
    trigger, confirm = _default_trigger_lines(snapshot)
    # Normalize by extracting fields if present
    def _extract(label: str, source: str) -> str:
        match = re.search(rf"{label}\s*(.*?)(?=(Because:|Short-term impact:|Long-term impact:|Trigger:|Confirm:|$))", source, re.IGNORECASE)
        return match.group(1).strip() if match else ""

    scenario = _extract("Scenario:", text)
    because = _extract("Because:", text)
    short_term = _extract("Short-term impact:", text)
    long_term = _extract("Long-term impact:", text)

    if not scenario:
        scenario = text.split(".")[0].strip() or "insufficient data"
    if not because:
        because = "insufficient data"
    if not short_term:
        short_term = "insufficient data"
    if not long_term:
        long_term = "insufficient data"

    return (
        f"Scenario: {scenario} "
        f"Because: {because} "
        f"Short-term impact: {short_term} "
        f"Long-term impact: {long_term} "
        f"{trigger} {confirm}"
    )


def _enforce_evidence_ids(
    scenarios: List[str],
    evidence_ids: List[str],
    hard_ids: List[str],
    snapshot: Dict[str, Any],
) -> List[str]:
    if not evidence_ids:
        return scenarios
    valid = set(evidence_ids)
    ensured: List[str] = []
    for idx, scenario in enumerate(scenarios):
        scenario = _ensure_scenario_structure(scenario, snapshot)
        scenario = re.sub(r"\bE(\d+)\b", r"[E\1]", scenario)
        existing_tokens = re.findall(r"\[E\d+\]", scenario)
        existing_ids = [t.strip("[]") for t in existing_tokens if t.strip("[]") in valid]
        # remove evidence tokens from text, we'll append clean list
        base = _strip_evidence_tokens(scenario)

        deduped: List[str] = []
        for eid in existing_ids:
            if eid not in deduped:
                deduped.append(eid)

        # ensure at least one hard evidence
        if hard_ids and not any(eid in hard_ids for eid in deduped):
            deduped.append(hard_ids[idx % len(hard_ids)])

        # ensure at least two evidence ids
        while len(deduped) < 2:
            deduped.append(evidence_ids[(idx + len(deduped)) % len(evidence_ids)])

        # limit to 3 evidence ids to keep text clean
        deduped = deduped[:3]
        tokens = " ".join(f"[{eid}]" for eid in deduped)
        ensured.append(f"{base} {tokens}".strip())
    return ensured


def _extract_json(text: str) -> Dict[str, Any] | None:
    if not text:
        return None
    cleaned = text.strip()
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.S).strip()
    if "```" in cleaned:
        cleaned = re.sub(r"```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    snippet = cleaned[start : end + 1]
    try:
        return json.loads(snippet)
    except Exception:
        try:
            data = ast.literal_eval(snippet)
            if isinstance(data, dict):
                return data
        except Exception:
            return None
    return None


def _split_lines(value: str) -> List[str]:
    parts = []
    for line in value.replace(";", "\n").splitlines():
        line = line.strip().lstrip("-").strip()
        if line:
            parts.append(line)
    return parts


def _item_to_text(item: Any) -> str:
    if item is None:
        return ""
    if isinstance(item, dict):
        label = item.get("name") or item.get("action") or item.get("title") or item.get("label")
        desc = item.get("description") or item.get("detail") or item.get("rationale")
        if label and desc:
            return f"{label}: {desc}"
        if desc:
            return str(desc).strip()
        if label:
            return str(label).strip()
        parts = []
        for k, v in item.items():
            if v is None:
                continue
            text = str(v).strip()
            if not text:
                continue
            parts.append(f"{k}: {text}")
            if len(parts) >= 3:
                break
        return "; ".join(parts)
    if isinstance(item, str):
        return item.strip()
    return str(item).strip()


def _normalize_list(value: Any, min_items: int = 0) -> List[str]:
    items: List[str] = []
    if isinstance(value, list):
        for v in value:
            text = _item_to_text(v)
            if text:
                items.append(text)
    elif isinstance(value, str):
        items = _split_lines(value)
    else:
        text = _item_to_text(value)
        if text:
            items.append(text)
    if len(items) < min_items:
        items.extend(["insufficient data"] * (min_items - len(items)))
    return items


def _normalize_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    main_thesis = payload.get("main_thesis") or payload.get("thesis") or payload.get("summary") or ""
    invalidation = payload.get("invalidation") or payload.get("invalidations") or ""
    scenarios = payload.get("scenarios") or payload.get("scenario") or []
    risks = payload.get("risks") or payload.get("risk") or []
    actions = payload.get("actions") or payload.get("action") or []

    normalized = {
        "main_thesis": _sanitize_text(str(main_thesis).strip()),
        "invalidation": _sanitize_text(str(invalidation).strip()),
        "scenarios": scenarios if isinstance(scenarios, list) else [],
        "risks": _normalize_list(risks, min_items=0),
        "actions": _normalize_list(actions, min_items=0),
    }
    normalized["risks"] = [_sanitize_text(x) for x in normalized["risks"]]
    normalized["actions"] = [_sanitize_text(x) for x in normalized["actions"]]
    return normalized


def _normalize_main_thesis(text: str) -> str:
    return _sanitize_text(text)


def _extract_label(text: str, label: str, stop_labels: List[str]) -> str:
    stops = "|".join(re.escape(l) for l in stop_labels)
    pattern = rf"{re.escape(label)}\s*(.*?)(?=({stops})|$)"
    match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
    return match.group(1).strip() if match else ""


def _main_thesis_needs_retry(text: str) -> bool:
    cleaned = _sanitize_text(text)
    required = ["Observation:", "Interpretation:", "Limitation:"]
    if not all(re.search(re.escape(k), cleaned, re.IGNORECASE) for k in required):
        return True
    obs = _extract_label(cleaned, "Observation:", ["Interpretation:", "Limitation:"])
    interp = _extract_label(cleaned, "Interpretation:", ["Limitation:"])
    limit = _extract_label(cleaned, "Limitation:", [])
    if "insufficient data" in obs.lower() or "insufficient data" in interp.lower():
        # Relaxed: allow insufficient data if it's true, but we prefer evidence
        pass 
    if "insufficient data" in limit.lower():
        keywords = ["funding", "oi", "flow", "stablecoin", "positioning", "liquidity", "macro"]
        if not any(k in limit.lower() for k in keywords):
            return True
    
    # Check for evidence IDs in the whole thesis — accept both [E1] and (E1) formats
    evidence_count = len(re.findall(r"[\[\(]E\d+[\]\)]", cleaned))
    if evidence_count < 1:
        return True
    return False


def _invalidation_needs_retry(text: str) -> bool:
    cleaned = _sanitize_text(text)
    if not cleaned or len(cleaned.split()) < 3:
        return True
    if "insufficient data" in cleaned.lower():
        return True
    return False


def _scenario_needs_retry(
    s: Any,
    hard_ids: List[str],
    valid_ids: List[str],
) -> bool:
    if not isinstance(s, dict):
        return True
    required = ["scenario", "because", "short_term", "long_term", "trigger", "confirm", "evidence_ids"]
    if any(k not in s for k in required):
        return True
    scenario = _sanitize_text(str(s.get("scenario", "")).strip())
    because = _sanitize_text(str(s.get("because", "")).strip())
    short_term = _sanitize_text(str(s.get("short_term", "")).strip())
    long_term = _sanitize_text(str(s.get("long_term", "")).strip())
    trigger = _sanitize_text(str(s.get("trigger", "")).strip())
    confirm = _sanitize_text(str(s.get("confirm", "")).strip())
    if not scenario or not because or not short_term or not long_term or not trigger or not confirm:
        return True
    evidence_ids = s.get("evidence_ids", [])
    if not isinstance(evidence_ids, list) or len(evidence_ids) < 1:
        return True
    clean_ids: List[str] = []
    for eid in evidence_ids:
        if not isinstance(eid, str):
            return True
        eid = eid.strip()
        if not eid or not re.fullmatch(r"E\d+", eid):
            return True
        clean_ids.append(eid)
    if valid_ids and any(eid not in valid_ids for eid in clean_ids):
        return True
    return False


def _actions_need_retry(actions: List[str]) -> bool:
    if not isinstance(actions, list) or len(actions) < 3:
        return True
    for action in actions:
        if not isinstance(action, str):
            return True
        text = action.strip()
        if not text:
            return True
        if len(text.split()) < 2:
            return True
    return False


def _payload_needs_retry(
    payload: Dict[str, Any],
    hard_ids: List[str],
    valid_ids: List[str],
) -> str | None:
    scenario_texts: List[str] = []
    scenarios = payload.get("scenarios", [])
    if isinstance(scenarios, list):
        for s in scenarios:
            if isinstance(s, dict):
                scenario_texts.extend(str(v) for v in s.values())
            else:
                scenario_texts.append(str(s))
    joined_text = " ".join(
        [
            str(payload.get("main_thesis", "")),
            str(payload.get("invalidation", "")),
            " ".join(scenario_texts),
            " ".join(payload.get("risks", []) if isinstance(payload.get("risks", []), list) else []),
            " ".join(payload.get("actions", []) if isinstance(payload.get("actions", []), list) else []),
        ]
    ).lower()
    if "no evidence" in joined_text or "no-evidence" in joined_text:
        return "no_evidence_phrase"
    main = str(payload.get("main_thesis", ""))
    if _main_thesis_needs_retry(main):
        return "main_thesis_missing_reasoning"
    if not isinstance(scenarios, list) or len(scenarios) < 3:
        return "scenarios_missing"
    for s in scenarios:
        if _scenario_needs_retry(
            s,
            hard_ids,
            valid_ids,
        ):
            return "scenario_missing_reasoning"
    invalidation = str(payload.get("invalidation", ""))
    if _invalidation_needs_retry(invalidation):
        return "invalidation_missing_condition"
    actions = payload.get("actions", [])
    if _actions_need_retry(actions if isinstance(actions, list) else []):
        return "actions_not_checklist"
    return None


def _payload_is_valid(
    payload: Dict[str, Any],
    hard_ids: List[str],
    valid_ids: List[str],
) -> bool:
    return (
        _payload_needs_retry(
            payload,
            hard_ids,
            valid_ids,
        )
        is None
    )


def _build_repair_prompt(
    market_context: str,
    evidence_brief: str,
    hard_ids: List[str],
    previous_output: str,
    reason: str,
    settings: Dict[str, Any],
) -> str:
    app = settings.get("app", {})
    max_chars = int(app.get("prompt_max_chars", 6000))
    market_context = _truncate(market_context, max_chars // 3)
    evidence_brief = _truncate(evidence_brief, max_chars // 2)
    hard_list = ", ".join(hard_ids) if hard_ids else "none"

    return (
        "Your previous output did not meet requirements. Fix it.\n"
        f"Failure reason: {reason}.\n"
        "Return ONLY valid JSON. No markdown, no extra text, no <think>.\n\n"
        "Required JSON schema:\n"
        "{\n"
        "  \"main_thesis\": \"string\",\n"
        "  \"scenarios\": [\n"
        "    {\n"
        "      \"scenario\": \"string\",\n"
        "      \"because\": \"string\",\n"
        "      \"short_term\": \"string\",\n"
        "      \"long_term\": \"string\",\n"
        "      \"trigger\": \"string\",\n"
        "      \"confirm\": \"string\",\n"
        "      \"evidence_ids\": [\"E1\", \"E3\"]\n"
        "    }\n"
        "  ],\n"
        "  \"invalidation\": \"string\",\n"
        "  \"risks\": [\"string\", \"string\", \"string\"],\n"
        "  \"actions\": [\"string\", \"string\", \"string\"]\n"
        "}\n\n"
        "=== FIX THESE ISSUES ===\n"
        "- Main thesis MUST have: Observation: ... Interpretation: ... Limitation: ...\n"
        "- Observation and Interpretation MUST cite evidence IDs [E1], [E3], etc.\n"
        "- Use SPECIFIC price levels from market data (e.g., $70,434, $68,096) in scenario triggers.\n"
        "- Across all 3 scenarios, cite at least 2 DIFFERENT news items (E4 or higher).\n"
        "- Risks must identify real dangers (liquidation cascades, regulatory shock), NOT just 'data unavailable'.\n"
        "- Actions must be 'If [condition]: [action]' format with specific price/volume thresholds.\n"
        "- Invalidation must have a testable price level or measurable event.\n\n"
        "=== EXAMPLES ===\n"
        "Example main_thesis:\n"
        "\"Observation: BTC +4.7% to $70,275 and ETH +6.4% to $2,089 (24h) with DeFi TVL rising 3.3% "
        "to $92.9B [E1][E3]. Funding rates are neutral at 0.01% with OI at $15.4B [E1]. "
        "Interpretation: Short-term momentum is risk-on as price action and on-chain flows improve; "
        "leverage is contained per funding data [E1][E3][E4]. "
        "Limitation: Exchange net flows and order book depth data are unavailable; "
        "short-term liquidation clusters cannot be precisely identified.\"\n\n"
        "=== MARKET CONTEXT ===\n" + market_context + "\n\n"
        "=== EVIDENCE ===\n" + evidence_brief + "\n\n"
        "=== PREVIOUS OUTPUT (fix this) ===\n" + previous_output
    )


def _normalize_actions(actions: List[str]) -> List[str]:
    normalized = []
    for action in actions:
        if not action:
            continue
        text = _sanitize_text(str(action).strip())
        normalized.append(text)
    return normalized


def _normalize_invalidation(text: str, snapshot: Dict[str, Any]) -> str:
    cleaned = _sanitize_text(text)
    if not cleaned or cleaned.lower().startswith("no specific invalidation") or len(cleaned) < 10:
        return "The thesis is invalidated if trend reversal is confirmed and new information contradicts it."
    return cleaned


def _fallback_report(argument_map: Dict[str, Any], settings: Dict[str, Any]) -> str:
    date = argument_map["date"]
    top_news = argument_map.get("top_news", [])
    snapshot = _market_snapshot(argument_map, settings)
    market_context = _summarize_market(argument_map, settings, snapshot)
    evidence_items = _build_evidence_items(argument_map, settings, top_news, snapshot)

    risk_regime = snapshot.get("risk_regime", "Neutral")
    btc = snapshot.get("btc", {})
    eth = snapshot.get("eth", {})

    # Build data-driven main thesis from actual numbers
    btc_chg = btc.get("change_24h", "n/a")
    eth_chg = eth.get("change_24h", "n/a")
    tvl = snapshot.get("tvl", "n/a")
    tvl_chg = snapshot.get("tvl_change", "n/a")
    dom = snapshot.get("dominance", "n/a")

    main_thesis = (
        f"Observation: BTC {btc_chg} (24h) and ETH {eth_chg} (24h); "
        f"BTC dominance at {dom}; DeFi TVL {tvl} (Δ {tvl_chg}) [E1][E2][E3]. "
        f"Interpretation: Market is in a {risk_regime} regime — "
    )
    if risk_regime == "Risk-on":
        main_thesis += "price action and on-chain flows suggest short-term strength [E1][E3]. "
    elif risk_regime == "Risk-off":
        main_thesis += "weakening price action and declining on-chain flows signal caution [E1][E3]. "
    else:
        main_thesis += "mixed signals across price and on-chain metrics warrant a wait-and-see stance [E1][E3]. "
    main_thesis += "Limitation: Funding/OI, stablecoin net flow, and positioning data are unavailable — leverage and liquidity risks cannot be assessed."

    # Data-driven scenarios with actual price levels
    btc_high = btc.get("high_24h", "recent high")
    btc_low = btc.get("low_24h", "recent low")
    btc_vol = btc.get("volume_24h", "current volume")

    scenarios = (
        f"- Scenario: Upside continuation Because: BTC {btc_chg} (24h) with "
        f"volume at {btc_vol} and TVL {tvl} [E1][E3] "
        f"Short-term impact: BTC/ETH test {btc_high} if volume sustains "
        f"Long-term impact: Trend continuation if macro backdrop remains supportive "
        f"Trigger: BTC closes above {btc_high} "
        f"Confirm: Daily close above {btc_high} with volume exceeding {btc_vol} [E1] [E3]\n"
        f"- Scenario: Range-bound consolidation Because: Moderate momentum with mixed on-chain signals [E1][E2] "
        f"Short-term impact: BTC oscillates between {btc_low} and {btc_high} "
        f"Long-term impact: Sideways action until a catalyst forces directional move "
        f"Trigger: BTC fails to break above {btc_high} or below {btc_low} "
        f"Confirm: 24h volume contracts below {btc_vol} with no catalyst [E1] [E2]\n"
        f"- Scenario: Downside breakdown Because: Adverse macro or regulatory event; "
        f"volume decline signals exhaustion [E1][E3] "
        f"Short-term impact: BTC drops below {btc_low} toward next support "
        f"Long-term impact: Trend reversal if weekly close confirms below {btc_low} "
        f"Trigger: BTC closes below {btc_low} "
        f"Confirm: Daily close below {btc_low} with volume above {btc_vol} [E1] [E3]"
    )

    invalidation = (
        f"Thesis invalidated if BTC reverses through {btc_low} "
        f"(for bullish) or {btc_high} (for bearish) on elevated volume, "
        f"or if funding/OI data reveals extreme positioning counter to the thesis."
    )

    risks = (
        f"- Leveraged liquidation risk: Funding/OI data is unavailable — hidden leverage could trigger cascading liquidations\n"
        f"- Regulatory headline risk: Unexpected enforcement actions or policy changes could shock prices\n"
        f"- Liquidity risk: Stablecoin flow data unavailable — large outflows could reduce market depth"
    )

    actions = (
        f"- If BTC holds above {btc_low}: maintain current exposure, set stop-loss at {btc_low}\n"
        f"- If BTC breaks above {btc_high} with volume > {btc_vol}: consider adding to position\n"
        f"- If BTC closes below {btc_low}: reduce exposure and reassess thesis"
    )

    context = {
        "date": date,
        "market_context": market_context,
        "main_thesis": main_thesis,
        "evidence_list": _evidence_block(evidence_items),
        "scenarios": scenarios,
        "invalidation": invalidation,
        "risks": risks,
        "actions": actions,
        "disclaimer": settings["app"]["disclaimer"],
    }

    template = _read_text(resolve_path("prompts/report_template.md"))
    return _render_template(template, context)


def _fallback_checklist(argument_map: Dict[str, Any], settings: Dict[str, Any]) -> str:
    template = _read_text(resolve_path("prompts/checklist_template.md"))
    return _render_template(template, {"date": argument_map["date"], "disclaimer": settings["app"]["disclaimer"]})


def _build_prompt(
    market_context: str,
    evidence_brief: str,
    hard_ids: List[str],
    settings: Dict[str, Any],
) -> str:
    app = settings.get("app", {})
    max_chars = int(app.get("prompt_max_chars", 6000))

    market_context = _truncate(market_context, max_chars // 3)
    evidence_brief = _truncate(evidence_brief, max_chars // 2)
    hard_list = ", ".join(hard_ids) if hard_ids else "none"

    return (
        "You are a crypto market analyst producing a daily briefing. "
        "Follow the analysis structure without imitating any individual's voice.\n"
        "Return ONLY valid JSON. No markdown, no extra text, no <think>.\n\n"
        "Required JSON schema:\n"
        "{\n"
        "  \"main_thesis\": \"string\",\n"
        "  \"scenarios\": [\n"
        "    {\n"
        "      \"scenario\": \"string\",\n"
        "      \"because\": \"string\",\n"
        "      \"short_term\": \"string\",\n"
        "      \"long_term\": \"string\",\n"
        "      \"trigger\": \"string\",\n"
        "      \"confirm\": \"string\",\n"
        "      \"evidence_ids\": [\"E1\", \"E3\"]\n"
        "    }\n"
        "  ],\n"
        "  \"invalidation\": \"string\",\n"
        "  \"risks\": [\"string\", \"string\", \"string\"],\n"
        "  \"actions\": [\"string\", \"string\", \"string\"]\n"
        "}\n\n"
        "=== RULES ===\n"
        "1. Write in English, concise and clear.\n"
        "2. main_thesis MUST have three labeled parts: Observation: ... Interpretation: ... Limitation: ...\n"
        "   - Observation and Interpretation MUST each cite evidence IDs (e.g., [E1][E3]).\n"
        "   - Observation should state concrete data points (actual prices, % changes, volumes).\n"
        "   - Interpretation should explain what the data means for market direction.\n"
        "   - Limitation should state what data is missing and what risk that creates.\n"
        "3. Provide EXACTLY 3 scenarios (bullish, neutral, bearish).\n"
        "   - Each scenario MUST use SPECIFIC price levels from the market data as triggers (e.g., $70,434, $68,096).\n"
        "   - Each scenario MUST cite at least 2 evidence_ids.\n"
        "   - Across all 3 scenarios, you MUST cite at least 2 DIFFERENT news evidence items (E4 or higher).\n"
        "   - 'trigger' = the price level or event that activates the scenario.\n"
        "   - 'confirm' = what confirms the scenario is playing out (must differ from trigger).\n"
        "4. invalidation must be a testable condition with a specific price level or measurable event.\n"
        "5. risks: 3 real market risks. Do NOT just say 'data unavailable'. "
        "Identify actual dangers (e.g., liquidation cascades, regulatory shock, correlation breakdown).\n"
        "6. actions: 3 decision-criteria items with specific thresholds. "
        "Format as 'If [condition]: [action]' (e.g., 'If BTC closes below $68,096: reduce position by 50%').\n"
        "7. If data is insufficient, still return JSON and say \"insufficient data\" in the Limitation.\n"
        "8. Use only evidence IDs listed below.\n\n"
        "=== MARKET CONTEXT ===\n" + market_context + "\n\n"
        "=== EVIDENCE (IDs with tags) ===\n" + evidence_brief + "\n\n"
        "=== EXAMPLES ===\n"
        "Example main_thesis:\n"
        "\"Observation: BTC +4.7% to $70,275 and ETH +6.4% to $2,089 (24h) with DeFi TVL rising 3.3% "
        "to $92.9B [E1][E3]. Funding rates are neutral at 0.01% with OI at $15.4B [E1]. "
        "Interpretation: Short-term momentum is risk-on as price action and on-chain flows improve; "
        "leverage is contained per funding data [E1][E3][E4]. "
        "Limitation: Exchange net flows and order book depth data are unavailable; "
        "short-term liquidation clusters cannot be precisely identified.\"\n\n"
        "Example scenario:\n"
        "{\"scenario\": \"Upside continuation toward $70,434\", "
        "\"because\": \"BTC +4.7% with volume at $43.8B and TVL +3.3%; "
        "institutional demand rising per E4\", "
        "\"short_term\": \"BTC tests $70,434 (24h high) if volume sustains above $40B\", "
        "\"long_term\": \"Trend targets $72,000 if weekly close confirms above $70,434\", "
        "\"trigger\": \"BTC closes above $70,434\", "
        "\"confirm\": \"Daily close above $70,434 with 24h volume exceeding $43.8B\", "
        "\"evidence_ids\": [\"E1\", \"E3\", \"E4\"]}\n\n"
        "Example action:\n"
        "\"If BTC holds above $68,713 (24h low): maintain exposure, set stop-loss at $68,713\"\n"
    )


def generate_outputs(
    argument_map: Dict[str, Any],
    settings: Dict[str, Any],
    allow_fallback_on_failure: bool = False,
) -> Dict[str, str]:
    app = settings.get("app", {})
    top_news = argument_map.get("top_news", [])
    snapshot = _market_snapshot(argument_map, settings)
    market_context = _summarize_market(argument_map, settings, snapshot)
    evidence_items = _build_evidence_items(argument_map, settings, top_news, snapshot)
    evidence_list = _evidence_block(evidence_items)
    evidence_ids = [e["id"] for e in evidence_items]
    hard_ids = [e["id"] for e in evidence_items if e.get("hardness") == "hard"]
    evidence_brief = _evidence_brief(evidence_items)

    prompt = _build_prompt(market_context, evidence_brief, hard_ids, settings)
    text = llm_generate(prompt, settings)
    payload = _extract_json(text or "")

    # Retry if the model output is missing reasoning/structure
    retry_max = int(app.get("llm_retry", 0))
    attempt = 0
    while retry_max > 0:
        reason = None
        if payload is None:
            reason = "invalid_json"
        else:
            reason = _payload_needs_retry(
                payload,
                hard_ids,
                evidence_ids,
            )
        if not reason:
            break
        attempt += 1
        if attempt > retry_max:
            break
        repair_prompt = _build_repair_prompt(
            market_context, evidence_brief, hard_ids, text or "", reason, settings
        )
        text = llm_generate(repair_prompt, settings)
        payload = _extract_json(text or "")

    if app.get("llm_log_raw"):
        raw_dir = resolve_path(app.get("llm_raw_dir", "data/cleaned"))
        os.makedirs(raw_dir, exist_ok=True)
        raw_path = os.path.join(raw_dir, f"llm_raw_{argument_map.get('date', 'latest')}.txt")
        with open(raw_path, "w", encoding="utf-8") as f:
            if text:
                f.write(text)
            else:
                f.write("[EMPTY]\n")
                err = get_last_error()
                if err:
                    f.write(f"[ERROR] {err}\n")

    if payload is None:
        if allow_fallback_on_failure:
            report = _fallback_report(argument_map, settings)
            checklist = _fallback_checklist(argument_map, settings)
            return {"report": report, "checklist": checklist}
        raise ValueError("LLM output is not valid JSON. See llm_raw log.")

    if not _payload_is_valid(
        payload,
        hard_ids,
        evidence_ids,
    ):
        if allow_fallback_on_failure:
            report = _fallback_report(argument_map, settings)
            checklist = _fallback_checklist(argument_map, settings)
            return {"report": report, "checklist": checklist}
        raise ValueError("LLM output failed strict validation. See llm_raw log.")

    payload = _normalize_payload(payload)

    scenario_items = payload.get("scenarios", [])
    scenarios = _format_scenarios(scenario_items if isinstance(scenario_items, list) else [], valid_ids=evidence_ids)
    risks = _format_list(payload.get("risks", []))
    actions = _format_list(_normalize_actions(payload.get("actions", [])))
    invalidation = _normalize_invalidation(payload.get("invalidation", ""), snapshot)
    main_thesis = _normalize_main_thesis(payload.get("main_thesis", ""))

    if not scenarios or not risks or not actions:
        report = _fallback_report(argument_map, settings)
        checklist = _fallback_checklist(argument_map, settings)
        return {"report": report, "checklist": checklist}

    context = {
        "date": argument_map.get("date", ""),
        "market_context": market_context,
        "main_thesis": main_thesis,
        "evidence_list": evidence_list,
        "scenarios": scenarios,
        "invalidation": invalidation,
        "risks": risks,
        "actions": actions,
        "disclaimer": settings["app"]["disclaimer"],
    }

    report_template = _read_text(resolve_path("prompts/report_template.md"))
    report = _render_template(report_template, context)
    
    # Build the checklist from generated actions
    # actions is a multi-line string like "- action1\n- action2\n- action3"
    action_lines = [line.strip() for line in actions.split("\n") if line.strip()]
    if not action_lines:
        checklist = _fallback_checklist(argument_map, settings)
    else:
        checklist_lines = [f"# Decision Checklist ({argument_map.get('date', '')})", ""]
        checklist_lines.extend(action_lines)
        checklist_lines.append("")
        checklist_lines.append("---")
        checklist_lines.append(settings["app"]["disclaimer"])
        checklist = "\n".join(checklist_lines)

    return {"report": report, "checklist": checklist}


def save_outputs(outputs: Dict[str, str], settings: Dict[str, Any], date_key: str) -> Dict[str, str]:
    out_dir = resolve_path(settings["app"]["output_dir"])
    os.makedirs(out_dir, exist_ok=True)
    report_path = os.path.join(out_dir, f"report_{date_key}.md")
    checklist_path = os.path.join(out_dir, f"checklist_{date_key}.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(outputs["report"])
    with open(checklist_path, "w", encoding="utf-8") as f:
        f.write(outputs["checklist"])
    return {"report": report_path, "checklist": checklist_path}
