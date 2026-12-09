import requests
import logging
import re

from bs4 import BeautifulSoup
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo


# =====================================
# CONFIGURATION
# =====================================

TMA_10DAY_URL = (
    "https://meteo.go.tz/index.php/ten_days_forecasts"
)

TMA_HOME_URL = "https://www.meteo.go.tz/"

TIMEOUT = 25

TZ = ZoneInfo("Africa/Dar_es_Salaam")

logger = logging.getLogger("ShambaBot.TMA")


MONTHS = {
    "januari": 1,
    "january": 1,
    "februari": 2,
    "february": 2,
    "march": 3,
    "mach": 3,
    "april": 4,
    "aprili": 4,
    "may": 5,
    "mei": 5,
    "june": 6,
    "juni": 6,
    "july": 7,
    "julai": 7,
    "august": 8,
    "agosti": 8,
    "september": 9,
    "septemba": 9,
    "october": 10,
    "oktoba": 10,
    "november": 11,
    "novemba": 11,
    "december": 12,
    "desemba": 12
}


# =====================================
# HTTP REQUEST
# =====================================

def fetch_tma_page(url):

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/120 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml"
    }

    response = requests.get(
        url,
        headers=headers,
        timeout=TIMEOUT
    )

    response.raise_for_status()

    response.encoding = response.apparent_encoding

    return response.text


# =====================================
# TEXT CLEANING
# =====================================

def clean_text(text):

    text = re.sub(r"\s+", " ", text or "")

    return text.strip()


# =====================================
# EXTRACT PAGE TEXT
# =====================================

def extract_tma_text(html):

    soup = BeautifulSoup(
        html,
        "html.parser"
    )

    for element in soup([
        "script",
        "style",
        "nav",
        "footer",
        "header",
        "noscript"
    ]):

        element.decompose()

    lines = []

    for element in soup.find_all([
        "h1",
        "h2",
        "h3",
        "h4",
        "p",
        "li",
        "td"
    ]):

        text = clean_text(
            element.get_text(" ", strip=True)
        )

        if text and len(text) > 15:

            lines.append(text)

    # Remove duplicates while preserving order.

    unique_lines = list(dict.fromkeys(lines))

    return unique_lines


# =====================================
# FIND FORECAST SECTION
# =====================================

def extract_forecast_section(lines):

    keywords = [
        "MWELEKEO WA HALI YA HEWA",
        "10 DAYS FORECAST",
        "UTABIRI WA SIKU KUMI",
        "UTABIRI WA HALI YA HEWA"
    ]

    start = None

    for index, line in enumerate(lines):

        upper = line.upper()

        if any(keyword in upper for keyword in keywords):

            start = index

            break

    if start is None:

        return []

    # Keep the forecast section, not the entire website.

    section = lines[start:start + 100]

    return section


# =====================================
# EXTRACT FORECAST DATES
# =====================================

def extract_forecast_dates(text):

    text = (text or "").casefold()

    pattern = (
        r"(\d{1,2})\s*[-–]\s*(\d{1,2})"
        r"\s+([a-zA-Z]+)[,\s]+(\d{4})"
    )

    matches = re.findall(
        pattern,
        text
    )

    for start_day, end_day, month_name, year in matches:

        month = MONTHS.get(month_name.casefold())

        if not month:
            continue

        try:

            start_date = date(
                int(year),
                month,
                int(start_day)
            )

            end_date = date(
                int(year),
                month,
                int(end_day)
            )

            if end_date < start_date:
                continue

            return start_date, end_date

        except ValueError:

            continue

    return None, None


# =====================================
# CHECK FORECAST FRESHNESS
# =====================================

def check_forecast_freshness(start_date, end_date):

    today = datetime.now(TZ).date()

    if not start_date or not end_date:

        return {
            "is_current": False,
            "covers_next_10_days": False,
            "message": (
                "Tarehe za utabiri hazikuweza kuthibitishwa."
            )
        }

    requested_end = today + timedelta(days=9)

    if end_date < today:

        return {
            "is_current": False,
            "covers_next_10_days": False,
            "message": (
                "Utabiri uliopatikana umepitwa na wakati."
            )
        }

    if start_date > today:

        return {
            "is_current": True,
            "covers_next_10_days": False,
            "message": (
                "Utabiri unaanza baadaye kuliko leo."
            )
        }

    if end_date < requested_end:

        return {
            "is_current": True,
            "covers_next_10_days": False,
            "message": (
                "Utabiri bado una siku zinazohusika, "
                "lakini haujafunika siku zote kumi zijazo."
            )
        }

    return {
        "is_current": True,
        "covers_next_10_days": True,
        "message": (
            "Tarehe za utabiri zinafunika siku kumi zijazo."
        )
    }


# =====================================
# LOCATION MATCHING
# =====================================

def analyze_location(location, forecast_text):

    location_lower = (location or "").casefold()

    forecast_lower = (forecast_text or "").casefold()

    if "kilosa" in forecast_lower:

        return {
            "matched": True,
            "level": "district",
            "message": (
                "Kilosa imetajwa moja kwa moja kwenye taarifa."
            )
        }

    if "morogoro" in location_lower:

        if "morogoro" in forecast_lower:

            return {
                "matched": True,
                "level": "regional",
                "message": (
                    "Morogoro imetajwa kwenye taarifa, "
                    "lakini utabiri wa Kilosa haujathibitishwa "
                    "moja kwa moja."
                )
            }

    if "morogoro" in forecast_lower:

        return {
            "matched": False,
            "level": "regional",
            "message": (
                "Taarifa inataja Morogoro, lakini "
                "haitoi uthibitisho wa eneo mahsusi."
            )
        }

    return {
        "matched": False,
        "level": "unknown",
        "message": (
            "Eneo lililoombwa halijapatikana moja kwa moja "
            "kwenye taarifa iliyosomwa."
        )
    }


# =====================================
# READ TMA FORECAST
# =====================================

def read_tma_forecast():

    try:

        logger.info(
            "Opening official TMA forecast page."
        )

        html = fetch_tma_page(
            TMA_10DAY_URL
        )

        lines = extract_tma_text(html)

        if not lines:

            return {
                "success": False,
                "message": (
                    "Ukurasa wa TMA umefunguka lakini "
                    "hakuna maandishi yanayosomeka."
                ),
                "source": TMA_10DAY_URL
            }

        section = extract_forecast_section(lines)

        if not section:

            return {
                "success": False,
                "message": (
                    "Sehemu ya utabiri wa siku kumi "
                    "haikupatikana kwenye ukurasa wa TMA."
                ),
                "source": TMA_10DAY_URL
            }

        forecast_text = "\n".join(section)

        start_date, end_date = extract_forecast_dates(
            forecast_text
        )

        freshness = check_forecast_freshness(
            start_date,
            end_date
        )

        retrieved_at = datetime.now(TZ).strftime(
            "%d/%m/%Y %H:%M"
        )

        return {
            "success": True,
            "source": TMA_10DAY_URL,
            "retrieved_at": retrieved_at,
            "forecast_text": forecast_text,
            "start_date": (
                start_date.isoformat()
                if start_date else None
            ),
            "end_date": (
                end_date.isoformat()
                if end_date else None
            ),
            "freshness": freshness
        }

    except requests.exceptions.Timeout:

        logger.exception("TMA timeout")

        return {
            "success": False,
            "message": (
                "TMA imechelewa kujibu. Jaribu tena baadaye."
            ),
            "source": TMA_10DAY_URL
        }

    except requests.exceptions.RequestException:

        logger.exception("TMA connection error")

        return {
            "success": False,
            "message": (
                "Imeshindikana kuunganisha na tovuti ya TMA."
            ),
            "source": TMA_10DAY_URL
        }

    except Exception:

        logger.exception("TMA processing error")

        return {
            "success": False,
            "message": (
                "Hitilafu imetokea wakati wa kusoma taarifa za TMA."
            ),
            "source": TMA_10DAY_URL
        }


# =====================================
# WEATHER FOR FARMER LOCATION
# =====================================

def get_weather_for_location(location, query=None):

    if not location:

        location = "Tanzania"

    result = read_tma_forecast()

    if not result.get("success"):

        return result

    location_info = analyze_location(
        location,
        result["forecast_text"]
    )

    return {
        "success": True,
        "location_requested": location,
        "location_info": location_info,
        "source": result["source"],
        "retrieved_at": result["retrieved_at"],
        "forecast_text": result["forecast_text"],
        "start_date": result["start_date"],
        "end_date": result["end_date"],
        "freshness": result["freshness"]
    }


# =====================================
# FORMAT WEATHER CONTEXT FOR GEMINI
# =====================================

def format_weather_context(weather):

    if not weather or not weather.get("success"):

        reason = (
            weather.get("message", "Taarifa hazijapatikana.")
            if weather else
            "Taarifa za TMA hazijapatikana."
        )

        return (
            "TMA_WEATHER_UNAVAILABLE\n"
            "Usibuni utabiri.\n"
            f"Sababu: {reason}"
        )

    location_info = weather["location_info"]

    freshness = weather["freshness"]

    return f"""
TAARIFA ZILIZOSOMWA KUTOKA TMA

Eneo lililoombwa:
{weather['location_requested']}

Ulinganifu wa eneo:
{location_info['message']}

Kiwango cha eneo:
{location_info['level']}

Tarehe ya kuanza kwa utabiri:
{weather['start_date']}

Tarehe ya mwisho ya utabiri:
{weather['end_date']}

Uhalali wa tarehe:
{freshness['message']}

Inafunika siku zote kumi zijazo:
{freshness['covers_next_10_days']}

Taarifa iliyosomwa:
{weather['forecast_text']}

Muda wa kusoma:
{weather['retrieved_at']}

Chanzo rasmi:
{weather['source']}

MAELEKEZO KWA SHAMBABOT:

1. Tumia taarifa zilizosomwa kutoka TMA pekee.
2. Usibuni mvua, joto, upepo au tarehe.
3. Kama Kilosa haijatajwa moja kwa moja, usidai kuwa TMA imetoa utabiri mahsusi wa Kilosa.
4. Eleza wazi kama taarifa ni ya mkoa au kanda.
5. Kama taarifa imepitwa na wakati, usiitumie kama utabiri wa sasa.
6. Kama haijafunika siku zote kumi zijazo, eleza hilo.
7. Usitengeneze utabiri wa kila siku ikiwa TMA haijatoa taarifa hizo.
8. Toa ushauri wa kilimo unaoendana na taarifa zilizopo.
9. Taja chanzo na muda wa taarifa.
"""
