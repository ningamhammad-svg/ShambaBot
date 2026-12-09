import os
import re
import requests

from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urljoin, urlparse

try:
    from pypdf import PdfReader
    from io import BytesIO
except ImportError:
    PdfReader = None
    BytesIO = None


# =====================================================
# SHAMBABOT - TMA WEATHER INTELLIGENCE AGENT
# =====================================================

TMA_HOME = "https://www.meteo.go.tz/"

TMA_SOURCES = [
    {
        "name": "Utabiri wa siku 10",
        "url": "https://meteo.go.tz/index.php/ten_days_forecasts",
        "priority": 1
    },
    {
        "name": "Utabiri wa mwezi",
        "url": "https://www.meteo.go.tz/index.php/monthly_forecasts",
        "priority": 2
    },
    {
        "name": "Utabiri wa msimu",
        "url": "https://meteo.go.tz/index.php/seasional_forecasts",
        "priority": 3
    },
    {
        "name": "Taarifa za kilimo na hali ya hewa",
        "url": "https://meteo.go.tz/publications/agrometeorological-bulletins?page=1",
        "priority": 4
    }
]

TIMEOUT = int(os.getenv("TMA_TIMEOUT_SECONDS", "25"))

CACHE_SECONDS = int(os.getenv("TMA_CACHE_SECONDS", "600"))

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 Chrome/120 Safari/537.36"
)

HEADERS = {
    "User-Agent": USER_AGENT
}

MAX_PDF_FILES = 8
MAX_TEXT_LENGTH = 18000


# =====================================================
# UTILITIES
# =====================================================

def clean_text(text):
    text = re.sub(r"\s+", " ", text or "")
    return text.strip()


def current_time():
    return datetime.now(
        ZoneInfo("Africa/Dar_es_Salaam")
    ).strftime("%d/%m/%Y %H:%M")


def is_trusted_tma_url(url):
    try:
        host = urlparse(url).hostname or ""

        return (
            host == "meteo.go.tz"
            or host == "www.meteo.go.tz"
        )

    except Exception:
        return False


def fetch_url(url):
    if not is_trusted_tma_url(url):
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

def read_html_page(url):

    response = fetch_url(url)

    response.encoding = response.apparent_encoding

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    # Ondoa vitu visivyohitajika
    for element in soup([
        "script",
        "style",
        "nav",
        "footer",
        "header",
        "noscript"
    ]):
        element.decompose()

    page_text = clean_text(
        soup.get_text(" ", strip=True)
    )

    pdf_links = []

    for link in soup.find_all("a", href=True):

        href = link.get("href", "").strip()

        if not href:
            continue

        full_url = urljoin(url, href)

        if (
            is_trusted_tma_url(full_url)
            and ".pdf" in full_url.lower()
        ):
            pdf_links.append(full_url)

    title = ""

    if soup.title:
        title = clean_text(soup.title.get_text())

    return {
        "success": True,
        "title": title,
        "url": url,
        "text": page_text,
        "pdf_links": list(dict.fromkeys(pdf_links))
    }


# =====================================================
# PDF READER
# =====================================================

def read_pdf(url):

    if PdfReader is None:
        return {
            "success": False,
            "error": "pypdf haijasakinishwa."
        }

    try:

        response = fetch_url(url)

        reader = PdfReader(
            BytesIO(response.content)
        )

        pages = []

        for page in reader.pages:

            text = page.extract_text() or ""

            if text.strip():
                pages.append(text)

        pdf_text = clean_text(
            " ".join(pages)
        )

        if not pdf_text:
            return {
                "success": False,
                "error": "PDF haina maandishi yanayosomeka."
            }

        return {
            "success": True,
            "url": url,
            "text": pdf_text[:MAX_TEXT_LENGTH]
        }

    except Exception as error:

        return {
            "success": False,
            "error": str(error)
        }


# =====================================================
# LOCATION INTELLIGENCE
# =====================================================

def extract_location_keywords(location):

    if not location:
        return []

    words = re.findall(
        r"[\wÀ-ÿ]+",
        location.lower()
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
        "la"
    }

    return [
        word for word in words
        if len(word) >= 3
        and word not in common_words
    ]


def location_matches(text, location):

    keywords = extract_location_keywords(location)

    if not keywords:
        return False

    text = text.lower()

    return any(
        keyword in text
        for keyword in keywords
    )


# =====================================================
# DATE AND TOPIC INTELLIGENCE
# =====================================================

def extract_date_keywords(query):

    query = (query or "").lower()

    patterns = [
        r"\b\d{1,2}\s*(?:hadi|-|mpaka)\s*\d{1,2}\b",
        r"\b\d{1,2}[-/]\d{1,2}[-/]\d{4}\b",
        r"\b(?:januari|februari|march|april|mei|juni|julai|"
        r"agosti|septemba|oktoba|novemba|desemba)\s+\d{4}\b"
    ]

    found = []

    for pattern in patterns:

        found.extend(
            re.findall(pattern, query)
        )

    return found


def get_search_keywords(location, query):

    keywords = extract_location_keywords(location)

    query = (query or "").lower()

    weather_terms = [
        "mvua",
        "utabiri",
        "hali ya hewa",
        "desemba",
        "novemba",
        "januari",
        "februari",
        "morogoro",
        "kilosa",
        "mbeya",
        "tanzania"
    ]

    for term in weather_terms:

        if term in query and term not in keywords:
            keywords.append(term)

    for date in extract_date_keywords(query):

        date_words = re.findall(
            r"[\wÀ-ÿ]+",
            date
        )

        keywords.extend(date_words)

    return list(dict.fromkeys(keywords))


# =====================================================
# TMA SEARCH ENGINE
# =====================================================

def search_tma(location="", query=""):

    documents = []

    discovered_pdfs = []

    errors = []

    # 1. Soma kurasa zote za msingi za TMA
    for source in TMA_SOURCES:

        try:

            result = read_html_page(source["url"])

            if result["success"]:

                documents.append({
                    "name": source["name"],
                    "url": result["url"],
                    "text": result["text"],
                    "type": "HTML",
                    "priority": source["priority"]
                })

                for pdf_url in result["pdf_links"]:

                    discovered_pdfs.append({
                        "name": source["name"] + " PDF",
                        "url": pdf_url,
                        "priority": source["priority"]
                    })

        except Exception as error:

            errors.append(
                source["name"] + ": " + str(error)
            )

    # 2. Tafuta PDF zilizogunduliwa kwenye kurasa
    seen = set()

    pdf_count = 0

    for pdf in discovered_pdfs:

        pdf_url = pdf["url"]

        if pdf_url in seen:
            continue

        seen.add(pdf_url)

        if pdf_count >= MAX_PDF_FILES:
            break

        pdf_count += 1

        result = read_pdf(pdf_url)

        if result.get("success"):

            documents.append({
                "name": pdf["name"],
                "url": pdf_url,
                "text": result["text"],
                "type": "PDF",
                "priority": pdf["priority"]
            })

    # 3. Chuja taarifa zinazohusiana na swali
    keywords = get_search_keywords(
        location,
        query
    )

    ranked_documents = []

    for document in documents:

        text = document["text"].lower()

        score = 0

        for keyword in keywords:

            if keyword in text:
                score += 2

        score += max(
            0,
            5 - document["priority"]
        )

        ranked_documents.append((
            score,
            document
        ))

    ranked_documents.sort(
        key=lambda item: item[0],
        reverse=True
    )

    return {
        "success": bool(documents),
        "documents": [
            item[1]
            for item in ranked_documents
        ],
        "errors": errors,
        "retrieved_at": current_time(),
        "searched_keywords": keywords,
        "location": location,
        "query": query
    }


# =====================================================
# WEATHER INTELLIGENCE
# =====================================================

def get_weather_for_location(location, query=""):

    result = search_tma(
        location=location,
        query=query
    )

    if not result["success"]:

        return {
            "success": False,
            "message": (
                "Imeshindikana kupata taarifa kutoka "
                "kwenye kurasa rasmi za TMA."
            ),
            "errors": result["errors"],
            "source": TMA_HOME
        }

    selected_documents = []

    for document in result["documents"][:8]:

        text = document["text"]

        if not text:
            continue

        selected_documents.append({
            "name": document["name"],
            "url": document["url"],
            "type": document["type"],
            "text": text[:6000]
        })

    return {
        "success": True,
        "location_requested": location,
        "query": query,
        "retrieved_at": result["retrieved_at"],
        "documents": selected_documents,
        "searched_keywords": result["searched_keywords"],
        "errors": result["errors"]
    }


# =====================================================
# FORMAT FOR GEMINI
# =====================================================

def format_weather_context(result):

    if not result or not result.get("success"):

        return (
            "TAARIFA ZA TMA HAZIJAPATIKANA. "
            "Usibuni utabiri. Eleza kuwa taarifa "
            "hazijapatikana kwa sasa."
        )

    sections = []

    sections.append(
        "SHAMBABOT TMA WEATHER INTELLIGENCE"
    )

    sections.append(
        "Eneo la mkulima: "
        + str(result.get("location_requested"))
    )

    sections.append(
        "Swali la mkulima: "
        + str(result.get("query"))
    )

    sections.append(
        "Muda wa kusoma: "
        + str(result.get("retrieved_at"))
    )

    sections.append(
        "\nTAARIFA ZILIZOSOMWA KUTOKA TMA:"
    )

    for index, document in enumerate(
        result.get("documents", []),
        start=1
    ):

        sections.append(
            "\n--- CHANZO " + str(index) + " ---"
        )

        sections.append(
            "Jina: " + document["name"]
        )

        sections.append(
            "Aina: " + document["type"]
        )

        sections.append(
            "Chanzo: " + document["url"]
        )

        sections.append(
            "Maandishi:\n" + document["text"]
        )

    sections.append("""
MAELEKEZO MUHIMU KWA AI:

1. Jibu kwa kutumia ushahidi uliopo kwenye taarifa za TMA.

2. Tafuta kwanza kipindi ambacho mkulima ameuliza.
Usibadilishe utabiri wa siku 10 kuwa utabiri wa mwezi.

3. Ikiwa jina la wilaya halipo, tafuta mkoa,
kanda au eneo la karibu lililotajwa.

4. Usidai kuwa wilaya imetajwa ikiwa imetajwa
mkoa pekee.

5. Tofautisha kaskazini na kusini mwa mkoa pale
TMA inapofanya mgawanyo huo.

6. Tofautisha utabiri wa zamani na utabiri mpya.

7. Taja jina la chanzo na kipindi cha utabiri.

8. Ikiwa taarifa hazijapatikana, sema hivyo.
Usibuni mvua, kiasi cha mvua au tarehe.

9. Ikiwa vyanzo vinatofautiana, eleza tofauti hizo.

10. Toa ushauri wa kilimo unaolingana na taarifa
halisi za hali ya hewa.
""")

    return "\n".join(sections)
