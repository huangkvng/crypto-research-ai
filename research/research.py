import os
import sys
import re
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils import now_in_tz, parse_dt


STOPWORDS = set(
    "a an the and or but if then for of on in to with by from at as is are was were be been being "
    "this that those these it its into over under after before about amid among amid via vs "
    "bitcoin btc ethereum eth crypto market markets price prices rally dump sell buys up down".split()
)


def _score_news(item: Dict[str, Any]) -> float:
    trust = float(item.get("trust", 0.5))
    published = parse_dt(item.get("published", ""))
    recency = 0.0
    if published:
        age_hours = (datetime.utcnow() - published.replace(tzinfo=None)).total_seconds() / 3600
        recency = max(0.0, 1.0 - min(age_hours, 24.0) / 24.0)
    return trust * 0.7 + recency * 0.3


def extract_themes(titles: List[str], top_k: int = 6) -> List[str]:
    tokens = []
    for title in titles:
        words = re.findall(r"[A-Za-z]{3,}", title.lower())
        tokens.extend([w for w in words if w not in STOPWORDS])
    counts = Counter(tokens)
    return [w for w, _ in counts.most_common(top_k)]


def build_argument_map(
    news: List[Dict[str, Any]],
    market: List[Dict[str, Any]],
    onchain: List[Dict[str, Any]],
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    date_key = now_in_tz(settings["app"]["timezone"]).strftime("%Y-%m-%d")

    scored = sorted(news, key=_score_news, reverse=True)
    top_news = scored
    titles = [n.get("title", "") for n in top_news if n.get("title")]
    themes = extract_themes(titles)

    sources = sorted({n.get("source", "unknown") for n in news})

    return {
        "date": date_key,
        "news_count": len(news),
        "sources": sources,
        "themes": themes,
        "top_news": top_news,
        "market_raw": market,
        "onchain_raw": onchain,
    }
