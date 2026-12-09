"""Resolve explicit query locations before falling back to a farmer profile."""
import re
from farmer_engine import get_farmer

_UNKNOWN = {"sijui", "haijulikani", "unknown", "none", "null", ""}
_STOP = re.compile(
    r"\b(?:naomba|tafadhali|nipe|niambie|eleza|nieleze|hali ya hewa|"
    r"utabiri|bulletin|taarifa|kuhusu|kwa mwezi|kwa kipindi|kwa tarehe)\b.*$",
    re.I,
)


def _clean(value):
    if value is None:
        return ""
    text = re.sub(r"\s+", " ", str(value)).strip(" ,.;:-")
    if text.casefold() in _UNKNOWN:
        return ""
    return text


def get_farmer_location(phone):
    """Return location data supplied by the farmer; GPS is not reverse-geocoded."""
    profile = get_farmer(phone) or {}
    gps = profile.get("gps") if isinstance(profile.get("gps"), dict) else {}
    parts = []
    for key in ("village", "ward", "district", "region"):
        value = _clean(profile.get(key))
        if value and value.casefold() not in {p.casefold() for p in parts}:
            parts.append(value)
    try:
        lat, lon = float(gps.get("latitude")), float(gps.get("longitude"))
        has_gps = (-90 <= lat <= 90 and -180 <= lon <= 180)
    except (TypeError, ValueError):
        has_gps = False
    valid_gps = {"latitude": lat, "longitude": lon} if has_gps else {}
    return {
        "name": _clean(profile.get("name")),
        "region": _clean(profile.get("region")),
        "district": _clean(profile.get("district")),
        "ward": _clean(profile.get("ward")),
        "village": _clean(profile.get("village")),
        "gps": valid_gps,
        "has_gps": has_gps,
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
                loc["gps"]["latitude"], loc["gps"]["longitude"]
            )
        )
    lines.append("Usihitimishe kuwa GPS iko shambani ikiwa mkulima hajathibitisha.")
    return "\n".join(lines)


def _explicit_location(message):
    text = re.sub(r"\s+", " ", str(message or "")).strip()
    if not text:
        return ""

    # Prefer labelled administrative areas; preserve each value separately.
    labelled = []
    labels = [
        ("kijiji", r"\bkijiji(?:\s+cha)?\s+([^,;.!?]+)"),
        ("kata", r"\bkata(?:\s+ya)?\s+([^,;.!?]+)"),
        ("wilaya", r"\bwilaya(?:\s+ya)?\s+([^,;.!?]+)"),
        ("mkoa", r"\bmkoa(?:\s+wa)?\s+([^,;.!?]+)"),
    ]
    for _, pattern in labels:
        match = re.search(pattern, text, flags=re.I)
        if match:
            value = _STOP.sub("", match.group(1)).strip(" ,.;:-")
            if value and value.casefold() not in _UNKNOWN:
                labelled.append(value)

    if labelled:
        # Most specific first; remove duplicates while retaining user wording.
        result = []
        for value in labelled:
            if value.casefold() not in {x.casefold() for x in result}:
                result.append(value)
        return ", ".join(result)

    # Natural phrasing: "Niko Kimamba, Kilosa" or "nipo Morogoro".
    match = re.search(
        r"\b(?:niko|nipo|naishi|ninatoka|ninaishi|upo|tupo|katika|huko)\s+([^.!?]+)",
        text,
        flags=re.I,
    )
    if not match:
        return ""
    candidate = _STOP.sub("", match.group(1)).strip(" ,.;:-")
    # Do not capture a whole request after a place name.
    candidate = re.split(r"\s+(?:naomba|tafadhali|nipe|niambie|eleza)\b", candidate, maxsplit=1, flags=re.I)[0]
    candidate = candidate.strip(" ,.;:-")
    return candidate[:140]


def resolve_query_location(phone, message=""):
    """Return the location explicitly named in this message, else farmer profile."""
    explicit = _explicit_location(message)
    if explicit:
        return explicit
    saved = get_farmer_location(phone)
    if saved["location_text"]:
        return saved["location_text"]
    if saved["has_gps"]:
        return "GPS ya mkulima imeshirikiwa (jina la eneo halijathibitishwa)"
    return "Eneo halijathibitishwa"
