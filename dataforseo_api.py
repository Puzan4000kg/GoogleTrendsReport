"""
DataForSEO API helpers for Google Trends Trending Now and SERP lookups.

DataForSEO Keywords Data API only documents Google Trends *Explore* — there is no
`trending_now` or `serp/google/trends` endpoint. Trending Now is fetched via
OnPage API (JavaScript rendering of trends.google.com/trending).
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlencode

import requests

ONPAGE_INSTANT = "/v3/on_page/instant_pages"
SERP_ORGANIC_LIVE = "/v3/serp/google/organic/live/advanced"
SERP_NEWS_LIVE = "/v3/serp/google/news/live/advanced"

US_LOCATION_CODE = 2840
GEO_BY_LOCATION = {"United States": "US"}

# Google Trends Trending Now category IDs (trends.google.com URL parameter)
CATEGORY_GOOGLE_IDS: dict[str, int] = {
    "politics": 14,
    "business_and_finance": 3,
    "entertainment": 4,
    "sports": 17,
    "technology": 18,
    "health": 7,
    "science": 16,
    "law_and_government": 19,
}

TIME_RANGE_OPTIONS = {
    "Past 4 hours": "past_4_hours",
    "Past 24 hours": "past_24_hours",
    "Past 48 hours": "past_48_hours",
    "Past 7 days": "past_7_days",
}

HOURS_BY_TIME_RANGE = {
    "past_4_hours": 4,
    "past_24_hours": 24,
    "past_48_hours": 48,
    "past_7_days": 168,
}

CATEGORY_OPTIONS = {
    "All categories": None,
    "Politics": "politics",
    "Business and finance": "business_and_finance",
    "Entertainment": "entertainment",
    "Sports": "sports",
    "Technology": "technology",
    "Health": "health",
    "Science": "science",
    "Law and government": "law_and_government",
}

SORT_OPTIONS = {
    "Search volume": "search_volume",
    "Recency": "recency",
    "Relevance": "relevance",
}

# Extracts the Trending Now table after JS render (must finish within ~700 ms)
TRENDS_EXTRACT_JS = """
(function () {
  var trends = [];
  var rows = document.querySelectorAll("table tbody tr");
  for (var i = 0; i < rows.length; i++) {
    var cells = rows[i].querySelectorAll("td");
    if (cells.length < 4) continue;
    var nameDiv = cells[1].querySelector("div.mZ3RIc");
    if (!nameDiv) continue;
    var volText = cells[2] ? cells[2].innerText.trim() : "";
    var startedText = cells[3] ? cells[3].innerText.trim() : "";
    var related = [];
    if (cells[4]) {
      var nodes = cells[4].childNodes;
      for (var j = 0; j < nodes.length; j++) {
        var t = (nodes[j].textContent || "").trim();
        if (t && t.length > 2 && t !== "Search term" && t.indexOf("Explore") === -1) {
          if (related.indexOf(t) === -1) related.push(t);
        }
      }
    }
    trends.push({
      topic: nameDiv.innerText.trim(),
      search_volume_text: volText,
      started: startedText,
      keywords: related.slice(0, 15)
    });
  }
  return { count: trends.length, trends: trends, page_url: document.URL };
})();
"""


class DataForSEOError(Exception):
    """Raised when the DataForSEO API returns an error status."""


class DataForSEOClient:
    def __init__(
        self,
        login: str,
        password: str,
        *,
        use_sandbox: bool = False,
        timeout: int = 180,
    ) -> None:
        host = "sandbox.dataforseo.com" if use_sandbox else "api.dataforseo.com"
        self.base_url = f"https://{host}"
        self.auth = (login, password)
        self.timeout = timeout
        self.session = requests.Session()

    def _request(
        self, path: str, payload: list[dict[str, Any]]
    ) -> tuple[dict[str, Any] | None, str | None]:
        """POST and return (json_body, error_message). Never raises HTTPError."""
        url = f"{self.base_url}{path}"
        try:
            response = self.session.post(
                url,
                json=payload,
                auth=self.auth,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            return None, f"{path}: network error — {exc}"

        try:
            data = response.json()
        except ValueError:
            return None, f"{path}: invalid JSON (HTTP {response.status_code})"

        if response.status_code == 404 or data.get("status_code") == 40400:
            return None, f"{path}: not found (HTTP {response.status_code})"

        if data.get("status_code") != 20000:
            return None, (
                f"{path}: API {data.get('status_code')} — {data.get('status_message')}"
            )

        task = (data.get("tasks") or [{}])[0]
        task_code = task.get("status_code")
        if task_code not in (20000, 20100):
            return None, (
                f"{path}: task {task_code} — {task.get('status_message')}"
            )

        return data, None

    def post(self, path: str, payload: list[dict[str, Any]]) -> dict[str, Any]:
        data, error = self._request(path, payload)
        if error:
            raise DataForSEOError(error)
        assert data is not None
        return data

    def build_trends_page_url(
        self,
        *,
        location_name: str,
        time_range: str,
        category: str | None,
        sort_by: str,
        language_code: str = "en",
    ) -> str:
        """Build Google Trends Trending Now URL matching UI filters."""
        params: dict[str, str] = {
            "geo": GEO_BY_LOCATION.get(location_name, "US"),
            "hl": language_code,
            "hours": str(HOURS_BY_TIME_RANGE.get(time_range, 24)),
            "sort": sort_by,
        }
        if category and category in CATEGORY_GOOGLE_IDS:
            params["category"] = str(CATEGORY_GOOGLE_IDS[category])
        return f"https://trends.google.com/trending?{urlencode(params)}"

    def fetch_trending_now(
        self,
        *,
        location_name: str = "United States",
        time_range: str = "past_24_hours",
        category: str | None = "politics",
        sort_by: str = "search_volume",
        language_code: str = "en",
    ) -> tuple[list[dict[str, Any]], str]:
        """
        Fetch Trending Now via OnPage API (JS-rendered trends.google.com page).
        Returns (items, method_label).
        """
        trends_url = self.build_trends_page_url(
            location_name=location_name,
            time_range=time_range,
            category=category,
            sort_by=sort_by,
            language_code=language_code,
        )

        payload = {
            "url": trends_url,
            "enable_javascript": True,
            "enable_browser_rendering": True,
            "browser_preset": "desktop",
            "custom_js": TRENDS_EXTRACT_JS,
        }

        data, error = self._request(ONPAGE_INSTANT, [payload])
        if error:
            raise DataForSEOError(
                f"Failed to load Google Trends Trending Now page.\n\n"
                f"{error}\n\n"
                "Trending Now requires DataForSEO **OnPage API** (JavaScript rendering). "
                "Keywords Data `google_trends/explore` only supports the Explore tab, "
                "not Trending Now. Ensure OnPage API is enabled on your account."
            )

        assert data is not None
        items = parse_onpage_trends_response(data)
        if not items:
            raise DataForSEOError(
                "OnPage API returned a page but no trending topics were parsed. "
                "Google may have changed the page layout, or the table did not load in time. "
                f"URL used: {trends_url}"
            )

        return items, f"{ONPAGE_INSTANT} → {trends_url}"

    def fetch_trending_news(
        self,
        *,
        news_token: str | None = None,
        topic: str | None = None,
        location_name: str = "United States",
        language_code: str = "en",
    ) -> list[dict[str, str]]:
        """Fetch in-the-news items with title and URL for a trending topic."""
        if not topic:
            return []

        base = {
            "location_name": location_name,
            "language_code": language_code,
            "location_code": US_LOCATION_CODE,
            "depth": 10,
        }

        for path, keyword in (
            (SERP_NEWS_LIVE, topic),
            (SERP_ORGANIC_LIVE, f"{topic} news"),
        ):
            try:
                data = self.post(path, [{**base, "keyword": keyword}])
                articles = extract_news_articles(data)
                if articles:
                    return articles
            except DataForSEOError:
                continue

        return []

    def _search_kyiv_independent(self, keyword: str) -> dict[str, str] | None:
        """Run site:kyivindependent.com SERP and return the first organic result."""
        payload = {
            "keyword": keyword,
            "location_name": "United States",
            "location_code": US_LOCATION_CODE,
            "language_code": "en",
            "depth": 5,
            "device": "desktop",
        }
        try:
            data = self.post(SERP_ORGANIC_LIVE, [payload])
        except DataForSEOError:
            return None

        for item in walk_dicts(data):
            item_type = str(item.get("type") or "").lower()
            if item_type and item_type not in ("organic", "featured_snippet", ""):
                continue
            url = item.get("url") or ""
            if "kyivindependent.com" not in url.lower():
                continue
            title = (
                item.get("title")
                or item.get("description")
                or item.get("breadcrumb")
                or ""
            )
            title = str(title).strip()
            if url:
                return {"url": url, "title": title}
        return None

    def find_kyiv_independent_article(
        self,
        topic: str,
        matched_seeds: list[str] | None = None,
    ) -> dict[str, str] | None:
        """
        Search site:kyivindependent.com using the trend topic plus each matching seed.
        Query pattern: site:kyivindependent.com {topic} {seed}
        """
        topic = topic.strip()
        if not topic:
            return None

        seeds = [s.strip() for s in (matched_seeds or []) if s.strip()]
        if not seeds:
            return self._search_kyiv_independent(f"site:kyivindependent.com {topic}")

        seen_queries: set[str] = set()
        for seed in seeds:
            keyword = f"site:kyivindependent.com {topic} {seed}"
            if keyword in seen_queries:
                continue
            seen_queries.add(keyword)
            result = self._search_kyiv_independent(keyword)
            if result:
                result["matched_seed"] = seed
                return result
        return None


def walk_dicts(node: Any):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk_dicts(value)
    elif isinstance(node, list):
        for item in node:
            yield from walk_dicts(item)


def parse_search_volume(text: str) -> int | None:
    """Parse '500K+', '1,000,000', etc. from volume cell text."""
    if not text:
        return None
    match = re.search(r"([\d,]+)\s*([KMB])?", text.replace("+", ""), re.I)
    if not match:
        return None
    num_str = match.group(1).replace(",", "")
    try:
        value = int(num_str)
    except ValueError:
        return None
    suffix = (match.group(2) or "").upper()
    multipliers = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}
    if suffix in multipliers:
        value *= multipliers[suffix]
    return value


def parse_onpage_trends_response(api_response: dict[str, Any]) -> list[dict[str, Any]]:
    """Read trends from OnPage custom_js_response."""
    collected: list[dict[str, Any]] = []
    seen: set[str] = set()

    for block in walk_dicts(api_response):
        js_data = block.get("custom_js_response")
        if not js_data:
            continue

        if isinstance(js_data, str):
            try:
                js_data = json.loads(js_data)
            except json.JSONDecodeError:
                continue

        if not isinstance(js_data, dict):
            continue

        for raw in js_data.get("trends") or []:
            if not isinstance(raw, dict):
                continue
            topic = str(raw.get("topic") or "").strip()
            if not topic or topic.lower() in seen:
                continue
            seen.add(topic.lower())

            vol_text = str(raw.get("search_volume_text") or "")
            keywords = raw.get("keywords") or []
            if not isinstance(keywords, list):
                keywords = []

            collected.append(
                {
                    "topic": topic,
                    "search_volume": parse_search_volume(vol_text),
                    "search_volume_text": vol_text,
                    "started": str(raw.get("started") or "").strip(),
                    "keywords": [str(k) for k in keywords if k],
                    "news_token": None,
                    "news_urls": [],
                }
            )

    return collected


def extract_news_articles(api_response: dict[str, Any]) -> list[dict[str, str]]:
    """Extract news items with both title and URL from SERP response."""
    articles: list[dict[str, str]] = []
    seen: set[str] = set()

    for d in walk_dicts(api_response):
        url = (d.get("url") or d.get("link") or "").strip()
        if not url.startswith("http"):
            continue
        if "google.com/search" in url or "google.com/url?" in url:
            continue

        title = (d.get("title") or "").strip()
        if not title:
            title = (d.get("description") or d.get("snippet") or "").strip()
        if not title:
            continue

        if url in seen:
            continue
        seen.add(url)
        articles.append({"title": title, "url": url})

    return articles


def seed_matches_trend(seed: str, trend: dict[str, Any]) -> bool:
    seed_norm = seed.strip().lower()
    if not seed_norm:
        return False

    haystacks = [trend.get("topic", "").lower()]
    haystacks.extend(k.lower() for k in trend.get("keywords", []))

    for text in haystacks:
        if seed_norm in text or text in seed_norm:
            return True
        if re.search(rf"\b{re.escape(seed_norm)}\b", text):
            return True
    return False


def get_matching_seeds(trend: dict[str, Any], seeds: list[str]) -> list[str]:
    """Return seed strings that match this trend."""
    return [s for s in seeds if s.strip() and seed_matches_trend(s, trend)]


def filter_trends_by_seeds(
    trends: list[dict[str, Any]],
    seeds: list[str],
) -> list[dict[str, Any]]:
    active_seeds = [s for s in seeds if s.strip()]
    if not active_seeds:
        return [{**t, "matched_seeds": []} for t in trends]

    matched: list[dict[str, Any]] = []
    for trend in trends:
        seeds_for_trend = get_matching_seeds(trend, active_seeds)
        if seeds_for_trend:
            matched.append({**trend, "matched_seeds": seeds_for_trend})
    return matched
