```python
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo
import re

TMA_10DAY_URL = "https://meteo.go.tz/index.php/ten_days_forecasts"
TMA_HOME_URL = "https://www.meteo.go.tz/"

TIMEOUT = 20


def clean_text(text):
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def fetch_tma_page(url):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/120 Safari/537.36"
        )
    }

    response = requests.get(
        url,
        headers=headers,
        timeout=TIMEOUT
    )

    response.raise_for_status()
    response.encoding = response.apparent_encoding

    return response.text


def read_tma_forecast():
    """
    Fungua ukurasa rasmi wa TMA na usome taarifa za siku 10.
    """

    try:
        html = fetch_tma_page(TMA_10DAY_URL)
        soup = BeautifulSoup(html, "html.parser")

        for element in soup([
            "script",
            "style",
            "nav",
            "footer",
            "header"
        ]):
            element.decompose()

        page_text = clean_text(soup.get_text(" ", strip=True))

        if not page_text or len(page_text) < 200:
            return {
                "success": False,
                "message": "TMA haijarejesha taarifa zinazosomeka.",
                "source": TMA_10DAY_URL
            }

        # Chukua sehemu muhimu zinazohusu utabiri.
        keywords = [
            "10 Days Forecast",
            "UTABIRI",
            "MWELEKEO WA HALI YA HEWA",
            "Morogoro",
            "MVUA",
            "joto"
        ]

        relevant_sections = []

        for keyword in keywords:
            position = page_text.lower().find(keyword.lower())

            if position >= 0:
                start = max(0, position - 250)
                end = min(len(page_text), position + 1800)

                section = page_text[start:end]

                if section not in relevant_sections:
                    relevant_sections.append(section)

        if relevant_sections:
            forecast_text = "\n\n".join(relevant_sections)
        else:
            forecast_text = page_text[:10000]

        return {
            "success": True,
            "source": TMA_10DAY_URL,
            "retrieved_at": datetime.now(
                ZoneInfo("Africa/Dar_es_Salaam")
            ).strftime("%d/%m/%Y %H:%M"),
            "forecast_text": forecast_text[:12000]
        }

    except requests.exceptions.Timeout:
        return {
            "success": False,
            "message": "TMA imechelewa kujibu. Jaribu tena baadaye.",
            "source": TMA_10DAY_URL
        }

    except requests.exceptions.RequestException as error:
        return {
            "success": False,
            "message": "Imeshindikana kufungua tovuti ya TMA.",
            "error": str(error),
            "source": TMA_10DAY_URL
        }

    except Exception as error:
        return {
            "success": False,
            "message": "Hitilafu imetokea wakati wa kusoma taarifa za TMA.",
            "error": str(error),
            "source": TMA_10DAY_URL
        }


def get_weather_for_location(location):
    """
    Rudisha taarifa za TMA pamoja na eneo lililoombwa.
    """

    if not location:
        location = "Tanzania"

    result = read_tma_forecast()

    if not result.get("success"):
        return result

    return {
        "success": True,
        "location_requested": location,
        "source": result["source"],
        "retrieved_at": result["retrieved_at"],
        "forecast_text": result["forecast_text"],
        "instructions": """
        Tumia taarifa hizi kutoka TMA kujibu swali la mkulima.

        MUHIMU:
        1. Tafuta kama eneo lililoombwa limetajwa moja kwa moja.
        2. Kama eneo halijatajwa, tafuta taarifa ya mkoa au kanda
           inayoweza kulihusu.
        3. Usidai utabiri wa wilaya ikiwa TMA imetoa taarifa ya kanda tu.
        4. Eleza wazi kama taarifa ni ya mkoa, kanda au wilaya.
        5. Usibuni kiwango cha mvua, joto au tarehe.
        6. Usitengeneze utabiri wa kila siku ikiwa TMA haijatoa
           taarifa hizo.
        7. Onyesha tarehe ya taarifa ikiwa imepatikana.
        8. Toa ushauri wa kilimo unaoendana na taarifa zilizopo.
        9. Kama taarifa hazitoshi, sema hivyo wazi.
        """
    }
```
