import os
import re
import io
import logging
import requests

from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urljoin, urlparse, unquote

from bs4 import BeautifulSoup

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None


# =====================================================
# SHAMBABOT - TMA WEATHER INTELLIGENCE ENGINE
# =====================================================

logger = logging.getLogger("ShambaBot.TMA")

TMA_HOME = "https://www.meteo.go.tz/"

TMA_SOURCES = [
    {
        "name": "Utabiri wa siku 10",
        "url": "https://meteo.go.tz/index.php/ten_days_forecasts",
        "type": "ten_day",
        "priority": 1
    },
    {
        "name": "Utabiri wa mwezi",
        "url": "https://www.meteo.go.tz/index.php/monthly_forecasts",
        "type": "monthly",
        "priority": 2
    },
    {
        "name": "Utabiri wa msimu",
        "url": "https://meteo.go.tz/index.php/seasional_forecasts",
        "type": "seasonal",
        "priority": 3
    },
    {
        "name": "Bulletin za kilimo",
        "url": (
            "https://meteo.go.tz/publications/"
            "agrometeorological-bulletins?page=1"
        ),
        "type": "agromet",
        "priority": 4
    }
]

TIMEOUT = int(os.getenv("TMA_TIMEOUT_SECONDS", "30"))
CACHE_SECONDS = int(os.getenv("TMA_CACHE_SECONDS", "600"))

MAX_PDF_FILES = int(os.getenv("TMA_MAX_PDF_FILES", "40"))
MAX_PDF_SIZE = 15 * 1024 * 1024
MAX_PDF_PAGES = 40

MAX_DOCUMENTS = 6
MAX_DOCUMENT_TEXT = 10000

AGROMET_PAGES = int(os.getenv("TMA_AGROMET_PAGES", "8"))

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 Chrome/120 Safari/537.36"
)

HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/pdf,*/*"
}

CACHE = {}


# =====================================================
# TIME AND TEXT UTILITIES
# =====================================================

def current_time():

    return datetime.now(
        ZoneInfo("Africa/Dar_es_Salaam")
    ).strftime("%d/%m/%Y %H:%M")


def clean_text(text):

    text = re.sub(r"\s+", " ", text or "")

    return text.strip()


def normalize_text(text):

    text = clean_text(text).lower()

    replacements = {
        "á": "a",
        "à": "a",
        "é": "e",
        "è": "e",
        "í": "i",
        "ó": "o",
        "ú": "u"
    }

    for old, new in replacements.items():
        text = text.replace(old, new)

    return text


# =====================================================
# CACHE
# =====================================================

def cache_get(key):

    item = CACHE.get(key)

    if not item:
        return None

    created, value = item

    age = datetime.now(
        ZoneInfo("Africa/Dar_es_Salaam")
    ).timestamp() - created

    if age > CACHE_SECONDS:

        CACHE.pop(key, None)

        return None

    return value


def cache_set(key, value):

    CACHE[key] = (
        datetime.now(
            ZoneInfo("Africa/Dar_es_Salaam")
        ).timestamp(),
        value
    )


# =====================================================
# URL SECURITY
# =====================================================

def is_trusted_tma_url(url):

    try:

        host = urlparse(url).hostname or ""

        return host.lower() in (
            "meteo.go.tz",
            "www.meteo.go.tz"
        )

    except Exception:

        return False


def is_pdf_url(url):

    path = urlparse(url).path.lower()

    return (
        path.endswith(".pdf")
        or ".pdf" in path
    )


# =====================================================
# HTTP READER
# =====================================================

def fetch_url(url):

    if not is_trusted_tma_url(url):

        raise ValueError(
            "URL si ya tovuti rasmi ya TMA."
        )

    cached = cache_get(url)

    if cached is not None:
        return cached

    response = requests.get(
        url,
        headers=HEADERS,
        timeout=TIMEOUT,
        allow_redirects=True
    )

    response.raise_for_status()

    final_url = response.url

    if not is_trusted_tma_url(final_url):

        raise ValueError(
            "TMA imeelekeza kwenye tovuti isiyoaminika."
        )

    content = response.content

    if len(content) > MAX_PDF_SIZE * 2:

        raise ValueError(
            "Taarifa iliyopakuliwa imezidi ukubwa unaoruhusiwa."
        )

    result = {
        "content": content,
        "content_type": response.headers.get(
            "Content-Type", ""
        ),
        "url": final_url
    }

    cache_set(url, result)

    return result


# =====================================================
# HTML READER
# =====================================================

def read_html_page(url):

    response = fetch_url(url)

    html = response["content"].decode(
        "utf-8",
        errors="replace"
    )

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

    title = ""

    if soup.title:

        title = clean_text(
            soup.title.get_text()
        )

    body = soup.body or soup

    page_text = clean_text(
        body.get_text(" ", strip=True)
    )

    pdf_links = []

    for link in soup.find_all("a", href=True):

        href = link.get("href", "").strip()

        if not href:
            continue

        full_url = urljoin(
            response["url"],
            href
        )

        if not is_trusted_tma_url(full_url):
            continue

        if not is_pdf_url(full_url):
            continue

        label = clean_text(
            link.get_text(" ", strip=True)
        )

        pdf_links.append({
            "url": full_url,
            "title": label or unquote(
                urlparse(full_url).path.split("/")[-1]
            )
        })

    return {
        "success": True,
        "title": title,
        "url": response["url"],
        "text": page_text,
        "pdf_links": pdf_links
    }


# =====================================================
# PDF READER
# =====================================================

def read_pdf(url, title="TMA PDF"):

    if PdfReader is None:

        return {
            "success": False,
            "error": (
                "pypdf haijasakinishwa. "
                "Ongeza pypdf kwenye requirements.txt."
            )
        }

    try:

        response = fetch_url(url)

        content = response["content"]

        if len(content) > MAX_PDF_SIZE:

            return {
                "success": False,
                "error": "PDF imezidi ukubwa unaoruhusiwa."
            }

        reader = PdfReader(
            io.BytesIO(content)
        )

        pages = []

        for page in reader.pages[:MAX_PDF_PAGES]:

            try:

                text = page.extract_text() or ""

                if text.strip():
                    pages.append(text)

            except Exception as error:

                logger.warning(
                    "PDF page extraction error: %s",
                    error
                )

        pdf_text = clean_text(
            "\n".join(pages)
        )

        if not pdf_text:

            return {
                "success": False,
                "error": (
                    "PDF haina maandishi yanayosomeka. "
                    "Inaweza kuwa scanned PDF inayohitaji OCR."
                )
            }

        return {
            "success": True,
            "title": title,
            "url": response["url"],
            "text": pdf_text[:MAX_DOCUMENT_TEXT * 3],
            "pages_read": len(pages)
        }

    except Exception as error:

        logger.exception(
            "TMA PDF reading failed: %s",
            url
        )

        return {
            "success": False,
            "error": str(error)
        }


# =====================================================
# QUERY CLASSIFICATION
# =====================================================

def classify_query(query):

    q = normalize_text(query)

    # Bulletin ina kipaumbele ikiwa imeombwa moja kwa moja.

    bulletin_terms = [
        "bulletin",
        "jarida",
        "agromet",
        "agrometeorological",
        "jarida la hali ya hewa"
    ]

    if any(term in q for term in bulletin_terms):
        return "agromet"

    ten_day_terms = [
        "siku 10",
        "siku kumi",
        "siku 7",
        "siku saba",
        "ten day",
        "10 days",
        "1 hadi 10",
        "1-10",
        "mpaka 10",
        "wiki ijayo"
    ]

    if any(term in q for term in ten_day_terms):
        return "ten_day"

    seasonal_terms = [
        "utabiri wa msimu",
        "mvua za msimu",
        "seasonal forecast",
        "seasonal outlook",
        "novemba hadi aprili",
        "november to april"
    ]

    if any(term in q for term in seasonal_terms):
        return "seasonal"

    monthly_terms = [
        "utabiri wa mwezi",
        "mwezi wa",
        "monthly forecast",
        "desemba",
        "december",
        "januari",
        "january",
        "februari",
        "february",
        "march",
        "mach",
        "april",
        "aprili"
    ]

    if any(term in q for term in monthly_terms):
        return "monthly"

    return "all"


# =====================================================
# DATE EXTRACTION
# =====================================================

MONTHS = {
    "januari": "january",
    "january": "january",
    "februari": "february",
    "february": "february",
    "mach": "march",
    "march": "march",
    "aprili": "april",
    "april": "april",
    "mei": "may",
    "may": "may",
    "juni": "june",
    "june": "june",
    "julai": "july",
    "july": "july",
    "agosti": "august",
    "august": "august",
    "septemba": "september",
    "september": "september",
    "oktoba": "october",
    "october": "october",
    "novemba": "november",
    "november": "november",
    "desemba": "december",
    "december": "december"
}


def extract_date_keywords(query):

    q = normalize_text(query)

    found = []

    years = re.findall(
        r"\b20\d{2}\b",
        q
    )

    found.extend(years)

    for word, english in MONTHS.items():

        if re.search(
            r"\b" + re.escape(word) + r"\b",
            q
        ):

            found.append(english)

    date_patterns = [
        r"\b\d{1,2}\s*(?:hadi|mpaka|-)\s*\d{1,2}\b",
        r"\b\d{1,2}[-/]\d{1,2}[-/]\d{4}\b"
    ]

    for pattern in date_patterns:

        found.extend(
            re.findall(pattern, q)
        )

    return list(dict.fromkeys(found))


def extract_requested_calendar_date(query):
    """Return (day, English month, year) for a specific requested date, if present."""
    q = normalize_text(query)
    month_pattern = "|".join(sorted((re.escape(k) for k in MONTHS), key=len, reverse=True))
    match = re.search(r"\b(\d{1,2})\s+(" + month_pattern + r")\s+(20\d{2})\b", q)
    if match:
        return int(match.group(1)), MONTHS[match.group(2)], int(match.group(3))
    match = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", q)
    if match:
        day, month_num, year = map(int, match.groups())
        month_names = {1:"january",2:"february",3:"march",4:"april",5:"may",6:"june",7:"july",8:"august",9:"september",10:"october",11:"november",12:"december"}
        if month_num in month_names and 1 <= day <= 31:
            return day, month_names[month_num], year
    return None


def requested_date_mentioned(text, requested_date):
    """Detect the requested calendar date in document text (not proof it is issue date)."""
    if not requested_date:
        return False
    day, month, year = requested_date
    value = normalize_text(text)
    month_forms = [name for name, english in MONTHS.items() if english == month]
    for form in month_forms:
        if re.search(r"\b0?" + str(day) + r"\s+(?:st|nd|rd|th)?\s*" + re.escape(form) + r"\s*,?\s*" + str(year) + r"\b", value):
            return True
    numeric_patterns = [
        rf"\b0?{day}[/-]0?{int(datetime.strptime(month, '%B').month)}[/-]{year}\b",
        rf"\b{year}-0?{int(datetime.strptime(month, '%B').month)}-0?{day}\b",
    ]
    return any(re.search(pattern, value) for pattern in numeric_patterns)


# =====================================================
# LOCATION INTELLIGENCE
# =====================================================

def extract_location_keywords(location):

    if not location:
        return []

    words = re.findall(
        r"[\wÀ-ÿ]+",
        normalize_text(location)
    )

    common_words = {
        "tanzania",
        "mkoa",
        "wilaya",
        "kata",
        "kijiji",
        "eneo",
        "nchini",
        "ya",
        "wa",
        "la",
        "the",
        "region",
        "district"
    }

    return [
        word for word in words
        if len(word) >= 3
        and word not in common_words
    ]


def get_location_aliases(location):

    words = extract_location_keywords(location)

    aliases = list(words)

    # Maeneo yanayohusiana na Morogoro.

    if "kimamba" in words or "kilosa" in words:

        aliases.extend([
            "morogoro",
            "kilosa",
            "kimamba"
        ])

    if "morogoro" in words:

        aliases.extend([
            "morogoro",
            "kaskazini mwa morogoro",
            "kusini mwa morogoro",
            "northern morogoro",
            "southern morogoro"
        ])

    # Ondoa marudio.

    return list(dict.fromkeys(aliases))


def location_matches(text, location):

    normalized = normalize_text(text)

    aliases = get_location_aliases(location)

    return any(
        alias in normalized
        for alias in aliases
    )


# =====================================================
# AGROMET PAGE DISCOVERY
# =====================================================

def get_agromet_page_urls():

    urls = []

    for page_number in range(
        1,
        AGROMET_PAGES + 1
    ):

        urls.append(
            "https://meteo.go.tz/publications/"
            f"agrometeorological-bulletins?page={page_number}"
        )

    return urls


# =====================================================
# DOCUMENT DISCOVERY
# =====================================================

def collect_tma_documents():

    documents = []

    discovered_pdfs = []

    errors = []

    sources_to_read = []

    for source in TMA_SOURCES:

        if source["type"] == "agromet":

            for page_url in get_agromet_page_urls():

                sources_to_read.append({
                    **source,
                    "url": page_url
                })

        else:

            sources_to_read.append(source)

    # Soma kurasa za TMA.

    for source in sources_to_read:

        try:

            logger.info(
                "Reading TMA page: %s",
                source["url"]
            )

            result = read_html_page(
                source["url"]
            )

            documents.append({
                "name": (
                    source["name"]
                    + " - "
                    + result["title"]
                ),
                "url": result["url"],
                "text": result["text"],
                "type": "HTML",
                "source_type": source["type"],
                "priority": source["priority"]
            })

            for pdf in result["pdf_links"]:

                discovered_pdfs.append({
                    "name": pdf["title"],
                    "url": pdf["url"],
                    "source_type": source["type"],
                    "priority": source["priority"]
                })

        except Exception as error:

            logger.warning(
                "TMA page failed: %s",
                error
            )

            errors.append(
                source["name"]
                + ": "
                + str(error)
            )

    return documents, discovered_pdfs, errors


# =====================================================
# DOCUMENT SCORING
# =====================================================

def score_document(
    document,
    query,
    location,
    category
):

    title = normalize_text(
        document.get("name", "")
    )

    content = normalize_text(
        document.get("text", "")
    )

    source_type = document.get(
        "source_type",
        ""
    )

    score = 0
    requested_date = extract_requested_calendar_date(query)
    if requested_date:
        # A matching date boosts a document, but does not alone prove that it
        # is the publication date; the surrounding PDF wording must be checked.
        if requested_date_mentioned(title + " " + content, requested_date):
            score += 180
        elif category == "agromet":
            score -= 20

    # ---------------------------------
    # Source type priority
    # ---------------------------------

    category_priority = {
        "ten_day": "ten_day",
        "monthly": "monthly",
        "seasonal": "seasonal",
        "agromet": "agromet"
    }

    if category in category_priority:

        if source_type == category_priority[category]:
            score += 100

        elif category == "ten_day" and source_type == "agromet":
            score += 45

        elif category == "monthly" and source_type == "seasonal":
            score += 10

    # ---------------------------------
    # Date matching
    # ---------------------------------

    for keyword in extract_date_keywords(query):

        if keyword in title:
            score += 35

        if keyword in content:
            score += 12

    # ---------------------------------
    # Location matching
    # ---------------------------------

    aliases = get_location_aliases(location)

    for alias in aliases:

        if alias in title:
            score += 30

        if alias in content:
            score += 10

    # ---------------------------------
    # Topic matching
    # ---------------------------------

    q = normalize_text(query)

    topic_words = [
        "kilimo",
        "wakulima",
        "agriculture",
        "agrometeorological",
        "mvua",
        "rainfall",
        "utabiri",
        "forecast"
    ]

    for word in topic_words:

        if word in q and word in content:
            score += 3

    # ---------------------------------
    # Bulletin date/title relevance
    # ---------------------------------

    if category == "agromet":

        if "bulletin" in title:
            score += 35

        if "jarida" in title:
            score += 35

        if "kilimo" in title:
            score += 15

    return score


# =====================================================
# SEARCH TMA
# =====================================================

def search_tma(location="", query=""):
    """Search TMA pages, read candidate PDFs, then rank using PDF CONTENT.

    Important: PDF links are not discarded based only on their filename. This
    avoids missing bulletins whose link labels are generic or uninformative.
    """
    pages, pdf_links, errors = collect_tma_documents()
    category = classify_query(query)

    # For bulletin requests, agromet PDFs are examined first. For other
    # requests, the requested forecast category is examined first.
    def link_priority(pdf):
        st = pdf.get("source_type", "")
        if category == "agromet":
            return (0 if st == "agromet" else 1, pdf.get("priority", 99), pdf.get("name", "").casefold())
        return (0 if st == category else 1, pdf.get("priority", 99), pdf.get("name", "").casefold())

    ordered_links = sorted(pdf_links, key=link_priority)
    unique_links = []
    seen_urls = set()
    for item in ordered_links:
        url = item.get("url")
        if url and url not in seen_urls:
            seen_urls.add(url)
            unique_links.append(item)

    # Read PDFs before scoring final documents. Ranking link labels alone is
    # unreliable because TMA sometimes uses generic filenames/link captions.
    pdf_documents = []
    attempted = 0
    for pdf in unique_links[:MAX_PDF_FILES]:
        attempted += 1
        result = read_pdf(pdf["url"], pdf.get("name") or "TMA PDF")
        if result.get("success"):
            pdf_documents.append({
                "name": pdf.get("name") or result.get("title") or "TMA PDF",
                "url": result.get("url", pdf["url"]),
                "text": result.get("text", ""),
                "type": "PDF",
                "source_type": pdf.get("source_type", "unknown"),
                "priority": pdf.get("priority", 99),
                "pages_read": result.get("pages_read")
            })
        else:
            errors.append((pdf.get("name") or pdf["url"]) + ": " + result.get("error", "PDF haikusomeka"))

    all_documents = pdf_documents + pages
    ranked = []
    for document in all_documents:
        score = score_document(document, query, location, category)
        requested_date = extract_requested_calendar_date(query)
        document = dict(document)
        document["requested_date_mentioned"] = requested_date_mentioned(
            document.get("name", "") + " " + document.get("text", ""), requested_date
        ) if requested_date else None
        # Prefer an actual bulletin PDF over its archive/listing HTML page.
        if document.get("type") == "PDF":
            score += 25
        if category == "agromet" and document.get("type") == "PDF" and document.get("source_type") == "agromet":
            score += 50
        ranked.append((score, document))

    ranked.sort(key=lambda item: (item[0], item[1].get("type") == "PDF"), reverse=True)

    selected = []
    for score, document in ranked:
        if score <= 0:
            continue
        selected.append({**document, "relevance_score": score})
        if len(selected) >= MAX_DOCUMENTS:
            break

    return {
        "success": bool(selected),
        "category": category,
        "documents": selected,
        "errors": errors[:20],
        "retrieved_at": current_time(),
        "location": location,
        "query": query,
        "pdfs_discovered": len(unique_links),
        "pdfs_read_attempted": attempted
    }


# =====================================================
# PUBLIC WEATHER FUNCTION
# =====================================================

def get_weather_for_location(location, query=""):

    try:

        result = search_tma(
            location=location,
            query=query
        )

        if not result["success"]:

            return {
                "success": False,
                "message": (
                    "Mfumo haukupata nyaraka za TMA "
                    "zinazolingana na swali hili."
                ),
                "errors": result["errors"],
                "location_requested": location,
                "query": query,
                "source": TMA_HOME,
                "retrieved_at": result["retrieved_at"]
            }

        selected_documents = []

        for document in result["documents"]:

            selected_documents.append({
                "name": document["name"],
                "url": document["url"],
                "type": document["type"],
                "source_type": document["source_type"],
                "relevance_score": document["relevance_score"],
                "requested_date_mentioned": document.get("requested_date_mentioned"),
                "text": document["text"][:MAX_DOCUMENT_TEXT]
            })

        return {
            "success": True,
            "location_requested": location,
            "query": query,
            "category": result["category"],
            "retrieved_at": result["retrieved_at"],
            "documents": selected_documents,
            "errors": result["errors"],
            "pdfs_discovered": result["pdfs_discovered"],
            "pdfs_read_attempted": result["pdfs_read_attempted"]
        }

    except Exception as error:

        logger.exception(
            "TMA search failed."
        )

        return {
            "success": False,
            "message": (
                "Hitilafu imetokea wakati wa kutafuta "
                "taarifa za TMA."
            ),
            "errors": [str(error)],
            "location_requested": location,
            "query": query,
            "source": TMA_HOME
        }


# =====================================================
# FORMAT CONTEXT FOR GEMINI
# =====================================================

def format_weather_context(result):

    if not result or not result.get("success"):

        reason = (
            result.get(
                "message",
                "Taarifa hazijapatikana."
            )
            if result else
            "Taarifa hazijapatikana."
        )

        errors = ""

        if result:

            errors = "\n".join(
                result.get("errors", [])[:5]
            )

        return f"""
TAARIFA ZA TMA HAZIJAPATIKANA.

Sababu:
{reason}

Hitilafu zilizojitokeza:
{errors}

Usibuni utabiri.
Usiseme umesoma bulletin ambayo haikupatikana.
Eleza kwa mkulima kuwa mfumo haujaweza kuthibitisha taarifa.
"""

    sections = []

    sections.append(
        "SHAMBABOT - TMA WEATHER INTELLIGENCE"
    )

    sections.append(
        "Eneo lililoombwa: "
        + str(result.get("location_requested"))
    )

    sections.append(
        "Swali: "
        + str(result.get("query"))
    )

    sections.append(
        "Aina ya utafutaji: "
        + str(result.get("category"))
    )

    sections.append(
        "Muda wa utafutaji: "
        + str(result.get("retrieved_at"))
    )

    sections.append(
        "Idadi ya PDF zilizogunduliwa: "
        + str(result.get("pdfs_discovered"))
    )

    sections.append(
        "Idadi ya PDF zilizojaribiwa: "
        + str(result.get("pdfs_read_attempted"))
    )

    sections.append(
        "\nNYARAKA ZILIZOPATIKANA:"
    )

    for index, document in enumerate(
        result.get("documents", []),
        start=1
    ):

        sections.append(
            f"\n========== NYARAKA {index} =========="
        )

        sections.append(
            "Jina: "
            + str(document.get("name"))
        )

        sections.append(
            "Aina: "
            + str(document.get("type"))
        )

        sections.append(
            "Chanzo: "
            + str(document.get("url"))
        )

        sections.append(
            "Aina ya taarifa: "
            + str(document.get("source_type"))
        )

        sections.append(
            "Alama ya umuhimu wa utafutaji: "
            + str(document.get("relevance_score"))
        )
        sections.append(
            "Tarehe iliyoombwa imetajwa ndani ya nyaraka: "
            + str(document.get("requested_date_mentioned"))
        )

        sections.append(
            "Maandishi ya nyaraka:\n"
            + str(document.get("text", ""))
        )

    errors = result.get("errors", [])

    if errors:

        sections.append(
            "\nTAARIFA ZA HITILAFU ZA UTAFUTAJI:"
        )

        sections.extend(errors[:5])

    sections.append("""
=====================================================
MAELEKEZO YA LAZIMA KWA SHAMBABOT
=====================================================

1. Tumia ushahidi uliomo kwenye nyaraka zilizotolewa.

2. Chagua nyaraka inayolingana na kipindi alichoomba
   mkulima.

3. Swali la mwezi litumie utabiri wa mwezi.
   Swali la siku 10 litumie utabiri wa siku 10.
   Swali la msimu litumie utabiri wa msimu.

4. Ikiwa mkulima ameomba bulletin ya tarehe maalumu,
   angalia kama tarehe ipo ndani ya PDF yenyewe.
   Alama "Tarehe iliyoombwa imetajwa" ni dalili tu:
   si uthibitisho wa tarehe ya kuchapishwa. Soma sentensi
   inayozunguka tarehe na uhakikishe inaeleza tarehe ya
   kutolewa/kuchapishwa, si kipindi cha tathmini au utabiri.
   Ikiwa PDF haisemi wazi tarehe ya kutolewa, sema
   tarehe ya bulletin haijathibitishwa. Usitumie tarehe
   ya archive HTML kama uthibitisho wa tarehe ya PDF.

5. Tofautisha tarehe ya kuchapishwa kwa bulletin na
   kipindi ambacho bulletin inakizungumzia.

6. Tafuta Kimamba, Kilosa na Morogoro ndani ya
   nyaraka. Usidai Kimamba imetajwa ikiwa haipo.

7. Ikiwa Kilosa haijatajwa, tumia taarifa ya Morogoro
   au kanda inayohusiana, lakini eleza wazi kiwango
   cha eneo ambalo taarifa inahusu.

8. Tofautisha kaskazini mwa Morogoro na kusini mwa
   Morogoro pale TMA inapofanya mgawanyo huo.

9. Usihitimishe kuwa utabiri wa Morogoro unahusu
   moja kwa moja Kimamba au Kilosa.

10. Usichanganye tathmini ya mvua iliyopita na
    utabiri wa mvua zijazo.

11. Usitumie utabiri wa msimu kama uthibitisho wa
    mvua itakayonyesha siku maalumu.

12. Taja jina la nyaraka, kipindi cha utabiri,
    tarehe ya kutolewa ikiwa imepatikana, na chanzo.

13. Kama nyaraka hazina taarifa inayohitajika,
    sema wazi kuwa haijathibitishwa.

14. Usibuni kiasi cha mvua, tarehe, maeneo au
    hali ya hewa ambayo haipo kwenye ushahidi.

15. Toa ushauri wa kilimo unaolingana na ushahidi
    uliopo. Tofautisha ushauri wa TMA na ushauri
    wako wa ziada wa kilimo.

16. Ikiwa nyaraka zilizopatikana hazilingani na
    swali, usizitumie kujibu kana kwamba zinafaa.
""")

    return "\n".join(sections)
