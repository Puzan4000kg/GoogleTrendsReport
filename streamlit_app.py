"""
Google Trends Trending Now report — Streamlit Cloud entry point (streamlit_app.py).
Single flat folder: zip and deploy; set Main file to streamlit_app.py if needed.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import pandas as pd
import streamlit as st

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from dataforseo_api import (
    CATEGORY_OPTIONS,
    SORT_OPTIONS,
    TIME_RANGE_OPTIONS,
    DataForSEOClient,
    DataForSEOError,
    filter_trends_by_seeds,
)

SETTINGS_FILE = Path(__file__).resolve().parent / "user_settings.json"

DEFAULT_SEEDS = [
    "ukrainian",
    "Ukraine",
    "russian",
    "Russia",
    "Trump",
    "Putin",
    "Zelensky",
    "russia-ukraine war",
    "Ukraine war",
    "russia war",
]

REPORT_COLUMNS = [
    "Topic",
    "Matched seeds",
    "Search volume",
    "Started",
    "News: Title",
    "News: URL",
    "Existing Article URL",
    "Existing Article Title",
]


def _read_secret(key: str) -> str:
    """Read a secret from Streamlit secrets or environment."""
    try:
        value = st.secrets[key]
        if value:
            return str(value).strip()
    except (KeyError, FileNotFoundError, AttributeError):
        pass
    return os.getenv(key, "").strip()


def credentials_from_secrets() -> tuple[str, str, bool]:
    """Return (login, password, loaded_from_secrets)."""
    login = _read_secret("DATAFORSEO_LOGIN")
    password = _read_secret("DATAFORSEO_PASSWORD")
    return login, password, bool(login and password)


def load_settings_file() -> list[str]:
    """Load custom seeds from disk when available (local dev)."""
    if not SETTINGS_FILE.exists():
        return []
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        seeds = data.get("custom_seeds", [])
        return [s for s in seeds if isinstance(s, str) and s.strip()]
    except (json.JSONDecodeError, OSError):
        return []


def save_settings_file(custom_seeds: list[str]) -> bool:
    """Persist custom seeds to disk; may fail on Streamlit Cloud."""
    try:
        SETTINGS_FILE.write_text(
            json.dumps({"custom_seeds": custom_seeds}, indent=2),
            encoding="utf-8",
        )
        return True
    except OSError:
        return False


def init_session_state() -> None:
    if "custom_seeds" not in st.session_state:
        st.session_state.custom_seeds = load_settings_file()
    if "report_df" not in st.session_state:
        st.session_state.report_df = None
    if "report_meta" not in st.session_state:
        st.session_state.report_meta = None


def build_report_rows(
    client: DataForSEOClient,
    trends: list[dict],
    *,
    fetch_news: bool,
    fetch_kyiv_articles: bool,
    progress,
) -> list[dict]:
    rows: list[dict] = []
    total = len(trends)

    for index, trend in enumerate(trends):
        progress.progress(
            (index + 1) / max(total, 1),
            text=f"Enriching: {trend['topic']}",
        )

        news_articles: list[dict[str, str]] = []
        if fetch_news:
            extra = client.fetch_trending_news(
                news_token=trend.get("news_token"),
                topic=trend["topic"],
            )
            for article in extra:
                if article.get("url") and article.get("title"):
                    if article["url"] not in {a["url"] for a in news_articles}:
                        news_articles.append(article)

        matched_seeds = trend.get("matched_seeds") or []

        existing_article = None
        if fetch_kyiv_articles:
            existing_article = client.find_kyiv_independent_article(
                trend["topic"],
                matched_seeds=matched_seeds,
            )

        base_row = {
            "Topic": trend["topic"],
            "Matched seeds": ", ".join(matched_seeds),
            "Search volume": trend.get("search_volume")
            or trend.get("search_volume_text")
            or "",
            "Started": trend.get("started") or "",
            "Existing Article URL": (existing_article or {}).get("url", ""),
            "Existing Article Title": (existing_article or {}).get("title", ""),
        }

        articles_for_rows = news_articles[:10] if news_articles else [None]
        for article in articles_for_rows:
            rows.append(
                {
                    **base_row,
                    "News: Title": (article or {}).get("title", "") if article else "",
                    "News: URL": (article or {}).get("url", "") if article else "",
                }
            )

    return rows


def render_sidebar() -> dict:
    """Render sidebar and return all settings as a dict."""
    secret_login, secret_password, from_secrets = credentials_from_secrets()

    with st.sidebar:
        st.header("API credentials")
        if from_secrets:
            st.success("Credentials loaded from Streamlit secrets.")
        else:
            st.warning(
                "Add **DATAFORSEO_LOGIN** and **DATAFORSEO_PASSWORD** under "
                "App settings → Secrets (required on Streamlit Cloud)."
            )

        with st.expander("Credentials", expanded=not from_secrets):
            login = st.text_input(
                "DataForSEO login",
                value=secret_login,
                key="cred_login",
            )
            password = st.text_input(
                "DataForSEO password",
                value=secret_password,
                type="password",
                key="cred_password",
            )

        use_sandbox = st.checkbox("Use sandbox (test data only)", value=False)

        st.divider()
        st.header("Trending Now filters")

        location_name = st.text_input("Trend location", value="United States")
        time_label = st.selectbox(
            "Started trending",
            options=list(TIME_RANGE_OPTIONS.keys()),
            index=list(TIME_RANGE_OPTIONS.keys()).index("Past 24 hours"),
        )
        category_label = st.selectbox(
            "Category",
            options=list(CATEGORY_OPTIONS.keys()),
            index=list(CATEGORY_OPTIONS.keys()).index("Politics"),
        )
        sort_label = st.selectbox(
            "Sort by",
            options=list(SORT_OPTIONS.keys()),
            index=list(SORT_OPTIONS.keys()).index("Search volume"),
        )

        st.divider()
        st.header("Report options")
        fetch_news = st.checkbox("Fetch in-the-news articles", value=True)
        fetch_kyiv = st.checkbox(
            "Look up existing Kyiv Independent articles",
            value=True,
        )

    return {
        "login": login,
        "password": password,
        "use_sandbox": use_sandbox,
        "location_name": location_name,
        "time_range": TIME_RANGE_OPTIONS[time_label],
        "category": CATEGORY_OPTIONS[category_label],
        "sort_by": SORT_OPTIONS[sort_label],
        "fetch_news": fetch_news,
        "fetch_kyiv": fetch_kyiv,
        "from_secrets": from_secrets,
    }


# --- Streamlit Cloud runs this file automatically; no need to call main() manually ---
st.set_page_config(
    page_title="Google Trends Report",
    page_icon="📈",
    layout="wide",
)
init_session_state()

st.title("Google Trends — Trending Now Report")
st.caption(
    "Trending Now via DataForSEO **OnPage API** · News & Kyiv Independent via **SERP API**"
)

settings = render_sidebar()

st.subheader("Seed queries")
st.markdown("Trending topics are kept when they match **any** default or custom seed.")

col_default, col_custom = st.columns(2)
with col_default:
    st.markdown("**Default seeds**")
    st.text_area(
        "Default seeds list",
        value="\n".join(DEFAULT_SEEDS),
        height=220,
        disabled=True,
        label_visibility="collapsed",
    )

with col_custom:
    st.markdown("**Custom seeds**")
    custom_text = st.text_area(
        "One seed per line",
        value="\n".join(st.session_state.custom_seeds),
        height=220,
        placeholder="e.g.\nNATO\nKyiv",
        key="custom_seeds_input",
    )
    if st.button("Save custom seeds", key="save_seeds"):
        custom_seeds = [
            line.strip() for line in custom_text.splitlines() if line.strip()
        ]
        st.session_state.custom_seeds = custom_seeds
        if save_settings_file(custom_seeds):
            st.success(f"Saved {len(custom_seeds)} seed(s) (session + file).")
        else:
            st.success(f"Saved {len(custom_seeds)} seed(s) for this session.")

all_seeds = DEFAULT_SEEDS + list(st.session_state.custom_seeds)

if st.button("Generate report", type="primary", key="generate_report"):
    login = settings["login"]
    password = settings["password"]
    if not login or not password:
        st.error(
            "Missing API credentials. Set Streamlit Cloud Secrets "
            "(DATAFORSEO_LOGIN, DATAFORSEO_PASSWORD) or use the sidebar."
        )
        st.stop()

    client = DataForSEOClient(
        login,
        password,
        use_sandbox=settings["use_sandbox"],
    )

    with st.spinner("Fetching Trending Now (OnPage API, ~1–2 min)…"):
        try:
            trends, endpoint = client.fetch_trending_now(
                location_name=settings["location_name"],
                time_range=settings["time_range"],
                category=settings["category"],
                sort_by=settings["sort_by"],
            )
        except DataForSEOError as exc:
            st.error(f"DataForSEO API error: {exc}")
            st.stop()

    st.info(f"Source: `{endpoint}` — trends fetched: **{len(trends)}**")

    filtered = filter_trends_by_seeds(trends, all_seeds)
    if not filtered:
        st.warning("No topics matched your seeds. Try broader seeds or filters.")
        st.stop()

    progress = st.progress(0, text="Building report…")
    rows = build_report_rows(
        client,
        filtered,
        fetch_news=settings["fetch_news"],
        fetch_kyiv_articles=settings["fetch_kyiv"],
        progress=progress,
    )
    progress.empty()

    st.session_state.report_df = pd.DataFrame(
        [{col: r[col] for col in REPORT_COLUMNS} for r in rows]
    )
    st.session_state.report_meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "endpoint": endpoint,
        "row_count": len(rows),
    }

if st.session_state.report_df is not None and not st.session_state.report_df.empty:
    meta = st.session_state.report_meta or {}
    st.success(
        f"Report ready — **{meta.get('row_count', 0)}** row(s) · "
        f"{meta.get('generated_at', '')}"
    )
    st.dataframe(
        st.session_state.report_df,
        use_container_width=True,
        hide_index=True,
    )

    csv_bytes = st.session_state.report_df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download CSV",
        data=csv_bytes,
        file_name="google_trends_report.csv",
        mime="text/csv",
        key="download_csv",
    )

    xlsx_buffer = BytesIO()
    st.session_state.report_df.to_excel(xlsx_buffer, index=False, engine="openpyxl")
    st.download_button(
        "Download Excel",
        data=xlsx_buffer.getvalue(),
        file_name="google_trends_report.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="download_xlsx",
    )
