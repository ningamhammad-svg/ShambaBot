"""Farmer registration and GPS profile storage for ShambaBot.

Profiles are keyed by the WhatsApp sender number. GPS is optional and is only
stored when the farmer explicitly shares a WhatsApp location message.
"""
import json
import logging
import os
import tempfile
from pathlib import Path
from threading import RLock
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
# Tumia farmers.json iliyopo kwenye root ya repository ili code na GitHub
# zitumie njia moja. SHAMBABOT_DATA_DIR inaweza kubadilisha eneo kwa hosting.
DATA_DIR = Path(os.getenv("SHAMBABOT_DATA_DIR", ROOT))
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
    ("farm_size", "Shamba lako lina ukubwa gani? Taja ekari/heka au hektari; kama hujui andika 'sijui'."),
    ("soil_type", "Unajua aina ya udongo wa shamba lako? (Mfinyanzi, tifutifu, kichanga, au 'sijui'.)"),
]


def _load():
    if not FARMERS_FILE.exists():
        return {}
    try:
        data = json.loads(FARMERS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        logging.exception("Could not read farmer database")
        return {}


def _save(data):
    # Atomic replace prevents partially-written JSON if the process stops.
    fd, tmp = tempfile.mkstemp(prefix="farmers_", suffix=".json", dir=str(DATA_DIR))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, FARMERS_FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def get_farmer(phone):
    with _LOCK:
        return _load().get(str(phone), {})


def all_farmers():
    with _LOCK:
        return _load()


def _next_field(profile):
    for key, question in FIELDS:
        if not str(profile.get(key, "")).strip():
            return key, question
    return None, None


def start_registration(phone):
    with _LOCK:
        data = _load()
        profile = data.setdefault(str(phone), {
            "farmer_id": "TZ" + str(phone)[-8:],
            "phone": str(phone),
            "gps": None,
            "registration_status": "in_progress",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        key, question = _next_field(profile)
        profile["registration_status"] = "in_progress"
        data[str(phone)] = profile
        _save(data)
    return "Karibu ShambaBot! 🌱 Tujaze taarifa zako ili nikupatie ushauri unaozingatia eneo na shamba lako.\n\n" + (question if key else "Taarifa zako za msingi zimejazwa. Tafadhali nitumie GPS location ya shamba lako kwa kutumia WhatsApp: bonyeza alama ya 📎 au + → Location → Send your current location. GPS ni hiari.")


def process_registration_message(phone, message):
    """Return (handled, reply). Handles registration commands and active forms."""
    text = (message or "").strip()
    lower = text.lower()
    if lower in {"anza usajili", "jisajili", "sajili", "anza", "register"}:
        return True, start_registration(phone)
    if lower in {"wasifu", "taarifa zangu", "profile"}:
        profile = get_farmer(phone)
        if not profile:
            return True, start_registration(phone)
        return True, format_profile(profile)
    if lower in {"sasisha taarifa", "badili taarifa", "update profile"}:
        return True, start_registration(phone)

    with _LOCK:
        data = _load()
        profile = data.get(str(phone))
        if not profile:
            data[str(phone)] = {
                "farmer_id": "TZ" + str(phone)[-8:], "phone": str(phone),
                "gps": None, "registration_status": "in_progress",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            profile = data[str(phone)]
            _save(data)
            return True, start_registration(phone)
        if profile.get("registration_status") != "in_progress":
            return False, None
        key, _ = _next_field(profile)
        if not key:
            profile["registration_status"] = "complete"
            data[str(phone)] = profile
            _save(data)
            return True, "Asante! Taarifa zako zimehifadhiwa. 🌱\n\nIli nipate hali ya hewa ya karibu zaidi, unaweza kushare GPS location ya shamba lako kupitia WhatsApp: 📎/+ → Location → Send your current location. GPS ni hiari. Unaweza kuanza kuuliza maswali ya kilimo sasa."
        value = text[:500]
        if key in {"ward", "village", "soil_type", "farm_size"} and lower in {"sijui", "sijui kabisa", "unknown"}:
            value = "Haijulikani"
        profile[key] = value
        next_key, next_question = _next_field(profile)
        if next_key is None:
            profile["registration_status"] = "complete"
        data[str(phone)] = profile
        _save(data)
    if next_key:
        return True, "Nimehifadhi. Asante!\n\n" + next_question
    return True, "Asante! Taarifa zako zimehifadhiwa. 🌱\n\nIli nipate hali ya hewa ya karibu zaidi, unaweza kushare GPS location ya shamba lako kupitia WhatsApp: 📎/+ → Location → Send your current location. GPS ni hiari. Sasa unaweza kuuliza swali la kilimo."


def save_gps_location(phone, latitude, longitude, address=None):
    lat, lon = float(latitude), float(longitude)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("GPS coordinates are outside valid ranges")
    with _LOCK:
        data = _load()
        profile = data.setdefault(str(phone), {
            "farmer_id": "TZ" + str(phone)[-8:], "phone": str(phone),
            "registration_status": "in_progress",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        profile["gps"] = {
            "latitude": lat, "longitude": lon,
            "address": address or None,
            "shared_at": datetime.now(timezone.utc).isoformat(),
        }
        data[str(phone)] = profile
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
