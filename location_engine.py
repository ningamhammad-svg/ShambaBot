"""Resolve farmer-provided location and GPS context without inventing place names."""
from farmer_engine import get_farmer


def _clean(value):
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.casefold() in {"sijui", "haijulikani", "unknown", "none", "null"}:
        return ""
    return text


def get_farmer_location(phone):
    """Return a structured location based on the farmer's saved profile."""
    profile = get_farmer(phone) or {}
    gps = profile.get("gps") if isinstance(profile.get("gps"), dict) else {}
    parts = []
    for key in ("village", "ward", "district", "region"):
        value = _clean(profile.get(key))
        if value and value not in parts:
            parts.append(value)
    lat, lon = gps.get("latitude"), gps.get("longitude")
    try:
        has_gps = lat is not None and lon is not None and -90 <= float(lat) <= 90 and -180 <= float(lon) <= 180
    except (TypeError, ValueError):
        has_gps = False
    return {
        "name": _clean(profile.get("name")),
        "region": _clean(profile.get("region")),
        "district": _clean(profile.get("district")),
        "ward": _clean(profile.get("ward")),
        "village": _clean(profile.get("village")),
        "gps": gps if has_gps else {},
        "has_gps": bool(has_gps),
        "location_text": ", ".join(parts),
        "source": "farmer_profile" if parts else ("farmer_shared_gps" if has_gps else "unknown"),
    }


def location_context(phone):
    loc = get_farmer_location(phone)
    if not loc["location_text"] and not loc["has_gps"]:
        return (
            "Eneo la mkulima halijathibitishwa. Muulize mkoa/wilaya au GPS kwa hiari. "
            "Usibuni eneo wala kutumia eneo la akaunti kama eneo la shamba."
        )
    lines = []
    if loc["location_text"]:
        lines.append("Eneo lililotolewa na mkulima: " + loc["location_text"])
    if loc["has_gps"]:
        lines.append(
            "GPS iliyoshirikiwa kwa hiari: lat={:.6f}, lon={:.6f}. "
            "Coordinates hizi hazithibitishi zenyewe jina la kijiji/wilaya.".format(
                float(loc["gps"]["latitude"]), float(loc["gps"]["longitude"])
            )
        )
    lines.append("Usihitimishe kuwa GPS iko shambani ikiwa mkulima hajathibitisha.")
    return "\n".join(lines)


def resolve_query_location(phone, message=""):
    """Prefer an explicit location in the current question; otherwise use saved profile."""
    import re
    text = re.sub(r"\s+", " ", str(message or "")).strip()
    # Extract only explicit location phrases; do not infer from crop or other words.
    patterns = [
        r"\b(?:niko|nipo|upo|katika|huko|kwenye)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ' -]{1,55})",
        r"\b(?:wilaya ya|mkoa wa|kata ya|kijiji cha)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ' -]{1,55})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            candidate = re.split(r"[,;.!?]", match.group(1))[0].strip()
            candidate = re.split(r"\b(?:naomba|tafadhali|nipe|niambie|hali ya hewa|utabiri)\b", candidate, maxsplit=1, flags=re.I)[0].strip()
            if candidate:
                return candidate
    saved = get_farmer_location(phone)
    return saved["location_text"] or ("GPS ya mkulima imeshirikiwa" if saved["has_gps"] else "Eneo halijathibitishwa")
