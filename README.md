# Google Trends Trending Now Report

Single folder — zip and upload to GitHub. **No subfolders.**

## Files (all in root)

| File | Role |
|------|------|
| **streamlit_app.py** | Main app — Streamlit Cloud entry point |
| dataforseo_api.py | DataForSEO API client |
| requirements.txt | Dependencies |
| .env.example | Local credentials template |

## Streamlit Cloud

1. Upload this folder to GitHub (zip or git).
2. [share.streamlit.io](https://share.streamlit.io/) → **New app**
3. **Main file path:** `streamlit_app.py` (auto-detected if present)
4. **Secrets:**

```toml
DATAFORSEO_LOGIN = "your_login@example.com"
DATAFORSEO_PASSWORD = "your_api_password"
```

5. Deploy.

## Local run

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Optional: copy `.env.example` to `.env` for local credentials.

## DataForSEO

Requires **OnPage API** and **SERP API** on your account.
