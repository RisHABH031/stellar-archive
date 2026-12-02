import html
import json
import re
from datetime import datetime, timedelta, timezone
import requests
from config import Config
from database import get_db_connection

NASA_APOD_NEW_URL = "https://science.nasa.gov/wp-json/wp/v2/apod-basic"
NASA_APOD_LEGACY_URL = "https://api.nasa.gov/planetary/apod"
NASA_IMAGES_URL = "https://images-api.nasa.gov/search"


def _clean_nasa_text(raw_text, strip_prefix=None):
    """Strips HTML tags, decodes HTML entities, and removes redundant prefixes."""
    if not raw_text:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(raw_text))
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if strip_prefix:
        text = re.sub(rf"^{re.escape(strip_prefix)}\s*:?\s*", "", text, flags=re.IGNORECASE).strip()
    return text


def _get_cache(cache_key, max_age_hours=24):
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT json_data, fetched_at FROM nasa_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row:
            return None

        fetched_at = datetime.fromisoformat(row["fetched_at"])
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)

        if datetime.now(timezone.utc) - fetched_at < timedelta(hours=max_age_hours):
            return json.loads(row["json_data"])
        return None
    except Exception:
        return None
    finally:
        conn.close()


def _save_cache(cache_key, data):
    conn = get_db_connection()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO nasa_cache (cache_key, json_data, fetched_at)
            VALUES (?, ?, ?)
            """,
            (cache_key, json.dumps(data), datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def get_daily_apod():
    """Fetches NASA's Astronomy Picture of the Day (cached per day) with clean text & fallback."""
    today_key = f"apod_clean_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    cached = _get_cache(today_key, max_age_hours=12)
    if cached:
        return cached

    # 1. Try NASA's updated WordPress APOD endpoint
    try:
        resp = requests.get(
            NASA_APOD_NEW_URL,
            params={"page": 1, "per_page": 5},
            timeout=6,
        )
        if resp.status_code == 200:
            items = resp.json()
            if isinstance(items, list):
                for item in items:
                    image_url = item.get("hdurl") or item.get("url")
                    if item.get("media_type") == "image" and image_url:
                        raw_credit = item.get("credit") or item.get("copyright") or "NASA APOD"
                        apod_data = {
                            "title": _clean_nasa_text(item.get("title", "NASA Cosmic Highlight")),
                            "date": item.get("date", ""),
                            "explanation": _clean_nasa_text(item.get("explanation", ""), strip_prefix="Explanation"),
                            "image_url": image_url,
                            "credit": _clean_nasa_text(raw_credit, strip_prefix="Image Credit") or "NASA APOD",
                            "source_url": item.get("permalink") or "https://science.nasa.gov/apod/",
                            "is_fallback": False,
                        }
                        _save_cache(today_key, apod_data)
                        return apod_data
    except Exception:
        pass

    # 2. Fallback to legacy APOD endpoint if needed
    try:
        resp = requests.get(
            NASA_APOD_LEGACY_URL,
            params={"api_key": Config.NASA_API_KEY},
            timeout=6,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get("media_type") == "image" and (data.get("hdurl") or data.get("url")):
                apod_data = {
                    "title": _clean_nasa_text(data.get("title", "NASA Astronomy Picture of the Day")),
                    "date": data.get("date", ""),
                    "explanation": _clean_nasa_text(data.get("explanation", ""), strip_prefix="Explanation"),
                    "image_url": data.get("hdurl") or data.get("url"),
                    "credit": _clean_nasa_text(data.get("copyright") or "NASA APOD", strip_prefix="Image Credit"),
                    "source_url": "https://science.nasa.gov/apod/",
                    "is_fallback": False,
                }
                _save_cache(today_key, apod_data)
                return apod_data
    except Exception:
        pass

    # 3. Safe offline fallback
    return {
        "title": "Pillars of Creation (Archive Highlight)",
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "explanation": "Towering tendrils of cosmic dust and gas sit inside the Eagle Nebula, where newborn stars ignite inside dense molecular knots. Connect to the internet to fetch today's live NASA APOD.",
        "image_url": "https://images-assets.nasa.gov/image/GSFC_20171208_Archive_e000393/GSFC_20171208_Archive_e000393~medium.jpg",
        "credit": "NASA / ESA",
        "source_url": "https://science.nasa.gov/mission/hubble/",
        "is_fallback": True,
    }


def get_topic_nasa_images(slug, query, limit=4):
    """Fetches authentic NASA imagery & captions for an astronomy topic (no key needed)."""
    cache_key = f"nasa_images_clean_{slug}"
    cached = _get_cache(cache_key, max_age_hours=24)
    if cached is not None:
        return cached

    results = []
    try:
        resp = requests.get(
            NASA_IMAGES_URL,
            params={"q": query, "media_type": "image", "page": 1},
            timeout=6,
        )
        if resp.status_code == 200:
            items = resp.json().get("collection", {}).get("items", [])
            for item in items:
                data_list = item.get("data", [])
                links_list = item.get("links", [])
                if not data_list or not links_list:
                    continue

                meta = data_list[0]
                thumb_url = links_list[0].get("href", "")
                if not thumb_url:
                    continue

                desc = _clean_nasa_text(meta.get("description") or "")
                if len(desc) > 190:
                    desc = desc[:187].rsplit(" ", 1)[0] + "..."

                results.append({
                    "title": _clean_nasa_text(meta.get("title", "NASA Image")),
                    "description": desc or "Official imagery from NASA's public archive.",
                    "image_url": thumb_url,
                    "nasa_id": meta.get("nasa_id", ""),
                    "date_created": (meta.get("date_created") or "")[:10],
                })
                if len(results) >= limit:
                    break

        if results:
            _save_cache(cache_key, results)
    except Exception:
        pass

    return results