"""Farmer registration/profile storage for ShambaBot.
Uses normalized WhatsApp IDs and atomic JSON writes. Set SHAMBABOT_DATA_DIR
to a persistent disk path in production.
"""
import json, logging, os, re, tempfile
from pathlib import Path
from threading import RLock
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv('SHAMBABOT_DATA_DIR', str(ROOT)))
DATA_DIR.mkdir(parents=True, exist_ok=True)
FARMERS_FILE = DATA_DIR / 'farmers.json'
_LOCK = RLock()

FIELDS = [
    ('name', 'Jina lako nani?'),
    ('region', 'Upo mkoa gani?'),
    ('district', 'Upo wilaya gani?'),
    ('ward', "Upo kata gani? (Kama hujui, andika 'sijui'.)"),
    ('village', "Upo kijiji au mtaa gani? (Kama hujui, andika 'sijui'.)"),
    ('crops', 'Unalima mazao gani? Unaweza kutaja zaidi ya zao moja.'),
    ('farm_size', "Shamba lako lina ukubwa gani? Taja ekari/hekta au andika 'sijui'."),
    ('soil_type', "Unajua aina ya udongo wa shamba lako? (Tifutifu, mfinyanzi, kichanga au 'sijui'.)"),
]
UNKNOWN = {'sijui', 'sijui kabisa', 'unknown', 'haijulikani', 'sina uhakika'}


def normalize_phone(phone):
    """WhatsApp Cloud API sender IDs are country-code digits; normalize formatting."""
    digits = re.sub(r'\D', '', str(phone or ''))
    return digits


def _now():
    return datetime.now(timezone.utc).isoformat()


def _load():
    if not FARMERS_FILE.exists():
        return {}
    try:
        raw = json.loads(FARMERS_FILE.read_text(encoding='utf-8'))
        if not isinstance(raw, dict):
            return {}
        # Migrate older keys such as +255..., 255 ... into canonical digits.
        clean = {}
        for key, profile in raw.items():
            if not isinstance(profile, dict):
                continue
            canonical = normalize_phone(profile.get('phone') or key)
            if canonical:
                profile['phone'] = canonical
                clean[canonical] = profile
        return clean
    except (OSError, json.JSONDecodeError):
        logging.exception('Could not read farmer database')
        return {}


def _save(data):
    fd, tmp = tempfile.mkstemp(prefix='farmers_', suffix='.json', dir=str(DATA_DIR))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp, FARMERS_FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _new_profile(phone):
    return {
        'farmer_id': 'TZ' + phone[-8:], 'phone': phone, 'gps': None,
        'registration_status': 'in_progress', 'created_at': _now(),
        'updated_at': _now()
    }


def get_farmer(phone):
    key = normalize_phone(phone)
    with _LOCK:
        return _load().get(key, {})


def all_farmers():
    with _LOCK:
        return _load()


def _next_field(profile):
    for key, question in FIELDS:
        if not str(profile.get(key, '')).strip():
            return key, question
    return None, None


def start_registration(phone):
    key = normalize_phone(phone)
    if not key:
        return 'Sijaweza kutambua namba yako ya WhatsApp. Tafadhali jaribu tena.'
    with _LOCK:
        data = _load()
        profile = data.setdefault(key, _new_profile(key))
        field, question = _next_field(profile)
        profile['registration_status'] = 'in_progress' if field else 'complete'
        profile['updated_at'] = _now()
        _save(data)
    if not field:
        return 'Taarifa zako za msingi tayari zimekamilika. Tuma WASIFU kuona taarifa zako au SASISHA TAARIFA kuzibadilisha.'
    return 'Karibu ShambaBot! 🌱 Tujaze taarifa zako ili nikupatie ushauri unaozingatia eneo na shamba lako.\n\n' + question


def _parse_location_bundle(text):
    """Extract multiple administrative fields from one natural-language message."""
    s = re.sub(r'\s+', ' ', text.strip())
    patterns = {
        'region': r'(?:mkoa(?:\s+wa)?\s+)([^,;]+)',
        'district': r'(?:wilaya(?:\s+ya)?\s+)([^,;]+)',
        'ward': r'(?:kata(?:\s+ya)?\s+)([^,;]+)',
        'village': r'(?:kijiji(?:\s+cha)?|mtaa(?:\s+wa)?)\s+([^,;]+)',
    }
    found = {}
    for field, pattern in patterns.items():
        match = re.search(pattern, s, flags=re.I)
        if match:
            value = match.group(1).strip(' .')
            value = re.split(r'\s+(?:wilaya|kata|kijiji|mtaa)\s+(?:ya|cha|wa)?\s*', value, flags=re.I)[0]
            if value:
                found[field] = value[:120]
    # Common compact style: "Morogoro, wilaya ya Kilosa, kata ya Kimamba, kijiji cha Kimamba"
    if 'region' not in found:
        m = re.match(r'^\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ -]{1,40})\s*,', s)
        if m and not re.search(r'\b(wilaya|kata|kijiji|mtaa)\b', m.group(1), re.I):
            found['region'] = m.group(1).strip()
    return found


def _complete_message():
    return ('Asante! Taarifa zako zimehifadhiwa. 🌱\n\n'
            'Unaweza kushare GPS ya shamba lako kupitia WhatsApp: 📎/+ → Location → Send your current location. GPS ni hiari.\n'
            'Sasa unaweza kuuliza swali la kilimo. Tuma WASIFU kuona taarifa zako.')


def process_registration_message(phone, message):
    """Return (handled, reply). Completed profiles are never pushed into registration by normal questions."""
    key = normalize_phone(phone)
    text = (message or '').strip()
    lower = text.casefold()
    if not key:
        return True, 'Samahani, sijaweza kutambua namba yako ya WhatsApp.'

    if lower in {'anza usajili', 'jisajili', 'sajili', 'anza', 'register'}:
        return True, start_registration(key)
    if lower in {'wasifu', 'taarifa zangu', 'profile'}:
        profile = get_farmer(key)
        return (True, format_profile(profile)) if profile else (True, start_registration(key))
    if lower in {'sasisha taarifa', 'badili taarifa', 'update profile'}:
        with _LOCK:
            data = _load(); profile = data.setdefault(key, _new_profile(key))
            profile['registration_status'] = 'in_progress'
            # Keep existing values; prompt first missing field. User can change fields by sending "badili: field=value".
            data[key] = profile; _save(data)
        return True, start_registration(key)
    if lower.startswith('badili:'):
        return _update_field_command(key, text)

    with _LOCK:
        data = _load()
        profile = data.get(key)
        if not profile:
            data[key] = _new_profile(key); _save(data)
            return True, start_registration(key)
        if profile.get('registration_status') != 'in_progress':
            return False, None

        # If the user provides region/district/ward/village together, capture all at once.
        bundle = _parse_location_bundle(text)
        for field, value in bundle.items():
            profile[field] = value

        field, _question = _next_field(profile)
        if not bundle and field:
            value = text[:500]
            if lower in UNKNOWN and field in {'ward', 'village', 'farm_size', 'soil_type'}:
                value = 'Haijulikani'
            profile[field] = value

        next_field, next_question = _next_field(profile)
        profile['registration_status'] = 'in_progress' if next_field else 'complete'
        profile['updated_at'] = _now()
        data[key] = profile; _save(data)

    if next_field:
        return True, 'Nimehifadhi. Asante!\n\n' + next_question
    return True, _complete_message()


def _update_field_command(phone, text):
    body = text.split(':', 1)[1].strip()
    if '=' not in body:
        return True, 'Tumia muundo: BADILI: mkoa=Morogoro (au jina=..., wilaya=..., kata=..., kijiji=..., mazao=..., ukubwa=..., udongo=...)'
    label, value = [x.strip() for x in body.split('=', 1)]
    aliases = {'jina':'name','mkoa':'region','wilaya':'district','kata':'ward','kijiji':'village','mazao':'crops','ukubwa':'farm_size','udongo':'soil_type'}
    field = aliases.get(label.casefold())
    if not field or not value:
        return True, 'Sehemu haijatambulika. Tumia jina, mkoa, wilaya, kata, kijiji, mazao, ukubwa au udongo.'
    with _LOCK:
        data = _load(); profile = data.get(phone) or _new_profile(phone)
        profile[field] = value[:500]; profile['registration_status'] = 'complete' if not _next_field(profile)[0] else 'in_progress'; profile['updated_at'] = _now()
        data[phone] = profile; _save(data)
    return True, 'Nimesasisha taarifa yako.\n\n' + format_profile(profile)


def save_gps_location(phone, latitude, longitude, address=None):
    key = normalize_phone(phone)
    lat, lon = float(latitude), float(longitude)
    if not key or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError('Namba au GPS coordinates si sahihi.')
    with _LOCK:
        data = _load(); profile = data.setdefault(key, _new_profile(key))
        profile['gps'] = {'latitude':lat,'longitude':lon,'address':address or None,'shared_at':_now()}
        profile['updated_at'] = _now(); data[key] = profile; _save(data)
    return profile


def format_profile(profile):
    if not profile:
        return 'Sina wasifu wako bado. Tuma JISajili kuanza.'
    gps = profile.get('gps') or {}
    return '\n'.join([
        '👨🏽‍🌾 WASIFU WAKO WA SHAMBABOT',
        f"Jina: {profile.get('name') or 'Haijawekwa'}",
        f"Eneo: {profile.get('village') or '—'}, {profile.get('ward') or '—'}, {profile.get('district') or '—'}, {profile.get('region') or '—'}",
        f"Mazao: {profile.get('crops') or '—'}", f"Ukubwa wa shamba: {profile.get('farm_size') or '—'}",
        f"Aina ya udongo: {profile.get('soil_type') or '—'}",
        f"GPS: {'Imepokelewa' if gps else 'Haijashirikiwa'}",
        'Kubadilisha taarifa: SASISHA TAARIFA; kubadilisha kipengele kimoja: BADILI: mkoa=Morogoro'
    ])


def profile_context(phone):
    p = get_farmer(phone)
    if not p: return 'Wasifu wa mkulima haujapatikana.'
    gps = p.get('gps') or {}
    return ('WASIFU WA MKULIMA (taarifa alizotoa mwenyewe):\n'
            f"Jina: {p.get('name','Haijulikani')}\nMkoa: {p.get('region','Haijulikani')}\n"
            f"Wilaya: {p.get('district','Haijulikani')}\nKata: {p.get('ward','Haijulikani')}\n"
            f"Kijiji/Mtaa: {p.get('village','Haijulikani')}\nMazao: {p.get('crops','Haijulikani')}\n"
            f"Ukubwa: {p.get('farm_size','Haijulikani')}\nUdongo: {p.get('soil_type','Haijulikani')}\n"
            f"GPS: {gps.get('latitude','Haijapatikana')}, {gps.get('longitude','Haijapatikana')}\n"
            'Usidai kuwa GPS imethibitisha jina la kijiji bila reverse-geocoding iliyothibitishwa.')
