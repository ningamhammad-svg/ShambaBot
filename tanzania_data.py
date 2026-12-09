"""Connector for verified Tanzania agricultural information.

No institution is queried unless TZ_AGRI_API_URL is explicitly configured.
The listed websites are reference destinations, not proof that their content
has been fetched for the current answer.
"""
import logging
import os
from urllib.parse import urlparse
import requests

log = logging.getLogger("ShambaBot.TanzaniaData")
TIMEOUT = max(3, min(int(os.getenv("TZ_AGRI_TIMEOUT_SECONDS", "12")), 45))
API_URL = os.getenv("TZ_AGRI_API_URL", "").strip()
API_KEY = os.getenv("TZ_AGRI_API_KEY", "").strip()
MAX_RESPONSE_CHARS = max(1000, min(int(os.getenv("TZ_AGRI_MAX_RESPONSE_CHARS", "20000")), 60000))
SOURCES = [
    ("Wizara ya Kilimo", "https://www.kilimo.go.tz/"),
    ("TARI - Tanzania Agricultural Research Institute", "https://www.tari.go.tz/"),
    ("TOSCI - Tanzania Official Seed Certification Institute", "https://www.tosci.go.tz/"),
    ("Sokoine University of Agriculture", "https://www.sua.ac.tz/"),
    ("TMA", "https://www.meteo.go.tz/"),
]


def _valid_endpoint(url):
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc)


def get_tanzania_agri_context(query, profile=None):
    profile = profile or {}
    location = ", ".join(str(profile.get(k)).strip() for k in ("district", "region") if profile.get(k))
    crop = str(profile.get("crops") or "").strip()
    if not API_URL:
        return {
            "available": False,
            "message": "Hakuna endpoint ya data za kilimo Tanzania iliyosanidiwa. Sitadai kuwa taarifa imetoka taasisi bila kuisoma na kuthibitisha.",
            "institutional_sources": SOURCES,
            "location": location,
            "crop": crop,
        }
    if not _valid_endpoint(API_URL):
        return {"available": False, "message": "TZ_AGRI_API_URL lazima iwe HTTPS endpoint halali.", "institutional_sources": SOURCES, "location": location, "crop": crop}
    try:
        headers = {"Accept": "application/json"}
        if API_KEY:
            headers["Authorization"] = f"Bearer {API_KEY}"
        response = requests.get(API_URL, params={"q": query, "location": location, "crop": crop}, headers=headers, timeout=TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict):
            content = payload.get("content", payload.get("results"))
            source = payload.get("source") or API_URL
            updated_at = payload.get("updated_at") or payload.get("date")
        else:
            content, source, updated_at = payload, API_URL, None
        if content in (None, "", [], {}):
            return {"available": False, "message": "Endpoint imejibu lakini haijarudisha maudhui ya taarifa.", "institutional_sources": SOURCES, "location": location, "crop": crop}
        content_text = str(content)
        if len(content_text) > MAX_RESPONSE_CHARS:
            content_text = content_text[:MAX_RESPONSE_CHARS] + " [maudhui yamekatwa kwa kikomo cha urefu]"
        return {"available": True, "source": str(source), "updated_at": updated_at, "content": content_text, "location": location, "crop": crop}
    except (requests.RequestException, ValueError) as exc:
        log.warning("Tanzania agriculture endpoint failed: %s", exc)
        return {"available": False, "message": "Sikuweza kupata au kuthibitisha taarifa kutoka endpoint kwa sasa.", "institutional_sources": SOURCES, "location": location, "crop": crop}


def format_tanzania_agri_context(data):
    if data.get("available"):
        return (
            "DATA YA KILIMO TANZANIA ILIYOPATIKANA KUTOKA ENDPOINT ILIYOSANIDIWA\n"
            f"Chanzo kilichoripotiwa na endpoint (hakijathibitishwa kivyake): {data.get('source') or 'hakikutajwa'}\n"
            f"Tarehe ya chanzo: {data.get('updated_at') or 'haikutolewa'}\n"
            f"Eneo: {data.get('location') or 'halijatajwa'}\n"
            f"Zao: {data.get('crop') or 'halijatajwa'}\n"
            f"Maudhui: {data.get('content')}\n"
            "Tumia madai yanayoungwa mkono na maudhui haya pekee. Usiongeze takwimu au tarehe zisizopo."
        )
    refs = "\n".join(f"- {name}: {url}" for name, url in data.get("institutional_sources", SOURCES))
    return (
        str(data.get("message") or "Data rasmi haipatikani kwa sasa.") +
        "\nTaasisi za kuangalia (hizi ni rejea tu, si vyanzo vilivyosomewa katika ombi hili):\n" + refs +
        "\nMaarifa ya jumla yakitolewa yatambuliwe wazi kama mwongozo wa jumla, si taarifa rasmi iliyothibitishwa."
    )
