import os
import json
import logging
import tempfile
from tma_weather import get_weather_for_location
from threading import RLock
from google.genai import types
from pathlib import Path
from google import genai
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

from agriculture import AGRICULTURE_SYSTEM
from farmer_engine import profile_context, get_farmer, normalize_phone
from weather_engine import get_tma_weather, format_weather_context
from location_engine import location_context
from tanzania_data import get_tanzania_agri_context, format_tanzania_agri_context
from market_engine import search_market_prices, format_market_context


# =====================================
# CONFIGURATION
# =====================================

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("ShambaBot")

API_KEY = os.getenv("GEMINI_API_KEY")

MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.1-flash-lite"
)

if not API_KEY:
    logger.error("GEMINI_API_KEY haijapatikana!")

client = genai.Client(
    api_key=API_KEY
) if API_KEY else None


# =====================================
# MEMORY DATABASE
# =====================================

# Tumia memory.json iliyopo kwenye root ya repository.
# SHAMBABOT_DATA_DIR ikitolewa, farmer_engine na engine zitaelekezwa
# kwenye directory hiyo hiyo kwa kuhifadhi data.
DATABASE = Path(os.getenv("SHAMBABOT_DATA_DIR", ROOT))
DATABASE.mkdir(parents=True, exist_ok=True)
MEMORY_FILE = DATABASE / "memory.json"
_MEMORY_LOCK = RLock()


def load_memory():
    with _MEMORY_LOCK:
        if not MEMORY_FILE.exists():
            MEMORY_FILE.write_text("{}", encoding="utf-8")
        try:
            data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception as error:
            logger.error("Memory loading error: %s", error)
            return {}


def save_memory(memory):
    with _MEMORY_LOCK:
        fd, tmp = tempfile.mkstemp(prefix="memory_", suffix=".json", dir=str(DATABASE))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(memory, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, MEMORY_FILE)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


# =====================================
# SHAMBABOT AI ENGINE
# =====================================

def ask_shambabot(phone, message):

    phone = normalize_phone(phone)
    logger.info("Processing farmer message: %s", phone)

    if not client:

        logger.error(
            "Gemini client haijaanzishwa. "
            "Kagua GEMINI_API_KEY."
        )

        return (
            "Samahani mkulima, huduma yetu ya AI "
            "haipatikani kwa sasa. Tafadhali jaribu tena."
        )

    try:

        memory = load_memory()

        if phone not in memory:

            memory[phone] = []

        history = memory[phone]

        conversation = ""

        for item in history[-12:]:

            conversation += (
                f"{item['role']}: "
                f"{item['content']}\n"
            )

        farmer_info = profile_context(phone)
        farmer_profile = get_farmer(phone)
        loc_context = location_context(phone)
        lower_message = message.casefold()
        weather_terms = ("hali ya hewa", "utabiri", "mvua", "kupanda wiki", "siku saba", "siku 7", "siku kumi", "siku 10", "joto", "ukame", "tahadhari ya mvua", "kesho", "wiki hii")
        market_terms = ("bei", "soko", "yanauzwa", "unauzwa", "shilingi", "gunia", "debe", "kilo", "kg")
        agri_terms = ("tari", "tosci", "wizara ya kilimo", "ushauri wa kilimo", "mbegu", "mbolea", "magonjwa", "wadudu", "kilimo")
        weather_context = "Hakuna ombi la hali ya hewa katika ujumbe huu."
        market_context = "Hakuna ombi la bei za soko katika ujumbe huu."
        agri_context = "Hakuna utafutaji maalumu wa data za taasisi uliofanyika kwa ujumbe huu."
        if any(term in lower_message for term in weather_terms):
            weather_context = format_weather_context(get_tma_weather(farmer_profile, query=message))
        if any(term in lower_message for term in market_terms):
            market_context = format_market_context(search_market_prices(message, farmer_profile))
        if any(term in lower_message for term in agri_terms):
            agri_context = format_tanzania_agri_context(get_tanzania_agri_context(message, farmer_profile))

        prompt = f"""
{AGRICULTURE_SYSTEM}

MAELEZO YA MKULIMA:
{farmer_info}

TAARIFA ZA ENEO LA MKULIMA:
{loc_context}

TAARIFA ZA HALI YA HEWA (TMA):
{weather_context}

DATA ZA TAASISI ZA KILIMO TANZANIA:
{agri_context}

BEI ZA MASOKO:
{market_context}

MAELEKEZO YA ZIADA:

- Wewe ni ShambaBot, mtaalamu wa masuala ya kilimo.
- Jibu kwa lugha ambayo mkulima ametumia.
- Tumia Kiswahili fasaha pale mkulima anapotumia Kiswahili.
- Toa majibu yenye manufaa na yanayotekelezeka.
- Uliza maswali ya ziada pale taarifa hazijakamilika.
- Usibuni taarifa za kisayansi au dawa za mimea.
- Kwa maswali ya hali ya hewa, tumia taarifa za TMA zilizoambatanishwa tu.
- Kwa bei, tumia rekodi za Market Engine pekee; kama hazipo sema bei haijapatikana.
- Usidai kuwa taarifa imetoka TARI/Wizara/TOSCI/SUA isipokuwa imepatikana kwenye data iliyounganishwa.
- Tofautisha taarifa ya mkulima, GPS, eneo la mkoa na eneo la wilaya; usibuni reverse-geocoding.
- Ikiwa TMA haijarudisha data ya eneo, sema wazi kuwa data haijapatikana; usibuni utabiri.
- Usichukulie utabiri wa mkoa/kanda kuwa utabiri wa kijiji au GPS ya shamba.
- Taja chanzo na muda wa taarifa za hali ya hewa pale zinapopatikana.
- Usitoe uamuzi wa kupanda wiki hii bila utabiri wa eneo na taarifa za msimu/udongo zinazohitajika.
- Toa tahadhari kuhusu matumizi salama ya viuatilifu.
- Usijibu nje ya mada bila sababu.

MAZUNGUMZO YALIYOPITA:

{conversation}

UJUMBE MPYA WA MKULIMA:

{message}

Jibu ujumbe huu kwa kuzingatia historia ya mazungumzo.
"""

        logger.info(
            "Sending request to Gemini model: %s",
            MODEL
        )

        response = client.models.generate_content(
            model=MODEL,
            contents=prompt
        )

        answer = (response.text or "").strip()

        if not answer:

            logger.warning(
                "Gemini returned empty response."
            )

            return (
                "Samahani mkulima, sijapata jibu kwa sasa. "
                "Tafadhali jaribu tena."
            )

        # SAVE FARMER MESSAGE

        history.append({

            "role": "Mkulima",

            "content": message

        })

        # SAVE AI RESPONSE

        history.append({

            "role": "ShambaBot",

            "content": answer

        })

        # KEEP RECENT CONVERSATION

        memory[phone] = history[-24:]

        save_memory(memory)

        logger.info(
            "Gemini response generated successfully."
        )

        return answer

    except Exception:

        logger.exception(
            "SHAMBABOT GEMINI ERROR"
        )

        return (
            "Samahani mkulima, nimepata changamoto "
            "ya kiufundi wakati wa kutengeneza jibu. "
            "Tafadhali jaribu tena baada ya muda mfupi."
        )


# =====================================
# CLEAR FARMER MEMORY
# =====================================

def clear_farmer_memory(phone):

    memory = load_memory()

    if phone in memory:

        del memory[phone]

        save_memory(memory)

        logger.info(
            "Memory cleared for farmer: %s",
            phone
        )

        return True

    return False

# =====================================
# SHAMBABOT VISION
# =====================================

def ask_shambabot_with_image(phone, message, image_bytes, mime_type):

    phone = normalize_phone(phone)
    if not client:
        return "Samahani, huduma ya AI haipatikani kwa sasa."

    try:

        memory = load_memory()

        if phone not in memory:
            memory[phone] = []

        history = memory[phone]

        conversation = ""

        for item in history[-12:]:
            conversation += (
                f"{item['role']}: {item['content']}\n"
            )

        farmer_info = profile_context(phone)
        farmer_profile = get_farmer(phone)
        loc_context = location_context(phone)
        lower_message = message.casefold()
        weather_terms = ("hali ya hewa", "utabiri", "mvua", "kupanda wiki", "siku saba", "siku 7", "siku kumi", "siku 10", "joto", "ukame", "tahadhari ya mvua", "kesho", "wiki hii")
        market_terms = ("bei", "soko", "yanauzwa", "unauzwa", "shilingi", "gunia", "debe", "kilo", "kg")
        agri_terms = ("tari", "tosci", "wizara ya kilimo", "ushauri wa kilimo", "mbegu", "mbolea", "magonjwa", "wadudu", "kilimo")
        weather_context = "Hakuna ombi la hali ya hewa katika ujumbe huu."
        market_context = "Hakuna ombi la bei za soko katika ujumbe huu."
        agri_context = "Hakuna utafutaji maalumu wa data za taasisi uliofanyika kwa ujumbe huu."
        if any(term in lower_message for term in weather_terms):
            weather_context = format_weather_context(get_tma_weather(farmer_profile, query=message))
        if any(term in lower_message for term in market_terms):
            market_context = format_market_context(search_market_prices(message, farmer_profile))
        if any(term in lower_message for term in agri_terms):
            agri_context = format_tanzania_agri_context(get_tanzania_agri_context(message, farmer_profile))

        prompt = f"""
{AGRICULTURE_SYSTEM}

{farmer_info}

WEWE NI SHAMBABOT, AFISA UGANI WA KILIMO WA KIDIJITALI.

MKULIMA AMETUMA PICHA YA ZAO LAKE.

MAELEKEZO:

1. Chunguza picha kwa makini.
2. Eleza hali ya mmea inayoonekana.
3. Tambua dalili zinazoweza kuashiria ugonjwa.
4. Eleza sababu zinazowezekana.
5. Toa ushauri wa hatua za awali.
6. Usibuni majibu kama huna uhakika.
7. Usipendekeze dawa bila ushahidi wa kutosha.
8. Uliza maswali ya ziada inapohitajika.

HISTORIA YA MAZUNGUMZO:

{conversation}

UJUMBE WA MKULIMA:

{message if message else "Tafadhali chunguza picha hii."}

Jibu kwa Kiswahili rahisi na fasaha.
"""

        image_part = types.Part.from_bytes(
            data=image_bytes,
            mime_type=mime_type
        )

        response = client.models.generate_content(
            model=MODEL,
            contents=[prompt, image_part]
        )

        answer = (response.text or "").strip()

        if not answer:
            return "Samahani, sijaweza kuchambua picha. Jaribu tena."

        history.append({
            "role": "Mkulima",
            "content": message or "[Picha ya zao]"
        })

        history.append({
            "role": "ShambaBot",
            "content": answer
        })

        memory[phone] = history[-24:]

        save_memory(memory)

        return answer

    except Exception:

        logger.exception("SHAMBABOT VISION ERROR")

        return (
            "Samahani mkulima, nimepata changamoto "
            "wakati wa kuchambua picha yako. Jaribu tena."
        )
