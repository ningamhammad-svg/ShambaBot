import requests
import logging
import re
import io

from bs4 import BeautifulSoup
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urljoin, urlparse

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None


# =====================================================
# CONFIGURATION
# =====================================================

TMA_HOME_URL = "https://www.meteo.go.tz/"

TMA_SOURCES = [
    {
        "name": "Utabiri wa siku 10",
        "url": "https://meteo.go.tz/index.php/ten_days_forecasts",
        "type": "forecast"
    },
    {
        "name": "Utabiri wa mwezi",
        "url": "https://www.meteo.go.tz/index.php/monthly_forecasts",
        "type": "monthly"
    },
    {
        "name": "Utabiri wa msimu",
        "url": "https://meteo.go.tz/index.php/seasional_forecasts",
        "type": "seasonal"
    },
    {
        "name": "Taarifa za hali ya hewa na kilimo",
        "url": "https://meteo.go.tz/publications/agrometeorological-bulletins?page=1",
        "type": "agromet"
    }
]

TIMEOUT = 25
MAX_PDF_FILES = 6
MAX_TEXT_LENGTH = 18000

TZ = ZoneInfo("Africa/Dar_es_Salaam")

logger = logging.getLogger("ShambaBot.TMA")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120 Safari/537.36"
    ),
    "Accept": "text/html,application/pdf,*/*"
}

MONTHS = {
    "january": 1, "januari": 1,
    "february": 2, "februari": 2,
    "march": 3, "mach": 3,
    "april": 4, "aprili": 4,
    "may": 5, "mei": 5,
    "june": 6, "juni": 6,
    "july": 7, "julai": 7,
    "august": 8, "agosti": 8,
    "september": 9, "septemba": 9,
    "october": 10, "oktoba": 10,
    "november": 11, "novemba": 11,
    "december": 12, "desemba": 12
}


# =====================================================
# GENERAL HELPERS
# =====================================================

def clean_text(text):
    text = re.sub(r"\s+", " ", text or "")
    return text.strip()


def is_official_tma_url(url):
    """
    Ruhusu tovuti rasmi za TMA pekee.
    """

    try:
        hostname = urlparse(url).hostname or ""

        return (
            hostname == "meteo.go.tz"
            or hostname == "www.meteo.go.tz"
        )

    except Exception:
        return False


def fetch_url(url):
    if not is_official_tma_url(url):
        raise ValueError("URL si ya tovuti rasmi ya TMA.")

    response = requests.get(
        url,
        headers=HEADERS,
        timeout=TIMEOUT
    )

    response.raise_for_status()

    return response


# =====================================================
# HTML READER
# =====================================================

def extract_html_content(html):
    soup = BeautifulSoup(html, "html.parser")

    for element in soup([
        "script",
        "style",
        "nav",
        "footer",
        "header",
        "noscript",
        "form"
    ]):
        element.decompose()

    lines = []

    for element in soup.find_all([
        "h1", "h2", "h3", "h4",
        "p", "li", "td", "th"
    ]):

        text = clean_text(
            element.get_text(" ", strip=True)
        )

        if text and len(text) > 12:
            lines.append(text)

    # Ondoa marudio bila kubadilisha mpangilio.
    return list(dict.fromkeys(lines))


# =====================================================
# PDF DISCOVERY
# =====================================================

def discover_pdf_links(html, page_url):
    soup = BeautifulSoup(html, "html.parser")

    pdf_links = []

    for link in soup.find_all("a", href=True):

        href = link.get("href", "").strip()

        if not href:
            continue

        full_url = urljoin(page_url, href)

        if not is_official_tma_url(full_url):
            continue

        label = clean_text(
            link.get_text(" ", strip=True)
        )

        if (
            ".pdf" in full_url.lower()
            or "pdf" in label.lower()
            or "bulletin" in label.lower()
        ):
            pdf_links.append({
                "url": full_url,
                "title": label or "Taarifa ya PDF ya TMA"
            })

    # Ondoa URL zinazojirudia.
    unique = {}
    for item in pdf_links:
        unique[item["url"]] = item

    return list(unique.values())


# =====================================================
# PDF READER
# =====================================================

def read_tma_pdf(url):
    if PdfReader is None:
        return ""

    try:
        response = fetch_url(url)

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if (
            "pdf" not in content_type
            and not url.lower().endswith(".pdf")
        ):
            return ""

        reader = PdfReader(
            io.BytesIO(response.content)
        )

        pages_text = []

        for page in reader.pages[:25]:

            text = page.extract_text() or ""

            text = clean_text(text)

            if text:
                pages_text.append(text)

        return "\n".join(pages_text)[:12000]

    except Exception:
        logger.exception("Imeshindikana kusoma PDF: %s", url)
        return ""


# =====================================================
# READ ALL OFFICIAL TMA SOURCES
# =====================================================

def read_all_tma_sources():
    documents = []
    discovered_pdfs = []

    for source in TMA_SOURCES:

        try:
            logger.info(
                "Inasoma chanzo cha TMA: %s",
                source["name"]
            )

            response = fetch_url(source["url"])

            response.encoding = response.apparent_encoding

            lines = extract_html_content(
                response.text
            )

            if lines:

                documents.append({
                    "title": source["name"],
                    "url": source["url"],
                    "type": source["type"],
                    "text": "\n".join(lines)
                })

            discovered_pdfs.extend(
                discover_pdf_links(
                    response.text,
                    source["url"]
                )
            )

        except Exception:
            logger.exception(
                "Imeshindikana kusoma: %s",
                source["url"]
            )

    # Soma PDF chache zenye uwezekano mkubwa wa kuwa
    # na taarifa za utabiri au kilimo.
    keywords = [
        "forecast",
        "bulletin",
        "agromet",
        "weather",
        "mvua",
        "december",
        "desemba",
        "november",
        "novemba"
    ]

    discovered_pdfs.sort(
        key=lambda item: sum(
            word in (
                item["title"] + " " + item["url"]
            ).lower()
            for word in keywords
        ),
        reverse=True
    )

    seen = set()
    pdf_count = 0

    for pdf in discovered_pdfs:

        if pdf["url"] in seen:
            continue

        seen.add(pdf["url"])

        if pdf_count >= MAX_PDF_FILES:
            break

        pdf_text = read_tma_pdf(pdf["url"])

        if pdf_text and len(pdf_text) > 100:

            documents.append({
                "title": pdf["title"],
                "url": pdf["url"],
                "type": "pdf",
                "text": pdf_text
            })

            pdf_count += 1

    return documents


# =====================================================
# LOCATION MATCHING
# =====================================================

def analyze_location(location, documents):
    location_lower = (location or "").casefold()

    all_text = "\n".join(
        document["text"] for document in documents
    ).casefold()

    # Kwanza angalia wilaya ikiwa imetajwa moja kwa moja.
    districts = [
        "kilosa",
        "kilombero",
        "ulanga",
        "malinyi",
        "morogoro mjini",
        "morogoro municipal",
        "gairo",
        "mvomero"
    ]

    requested_district = next(
        (
            district for district in districts
            if district in location_lower
        ),
        None
    )

    if requested_district and requested_district in all_text:

        return {
            "matched": True,
            "level": "district",
            "message": (
                f"{requested_district.title()} imetajwa "
                "moja kwa moja kwenye taarifa."
            )
        }

    # Angalia mkoa.
    regions = [
        "morogoro",
        "mbeya"
    ]

    requested_region = next(
        (
            region for region in regions
            if region in location_lower
        ),
        None
    )

    if requested_region and requested_region in all_text:

        return {
            "matched": True,
            "level": "regional",
            "message": (
                f"Mkoa wa {requested_region.title()} "
                "umetajwa kwenye taarifa. Hii haimaanishi "
                "kuwa kila wilaya ya mkoa huo imepewa "
                "utabiri mahsusi."
            )
        }

    # Taarifa inaweza kuwa ya kanda au Tanzania nzima.
    zone_keywords = [
        "northern zone",
        "southern zone",
        "coastal areas",
        "central zone",
        "southwestern highlands",
        "nyanda za juu kusini",
        "ukanda wa pwani",
        "kanda ya kusini"
    ]

    matched_zones = [
        zone for zone in zone_keywords
        if zone in all_text
    ]

    if matched_zones:
        return {
            "matched": False,
            "level": "zone",
            "message": (
                "Taarifa ina maelezo ya kanda za Tanzania, "
                "lakini uhusiano wa moja kwa moja na eneo "
                "lililoombwa haujathibitishwa."
            )
        }

    return {
        "matched": False,
        "level": "unknown",
        "message": (
            "Eneo lililoombwa halijapatikana moja kwa moja "
            "kwenye taarifa zilizosomewa."
        )
    }


# =====================================================
# SEARCH RELEVANT INFORMATION
# =====================================================

def score_document(document, query, location):
    text = (
        document["title"] + " " + document["text"]
    ).casefold()

    score = 0

    search_terms = [
        "utabiri",
        "forecast",
        "mvua",
        "rainfall",
        "weather",
        "hali ya hewa",
        "morogoro",
        "mbeya",
        "kilosa",
        "desemba",
        "december"
    ]

    for word in search_terms:
        if word in text:
            score += 2

    if location:
        for word in location.casefold().split():
            if len(word) > 2 and word in text:
                score += 5

    if query:
        for word in query.casefold().split():
            if len(word) > 3 and word in text:
                score += 3

    return score


def select_relevant_documents(documents, query, location):
    ranked = sorted(
        documents,
        key=lambda document: score_document(
            document,
            query,
            location
        ),
        reverse=True
    )

    return ranked[:6]


# =====================================================
# FORECAST DATE EXTRACTION
# =====================================================

def extract_forecast_dates(text):
    text = (text or "").casefold()

    pattern = (
        r"(\d{1,2})\s*[-–]\s*(\d{1,2})"
        r"\s+([a-zA-Z]+)[,\s]+(\d{4})"
    )

    matches = re.findall(pattern, text)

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

            if end_date >= start_date:
                return start_date, end_date

        except ValueError:
            continue

    return None, None


# =====================================================
# CHECK FORECAST FRESHNESS
# =====================================================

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
                "Taarifa hii ni ya kipindi kilichopita; "
                "itachukuliwa kama taarifa ya kihistoria."
            )
        }

    if start_date > today:
        return {
            "is_current": True,
            "covers_next_10_days": False,
            "message": (
                "Utabiri unaanza tarehe ya baadaye."
            )
        }

    if end_date < requested_end:
        return {
            "is_current": True,
            "covers_next_10_days": False,
            "message": (
                "Utabiri una baadhi ya siku zinazohusika, "
                "lakini haujafunika siku zote kumi zijazo."
            )
        }

    return {
        "is_current": True,
        "covers_next_10_days": True,
        "message": (
            "Utabiri unafunika siku kumi zijazo."
        )
    }


# =====================================================
# MAIN TMA AGENT
# =====================================================

def read_tma_forecast(query=None, location=None):

    retrieved_at = datetime.now(TZ).strftime(
        "%d/%m/%Y %H:%M"
    )

    try:
        logger.info("ShambaBot inaanza kutafuta taarifa TMA.")

        documents = read_all_tma_sources()

        if not documents:
            return {
                "success": False,
                "message": (
                    "ShambaBot imeshindwa kupata taarifa "
                    "zinazosomeka kutoka tovuti za TMA."
                )
            }

        relevant_documents = select_relevant_documents(
            documents,
            query,
            location
        )

        combined_text = []

        sources = []

        for document in relevant_documents:

            combined_text.append(
                "\nCHANZO: " + document["title"]
                + "\n" + document["text"]
            )

            sources.append({
                "title": document["title"],
                "url": document["url"],
                "type": document["type"]
            })

        forecast_text = "\n\n".join(combined_text)

        forecast_text = forecast_text[:MAX_TEXT_LENGTH]

        start_date, end_date = extract_forecast_dates(
            forecast_text
        )

        freshness = check_forecast_freshness(
            start_date,
            end_date
        )

        location_info = analyze_location(
            location or "Tanzania",
            relevant_documents
        )

        return {
            "success": True,
            "location_requested": location or "Tanzania",
            "location_info": location_info,
            "sources": sources,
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

    except Exception:
        logger.exception("Hitilafu kwenye TMA Agent.")

        return {
            "success": False,
            "message": (
                "Hitilafu imetokea wakati ShambaBot "
                "inatafuta taarifa kutoka TMA."
            )
        }


# =====================================================
# WEATHER FOR FARMER LOCATION
# =====================================================

def get_weather_for_location(location, query=None):

    return read_tma_forecast(
        query=query,
        location=location
    )


# =====================================================
# FORMAT WEATHER CONTEXT FOR GEMINI
# =====================================================

def format_weather_context(weather):

    if not weather or not weather.get("success"):

        reason = (
            weather.get(
                "message",
                "Taarifa za TMA hazijapatikana."
            )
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

    source_list = "\n".join(
        f"- {source['title']}: {source['url']}"
        for source in weather["sources"]
    )

    return f"""
TAARIFA ZA TMA ZILIZOSOMWA NA SHAMBABOT

Eneo lililoombwa:
{weather['location_requested']}

Ulinganifu wa eneo:
{location_info['message']}

Kiwango cha eneo:
{location_info['level']}

Tarehe ya mwanzo:
{weather['start_date']}

Tarehe ya mwisho:
{weather['end_date']}

Hali ya muda wa utabiri:
{freshness['message']}

Muda wa kusoma taarifa:
{weather['retrieved_at']}

VYANZO VILIVYOSOMWA:
{source_list}

MAANDISHI YALIYOPATIKANA KUTOKA TMA:
{weather['forecast_text']}

MAELEKEZO MUHIMU KWA SHAMBABOT:

1. Tumia taarifa zilizopatikana kutoka TMA.
2. Usibuni mvua, joto, upepo au tarehe.
3. Usidai Kilosa imetajwa ikiwa jina Kilosa halipo kwenye chanzo.
4. Tofautisha utabiri wa wilaya, mkoa na kanda.
5. Taarifa ya kihistoria isiwasilishwe kama utabiri wa sasa.
6. Usitengeneze utabiri wa kila siku ikiwa TMA haijatoa.
7. Kama taarifa zinahusu Morogoro kwa ujumla, sema hivyo.
8. Kama kuna taarifa za maeneo ya karibu, zitaje kama taarifa
   za eneo hilo, si utabiri wa moja kwa moja wa eneo la mkulima.
9. Taja chanzo na muda wa taarifa.
10. Kama taarifa hazitoshi, sema wazi kuwa hazitoshi.
11. Toa ushauri wa kilimo unaolingana na ushahidi uliopatikana.
"""
