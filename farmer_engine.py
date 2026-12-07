"""Farmer registration/profile storage for ShambaBot.

Targeted patch: preserves the existing JSON database layout while fixing
phone-key consistency and accepting several location fields in one message.
For production, SHAMBABOT_DATA_DIR must point to persistent disk storage.
"""
import json
import logging
import os
import tempfile
from pathlib import Path
from threading import RLock
from datetime import datetime, timezone
import re

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("SHAMBABOT_DATA_DIR", str(ROOT))).expanduser()
DATA_DIR.mkdir(parents=True, exist_ok=True)
FARMERS_FILE = DATA_DIR / "farmers.json"
_LOCK = RLock()

FIELDS = [
    ("name", "Jina lako nani?"),
    ("region", "Upo mkoa gani? Kwa sasa tunaanza na Morogoro au Mbeya, lakini unaweza kutaja mkoa wako."),
    ("district", "Upo wilaya gani?"),
    ("ward", "Upo kata gani? (Kama hujui, andika 'sijui'.)"),
    ("village", "Upo kijiji au mtaa gani?"),
    ("crops", "Unalima mazao gani? Unaweza kutaja zaidi ya zao moja."),
    ("farm_size", "Shamba lako lina ukubwa gani? Taja ekari/hekta; kama hujui andika 'sijui'."),
    ("soil_type", "Unajua aina ya udongo wa shamba lako? (Mfinyanzi, tifutifu, kichanga, au 'sijui'.)"),
]


def normalize_phone(phone):
    """Normalize Meta WhatsApp sender IDs to digits-only keys."""
    return re.sub(r"\D", "", str(phone or ""))


def _load():
    if not FARMERS_FILE.exists():
        return {}
    try:
        data = json.loads(FARMERS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            logging.error("Farmer database root must be a JSON object.")
            return {}
        return data
    except (OSError, json.JSONDecodeError):
        logging.exception("Could not read farmer database: %s", FARMERS_FILE)
        return {}


def _save(data):
    fd, tmp = tempfile.mkstemp(prefix="farmers_", suffix=".json", dir=str(DATA_DIR))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, FARMERS_FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _find_profile(data, phone):
    key = normalize_phone(phone)
    if key in data:
        return key, data[key]
    # Migrate older keys that may contain +, spaces or punctuation.
    for old_key, profile in list(data.items()):
        if normalize_phone(old_key) == key and key:
            data[key] = profile
            if old_key != key:
                del data[old_key]
            return key, profile
    return key, None


def get_farmer(phone):
    with _LOCK:
        data = _load()
        _, profile = _find_profile(data, phone)
        return profile or {}


def all_farmers():
    with _LOCK:
        return _load()


def _next_field(profile):
    for key, question in FIELDS:
        if not str(profile.get(key, "")).strip():
            return key, question
    return None, None


def _is_unknown(value):
    return value.strip().lower() in {"sijui", "sijui kabisa", "unknown", "haijui"}


def _parse_location_bundle(text):
    """Parse a natural one-line location such as:
    'Morogoro, wilaya ya Kilosa, kata ya Kimamba, kijiji cha Kimamba'.
    Returns only fields explicitly present in the text.
    """
    raw = " ".join((text or "").strip().split())
    found = {}

    patterns = [
        ("region", r"(?:mkoa(?:\s+wa)?\s+)([^,;]+)"),
        ("district", r"wilaya(?:\s+ya)?\s+([^,;]+)"),
        ("ward", r"kata(?:\s+ya)?\s+([^,;]+)"),
        ("village", r"kijiji(?:\s+cha)?\s+([^,;]+)|mtaa(?:\s+wa)?\s+([^,;]+)"),
    ]
    for field, pattern in patterns:
        match = re.search(pattern, raw, flags=re.IGNORECASE)
        if match:
            value = next((g for g in match.groups() if g), "").strip(" .")
            if value:
                found[field] = value

    # If message starts with a region name and includes labelled lower levels.
    if "region" not in found and any(k in found for k in ("district", "ward", "village")):
        first = re.split(r"[,;]", raw, maxsplit=1)[0].strip()
        first = re.sub(r"^(mkoa(?:\s+wa)?\s+)", "", first, flags=re.IGNORECASE).strip()
        if first:
            found["region"] = first

    return found


def _new_profile(phone):
    key = normalize_phone(phone)
    return {
        "farmer_id": "TZ" + (key[-8:] if key else "UNKNOWN"),
        "phone": key,
        "gps": None,
        "registration_status": "in_progress",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def start_registration(phone):
    with _LOCK:
        data = _load()
        key, profile = _find_profile(data, phone)
        if profile is None:
            profile = _new_profile(phone)
        next_key, question = _next_field(profile)
        if next_key is None:
            profile["registration_status"] = "complete"
            data[key] = profile
            _save(data)
            return "Taarifa zako tayari zimekamilika. 🌱 Unaweza kuuliza swali la kilimo au kutuma WASIFU kuona taarifa zako."
        profile["registration_status"] = "in_progress"
        data[key] = profile
        _save(data)
    return "Karibu ShambaBot! 🌱 Tujaze taarifa zako ili nikupatie ushauri unaozingatia eneo na shamba lako.\n\n" + question


def _finish_or_next(data, key, profile):
    next_key, next_question = _next_field(profile)
    if next_key is None:
        profile["registration_status"] = "complete"
        data[key] = profile
        _save(data)
        return "Asante! Taarifa zako zimehifadhiwa. 🌱\n\nUnaweza sasa kuuliza maswali ya kilimo. GPS ya shamba ni hiari; ukitaka, tuma location kupitia WhatsApp."
    profile["registration_status"] = "in_progress"
    data[key] = profile
    _save(data)
    return "Nimehifadhi. Asante!\n\n" + next_question


def process_registration_message(phone, message):
    """Return (handled, reply). Only consumes messages during an active form."""
    text = (message or "").strip()
    lower = text.lower()
    key_phone = normalize_phone(phone)

    if lower in {"wasifu", "taarifa zangu", "profile"}:
        profile = get_farmer(phone)
        if not profile:
            return True, start_registration(phone)
        return True, format_profile(profile)

    if lower in {"anza usajili", "jisajili", "sajili", "anza", "register"}:
        profile = get_farmer(phone)
        if profile and _next_field(profile)[0] is None:
            return True, "Taarifa zako tayari zimekamilika. Tuma SASISHA TAARIFA ukitaka kuzibadilisha."
        return True, start_registration(phone)

    if lower in {"sasisha taarifa", "badili taarifa", "update profile"}:
        with _LOCK:
            data = _load()
            key, profile = _find_profile(data, phone)
            if profile is None:
                profile = _new_profile(phone)
            profile["registration_status"] = "in_progress"
            data[key] = profile
            _save(data)
            field, question = _next_field(profile)
        return True, ("Hakuna taarifa inayokosekana kwenye wasifu wako." if field is None
                      else "Tuanze kukagua taarifa zako. " + question)

    with _LOCK:
        data = _load()
        key, profile = _find_profile(data, phone)
        if profile is None:
            profile = _new_profile(phone)
            data[key] = profile
            _save(data)
            return True, "Karibu ShambaBot! 🌱 Tujaze taarifa zako ili nikupatie ushauri unaozingatia eneo na shamba lako.\n\n" + FIELDS[0][1]

        field, _ = _next_field(profile)
        # A complete profile must never be pushed back into registration by a normal question.
        if field is None:
            profile["registration_status"] = "complete"
            data[key] = profile
            _save(data)
            return False, None

        # When the bot asks for region/district/ward/village, accept a complete
        # labelled location bundle in one WhatsApp message.
        if field in {"region", "district", "ward", "village"}:
            bundle = _parse_location_bundle(text)
            if bundle:
                for location_field, value in bundle.items():
                    if not str(profile.get(location_field, "")).strip():
                        profile[location_field] = "Haijulikani" if _is_unknown(value) else value[:120]
                return True, _finish_or_next(data, key, profile)

        value = "Haijulikani" if _is_unknown(text) else text[:500]
        profile[field] = value
        return True, _finish_or_next(data, key, profile)


def save_gps_location(phone, latitude, longitude, address=None):
    lat, lon = float(latitude), float(longitude)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("GPS coordinates are outside valid ranges")
    with _LOCK:
        data = _load()
        key, profile = _find_profile(data, phone)
        if profile is None:
            profile = _new_profile(phone)
        profile["gps"] = {
            "latitude": lat, "longitude": lon,
            "address": address or None,
            "shared_at": datetime.now(timezone.utc).isoformat(),
        }
        data[key] = profile
        _save(data)
    return profile


def format_profile(profile):
    gps = profile.get("gps") or {}
    lines = [
        "👨🏽‍🌾 WASIFU WAKO WA SHAMBABOT",
        f"Jina: {profile.get('name', 'Haijawekwa')}",
        f"Eneo: {profile.get('village', '—')}, {profile.get('ward', '—')}, {profile.get('district', '—')}, {profile.get('region', '—')}",
        f"Mazao: {profile.get('crops', '—')}",
        f"Ukubwa wa shamba: {profile.get('farm_size', '—')}",
        f"Aina ya udongo: {profile.get('soil_type', '—')}",
        f"GPS: {'Imepokelewa' if gps else 'Haijashirikiwa'}",
        "\nKutaka kubadilisha taarifa, tuma: SASISHA TAARIFA",
    ]
    return "\n".join(lines)


def profile_context(phone):
    profile = get_farmer(phone)
    if not profile:
        return "Wasifu wa mkulima bado haujajazwa."
    gps = profile.get("gps") or {}
    return (
        "TAARIFA ZA MKULIMA (zinazotolewa na mkulima mwenyewe):\n"
        f"Jina: {profile.get('name', 'Haijulikani')}\n"
        f"Mkoa: {profile.get('region', 'Haijulikani')}\n"
        f"Wilaya: {profile.get('district', 'Haijulikani')}\n"
        f"Kata: {profile.get('ward', 'Haijulikani')}\n"
        f"Kijiji/Mtaa: {profile.get('village', 'Haijulikani')}\n"
        f"Mazao: {profile.get('crops', 'Haijulikani')}\n"
        f"Ukubwa wa shamba: {profile.get('farm_size', 'Haijulikani')}\n"
        f"Udongo: {profile.get('soil_type', 'Haijulikani')}\n"
        f"GPS: {gps.get('latitude', 'Haijapatikana')}, {gps.get('longitude', 'Haijapatikana')}\n"
        "Tumia taarifa hizi kuweka muktadha wa majibu. Usidai kuwa una data ya hali ya hewa au bei za sasa bila chanzo cha moja kwa moja."
    )
