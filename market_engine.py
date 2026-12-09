"""Market price connector. It never fabricates prices.

Configure MARKET_API_URL only for an authorized provider endpoint.
Expected response: {"prices":[{"crop":"mahindi","market":"Soko","district":"Kilosa",
"region":"Morogoro","price":1200,"currency":"TZS","unit":"kg",
"date":"2026-12-07","source":"Provider name"}]}
"""
import logging
import math
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlparse
import requests

log = logging.getLogger("ShambaBot.Market")
API_URL = os.getenv("MARKET_API_URL", "").strip()
API_KEY = os.getenv("MARKET_API_KEY", "").strip()
TIMEOUT = max(3, min(int(os.getenv("MARKET_TIMEOUT_SECONDS", "12")), 45))
MAX_AGE_DAYS = max(1, int(os.getenv("MARKET_MAX_AGE_DAYS", "14")))


def _valid_endpoint(url):
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc)


def _parse_date(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _fresh(value, max_age_days=MAX_AGE_DAYS):
    dt = _parse_date(value)
    if not dt:
        return False
    age = (datetime.now(timezone.utc) - dt).total_seconds()
    return 0 <= age <= max_age_days * 86400


_CROP_NAMES = [
    "mahindi", "maize", "mpunga", "mchele", "rice", "maharage", "beans",
    "maharagwe", "viazi", "viazi mviringo", "viazi vitamu", "mihogo", "cassava",
    "ndizi", "banana", "nyanya", "tomato", "vitunguu", "onions", "alizeti",
    "sunflower", "ufuta", "sesame", "korosho", "cashew", "kahawa", "coffee",
    "pamba", "cotton", "soya", "soya beans", "mtama", "sorghum"
]


def _norm(value):
    return " ".join(str(value or "").casefold().strip().split())


def _requested_crop(query, profile_crop):
    q = _norm(query)
    for crop in sorted(_CROP_NAMES, key=len, reverse=True):
        if re.search(r"(?<!\w)" + re.escape(crop) + r"(?!\w)", q):
            return crop
    return _norm(profile_crop)


def _requested_location(query, profile):
    q = str(query or "")
    # Use only an explicit place phrase; otherwise the saved farm location.
    match = re.search(
        r"\b(?:niko|nipo|katika|wilaya ya|mkoa wa|soko la)\s+([^,;.!?]+)",
        q,
        flags=re.I,
    )
    if match:
        value = match.group(1).strip()
        value = re.split(r"\b(?:bei|zao|mazao|leo|kwa|tarehe|nipe|tafadhali)\b", value, maxsplit=1, flags=re.I)[0].strip()
        if value:
            return value
    return ", ".join(str(profile.get(k)).strip() for k in ("district", "region") if profile.get(k))


def _contains_location(row, requested_location):
    if not requested_location:
        return True
    actual = _norm(" ".join(str(row.get(k) or "") for k in ("market", "district", "region", "location")))
    wanted_parts = [p.strip() for p in re.split(r"[,;]", requested_location) if p.strip()]
    return bool(actual) and all(_norm(part) in actual for part in wanted_parts)


def search_market_prices(query, profile=None):
    profile = profile or {}
    crop = _requested_crop(query, profile.get("crops") or "")
    location = _requested_location(query, profile)
    if not API_URL:
        return {"available": False, "message": "Chanzo/API ya bei za masoko bado haijaunganishwa. Sitabuni bei.", "location": location, "crop": crop, "prices": []}
    if not _valid_endpoint(API_URL):
        return {"available": False, "message": "MARKET_API_URL lazima iwe HTTPS endpoint halali.", "location": location, "crop": crop, "prices": []}
    try:
        headers = {"Accept": "application/json"}
        if API_KEY:
            headers["Authorization"] = f"Bearer {API_KEY}"
        response = requests.get(API_URL, params={"q": query, "location": location, "crop": crop}, headers=headers, timeout=TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("prices", []) if isinstance(payload, dict) else payload
        if isinstance(rows, dict):
            rows = [rows]
        if not isinstance(rows, list):
            rows = []
        valid = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            try:
                price = float(item.get("price"))
            except (TypeError, ValueError):
                continue
            if not math.isfinite(price) or price < 0:
                continue
            required = ("crop", "unit", "date", "source")
            if not all(str(item.get(k) or "").strip() for k in required):
                continue
            row = dict(item)
            row["price"] = price
            row["fresh"] = _fresh(row.get("date"))
            row["currency"] = row.get("currency") or "TZS"
            row["market"] = row.get("market") or row.get("district") or row.get("region") or "Soko halijatajwa"
            # Do not mix another crop or a different location into a specific request.
            row_crop = _norm(row.get("crop"))
            if crop and crop not in row_crop and row_crop not in crop:
                continue
            if location and not _contains_location(row, location):
                continue
            valid.append(row)
        valid.sort(key=lambda row: (_parse_date(row.get("date")) or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
        return {"available": bool(valid), "prices": valid[:30], "location": location, "crop": crop,
                "message": None if valid else "Chanzo kimejibu lakini hakikutoa rekodi kamili za bei."}
    except (requests.RequestException, ValueError) as exc:
        log.warning("Market price source failed: %s", exc)
        return {"available": False, "message": "Sikuweza kuthibitisha bei kutoka chanzo kwa sasa. Sitabuni bei.", "location": location, "crop": crop, "prices": []}


def format_market_context(data):
    if not data.get("available"):
        return ("BEI ZA SOKO HAZIJATHIBITISHWA. " + str(data.get("message") or "Hakuna data.") +
                " Eneo: " + str(data.get("location") or "halijulikani"))
    lines = []
    for row in data.get("prices", []):
        status = "NDANI YA SIKU 14" if row.get("fresh") else "YA ZAMANI/HAIJATHIBITISHWA KUWA YA SASA"
        lines.append(
            f"{row['crop']} | {row.get('market') or 'Soko halijatajwa'} | "
            f"{row['price']:,.2f} {row.get('currency', 'TZS')}/{row['unit']} | "
            f"tarehe {row['date']} | chanzo: {row['source']} | {status}"
        )
    return ("BEI ZA MASOKO ZILIZOREJESHWA NA CHANZO:\n" + "\n".join(lines) +
            "\nUsiwasilishe rekodi ya zamani kama bei ya leo; hifadhi tarehe, kipimo na eneo kama zilivyo.")
