
"""Farmer registration/profile storage for ShambaBot."""

import json
import logging
import os
import re
import tempfile
import math

from pathlib import Path
from threading import RLock
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parent

DATA_DIR = Path(os.getenv("SHAMBABOT_DATA_DIR", str(ROOT)))
DATA_DIR.mkdir(parents=True, exist_ok=True)

FARMERS_FILE = DATA_DIR / "farmers.json"

_LOCK = RLock()


FIELDS = [
    ("name", "Jina lako nani?"),
    ("region", "Upo mkoa gani?"),
    ("district", "Upo wilaya gani?"),
    ("ward", "Upo kata gani? (Kama hujui, andika 'sijui'.)"),
    ("village", "Upo kijiji au mtaa gani? (Kama hujui, andika 'sijui'.)"),
    ("crops", "Unalima mazao gani? Unaweza kutaja zaidi ya zao moja."),
    ("farm_size", "Shamba lako lina ukubwa gani? Taja ekari/hekta au andika 'sijui'."),
    ("soil_type", "Unajua aina ya udongo wa shamba lako? (Tifutifu, mfinyanzi, kichanga au 'sijui'.)"),
]


UNKNOWN = {
    "sijui",
    "sijui kabisa",
    "unknown",
    "haijulikani",
    "sina uhakika"
}


# =====================================
# PHONE NORMALIZATION
# =====================================

def normalize_phone(phone):
    """Normalize WhatsApp sender IDs to digits without guessing country codes."""
    value = str(phone or "").strip()
    # WhatsApp IDs may arrive as 255... or 255...@c.us from other gateways.
    if "@" in value:
        value = value.split("@", 1)[0]
    return re.sub(r"\D", "", value)


def _now():

    return datetime.now(timezone.utc).isoformat()


# =====================================
# DATABASE
# =====================================

def _load():

    if not FARMERS_FILE.exists():
        return {}

    try:

        raw = json.loads(
            FARMERS_FILE.read_text(encoding="utf-8")
        )

        if not isinstance(raw, dict):
            return {}

        clean = {}

        for key, profile in raw.items():

            if not isinstance(profile, dict):
                continue

            canonical = normalize_phone(
                profile.get("phone") or key
            )

            if canonical:

                profile["phone"] = canonical

                clean[canonical] = profile

        return clean

    except (OSError, json.JSONDecodeError):

        logging.exception(
            "Could not read farmer database"
        )

        return {}


def _save(data):

    fd, tmp = tempfile.mkstemp(
        prefix="farmers_",
        suffix=".json",
        dir=str(DATA_DIR)
    )

    try:

        with os.fdopen(fd, "w", encoding="utf-8") as f:

            json.dump(
                data,
                f,
                ensure_ascii=False,
                indent=2
            )

            f.flush()
            os.fsync(f.fileno())

        os.replace(tmp, FARMERS_FILE)

    finally:

        if os.path.exists(tmp):
            os.unlink(tmp)


# =====================================
# NEW FARMER PROFILE
# =====================================

def _new_profile(phone):

    return {
        "farmer_id": "TZ" + phone[-8:],
        "phone": phone,
        "name": "",
        "region": "",
        "district": "",
        "ward": "",
        "village": "",
        "crops": "",
        "farm_size": "",
        "soil_type": "",
        "gps": None,
        "registration_status": "in_progress",
        "created_at": _now(),
        "updated_at": _now()
    }


def get_farmer(phone):

    key = normalize_phone(phone)

    with _LOCK:

        return _load().get(key, {})


def all_farmers():

    with _LOCK:

        return _load()


# =====================================
# REGISTRATION PROGRESS
# =====================================

def _next_field(profile):

    for key, question in FIELDS:

        if not str(profile.get(key, "")).strip():

            return key, question

    return None, None


def start_registration(phone):

    key = normalize_phone(phone)

    if not key:

        return (
            "Sijaweza kutambua namba yako ya WhatsApp. "
            "Tafadhali jaribu tena."
        )

    with _LOCK:

        data = _load()

        profile = data.setdefault(
            key,
            _new_profile(key)
        )

        field, question = _next_field(profile)

        profile["registration_status"] = (
            "in_progress" if field else "complete"
        )

        profile["updated_at"] = _now()

        _save(data)

    if not field:

        return (
            "Taarifa zako za msingi tayari zimekamilika. "
            "Tuma WASIFU kuona taarifa zako au "
            "SASISHA TAARIFA kuzibadilisha."
        )

    return (
        "Karibu ShambaBot! 🌱 "
        "Tujaze taarifa zako ili nikupatie ushauri "
        "unaohusiana na eneo na shamba lako.\n\n"
        + question
    )


# =====================================
# SMART LOCATION PARSER
# =====================================

def _parse_location_bundle(text):

    s = re.sub(r"\s+", " ", text.strip())

    found = {}

    patterns = {

        "region": (
            r"\bmkoa(?:\s+wa)?\s+([^,;]+)"
        ),

        "district": (
            r"\bwilaya(?:\s+ya)?\s+([^,;]+)"
        ),

        "ward": (
            r"\bkata(?:\s+ya)?\s+([^,;]+)"
        ),

        "village": (
            r"\b(?:kijiji(?:\s+cha)?|mtaa(?:\s+wa)?)\s+([^,;]+)"
        )
    }

    for field, pattern in patterns.items():

        match = re.search(
            pattern,
            s,
            flags=re.I
        )

        if match:

            value = match.group(1).strip(" .")

            value = re.split(
                r"\s+(?:wilaya|kata|kijiji|mtaa)\s+(?:ya|cha|wa)?\s*",
                value,
                flags=re.I
            )[0]

            if value:

                found[field] = value[:120]

    # Mfano: "nipo Morogoro"
    if "region" not in found:

        match = re.search(
            r"\b(?:nipo|ninaishi|naishi|ninatoka|upo|tupo)\s+(?:mkoa wa\s+)?([A-Za-zÀ-ÿ -]{2,40}?)(?=,|;|$)",
            s,
            flags=re.I
        )

        if match:

            value = match.group(1).strip()

            excluded = {
                "sijui",
                "sina uhakika",
                "hapa"
            }

            if value.casefold() not in excluded:

                found["region"] = value

    return found


# =====================================
# REGISTRATION MESSAGE PARSER
# =====================================

def _parse_name_and_location(text, profile):

    """
    Mfano:
    Ahmed, nipo Morogoro

    Matokeo:
    name = Ahmed
    region = Morogoro
    """

    result = {}

    s = text.strip()

    if not profile.get("name"):

        patterns = [
            r"^(?:jina langu ni|naitwa|mimi ni)\s+([^,;]+)",
            r"^([^,;]+),\s*(?:nipo|naishi|ninatoka|ninaishi)\b"
        ]

        for pattern in patterns:

            match = re.search(
                pattern,
                s,
                flags=re.I
            )

            if match:

                name = match.group(1).strip()

                name = re.sub(
                    r"^(?:bwana|ndugu)\s+",
                    "",
                    name,
                    flags=re.I
                )

                if name:

                    result["name"] = name[:100]

                    break

    result.update(
        _parse_location_bundle(s)
    )

    return result


# =====================================
# REGISTRATION COMPLETE MESSAGE
# =====================================

def _complete_message():

    return (
        "Hongera! 🎉🌱\n\n"
        "Usajili wako wa ShambaBot umekamilika.\n\n"
        "Taarifa zako zimehifadhiwa.\n\n"
        "Sasa unaweza kuniuliza maswali kuhusu:\n"
        "🌦️ Hali ya hewa na utabiri wa TMA\n"
        "🌽 Ushauri wa kilimo\n"
        "🐛 Magonjwa na wadudu wa mimea\n"
        "💰 Bei za mazao sokoni\n\n"
        "Unaweza pia kushare GPS ya shamba lako "
        "kupitia WhatsApp → Location.\n\n"
        "Tuma WASIFU kuona taarifa zako."
    )


# =====================================
# PROCESS REGISTRATION
# =====================================

def process_registration_message(phone, message):

    key = normalize_phone(phone)

    text = (message or "").strip()

    lower = text.casefold()

    if not key:

        return (
            True,
            "Samahani, sijaweza kutambua namba yako ya WhatsApp."
        )

    # START REGISTRATION

    if lower in {
        "anza usajili",
        "jisajili",
        "sajili",
        "anza",
        "register"
    }:

        return True, start_registration(key)

    # VIEW PROFILE

    if lower in {
        "wasifu",
        "taarifa zangu",
        "profile"
    }:

        profile = get_farmer(key)

        if profile:

            return True, format_profile(profile)

        return True, start_registration(key)

    # UPDATE PROFILE: use explicit field edits to avoid reopening a completed
    # registration that has no missing required fields.
    if lower in {"sasisha taarifa", "badili taarifa", "update profile"}:
        profile = get_farmer(key)
        if not profile:
            return True, start_registration(key)
        return True, (
            "Unaweza kusasisha sehemu yoyote kwa kutumia amri hizi:\n\n"
            "BADILI: jina=Jina Jipya\n"
            "BADILI: mkoa=Morogoro\n"
            "BADILI: wilaya=Kilosa\n"
            "BADILI: kata=Kimamba\n"
            "BADILI: kijiji=Kijiji Jina\n"
            "BADILI: mazao=Mahindi, maharage\n"
            "BADILI: ukubwa=Ekari 5\n"
            "BADILI: udongo=Kichanga\n\n"
            "Tuma amri moja kwa kila sehemu unayotaka kubadilisha."
        )

    # UPDATE ONE FIELD

    if lower.startswith("badili:"):

        return _update_field_command(key, text)

    # NORMAL REGISTRATION PROCESS

    with _LOCK:

        data = _load()

        profile = data.get(key)

        # FIRST CONTACT

        if not profile:

            data[key] = _new_profile(key)

            _save(data)

            return True, start_registration(key)

        # ALREADY COMPLETED

        if profile.get("registration_status") == "complete":

            return False, None

        # SMART PARSING

        parsed = _parse_name_and_location(
            text,
            profile
        )

        for field, value in parsed.items():

            if field in {
                "name",
                "region",
                "district",
                "ward",
                "village"
            }:

                profile[field] = value

        # FIND NEXT REQUIRED FIELD

        next_field, next_question = _next_field(profile)

        # IF MESSAGE DID NOT CONTAIN MULTIPLE FIELDS,
        # SAVE IT TO THE CURRENT EXPECTED FIELD.

        if not parsed and next_field:

            value = text[:500]

            if lower in UNKNOWN:
                value = "Haijulikani"

            profile[next_field] = value

        # RECHECK PROGRESS

        next_field, next_question = _next_field(profile)

        profile["registration_status"] = (
            "in_progress" if next_field else "complete"
        )

        profile["updated_at"] = _now()

        data[key] = profile

        _save(data)

    if next_field:

        return (
            True,
            "Nimehifadhi. Asante! 🌱\n\n"
            + next_question
        )

    return True, _complete_message()


# =====================================
# UPDATE FIELD COMMAND
# =====================================

def _update_field_command(phone, text):

    body = text.split(":", 1)[1].strip()

    if "=" not in body:

        return True, (
            "Tumia muundo: BADILI: mkoa=Morogoro\n\n"
            "Unaweza kubadilisha jina, mkoa, wilaya, "
            "kata, kijiji, mazao, ukubwa au udongo."
        )

    label, value = [
        x.strip()
        for x in body.split("=", 1)
    ]

    aliases = {

        "jina": "name",
        "mkoa": "region",
        "wilaya": "district",
        "kata": "ward",
        "kijiji": "village",
        "mazao": "crops",
        "ukubwa": "farm_size",
        "udongo": "soil_type"
    }

    field = aliases.get(label.casefold())

    if not field or not value:

        return True, (
            "Sehemu haijatambulika. "
            "Tumia jina, mkoa, wilaya, kata, kijiji, "
            "mazao, ukubwa au udongo."
        )

    with _LOCK:

        data = _load()

        profile = data.get(phone) or _new_profile(phone)

        profile[field] = value[:500]

        profile["registration_status"] = (
            "complete"
            if not _next_field(profile)[0]
            else "in_progress"
        )

        profile["updated_at"] = _now()

        data[phone] = profile

        _save(data)

    return (
        True,
        "Nimesasisha taarifa yako. 🌱\n\n"
        + format_profile(profile)
    )


# =====================================
# GPS LOCATION
# =====================================

def save_gps_location(phone, latitude, longitude, address=None):

    key = normalize_phone(phone)

    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        raise ValueError("GPS coordinates lazima ziwe namba.")

    if not key or not (
        math.isfinite(lat) and math.isfinite(lon)
        and -90 <= lat <= 90
        and -180 <= lon <= 180
    ):

        raise ValueError(
            "Namba au GPS coordinates si sahihi."
        )

    with _LOCK:

        data = _load()

        profile = data.setdefault(
            key,
            _new_profile(key)
        )

        profile["gps"] = {

            "latitude": lat,
            "longitude": lon,
            "address": address or None,
            "shared_at": _now()
        }

        profile["updated_at"] = _now()

        data[key] = profile

        _save(data)

    return profile


# =====================================
# FORMAT FARMER PROFILE
# =====================================

def format_profile(profile):

    if not profile:

        return (
            "Sina wasifu wako bado. "
            "Tuma JISajili kuanza."
        )

    gps = profile.get("gps") or {}

    return "\n".join([

        "👨🏽‍🌾 WASIFU WAKO WA SHAMBABOT",

        f"Jina: {profile.get('name') or 'Haijawekwa'}",

        (
            f"Eneo: {profile.get('village') or '—'}, "
            f"{profile.get('ward') or '—'}, "
            f"{profile.get('district') or '—'}, "
            f"{profile.get('region') or '—'}"
        ),

        f"Mazao: {profile.get('crops') or '—'}",

        f"Ukubwa wa shamba: {profile.get('farm_size') or '—'}",

        f"Aina ya udongo: {profile.get('soil_type') or '—'}",

        f"GPS: {'Imepokelewa' if gps else 'Haijashirikiwa'}",

        "Kubadilisha taarifa: SASISHA TAARIFA",

        "Kubadilisha kipengele: BADILI: mkoa=Morogoro"
    ])


# =====================================
# FARMER CONTEXT FOR AI
# =====================================

def profile_context(phone):

    p = get_farmer(phone)

    if not p:

        return "Wasifu wa mkulima haujapatikana."

    gps = p.get("gps") or {}

    return (
        "WASIFU WA MKULIMA (taarifa alizotoa mwenyewe):\n"

        f"Jina: {p.get('name') or 'Haijulikani'}\n"

        f"Mkoa: {p.get('region') or 'Haijulikani'}\n"

        f"Wilaya: {p.get('district') or 'Haijulikani'}\n"

        f"Kata: {p.get('ward') or 'Haijulikani'}\n"

        f"Kijiji/Mtaa: {p.get('village') or 'Haijulikani'}\n"

        f"Mazao: {p.get('crops') or 'Haijulikani'}\n"

        f"Ukubwa: {p.get('farm_size') or 'Haijulikani'}\n"

        f"Udongo: {p.get('soil_type') or 'Haijulikani'}\n"

        f"GPS: {gps.get('latitude', 'Haijapatikana')}, "
        f"{gps.get('longitude', 'Haijapatikana')}\n"

        "Usidai kuwa GPS imethibitisha jina la kijiji "
        "bila reverse-geocoding iliyothibitishwa."
    )
