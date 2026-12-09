import os
import json
import logging
import tempfile

from threading import RLock
from pathlib import Path

from google.genai import types
from google import genai
from dotenv import load_dotenv

# TMA direct website reader
from tma_weather import get_weather_for_location, format_weather_context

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

DATABASE = Path(os.getenv("SHAMBABOT_DATA_DIR", ROOT))
DATABASE.mkdir(parents=True, exist_ok=True)

MEMORY_FILE = DATABASE / "memory.json"

_MEMORY_LOCK = RLock()


def load_memory():

    with _MEMORY_LOCK:

        if not MEMORY_FILE.exists():
            MEMORY_FILE.write_text("{}", encoding="utf-8")

        try:

            data = json.loads(
                MEMORY_FILE.read_text(encoding="utf-8")
            )

            return data if isinstance(data, dict) else {}

        except Exception as error:

            logger.error("Memory loading error: %s", error)

            return {}


def save_memory(memory):

    with _MEMORY_LOCK:

        fd, tmp = tempfile.mkstemp(
            prefix="memory_",
            suffix=".json",
            dir=str(DATABASE)
        )

        try:

            with os.fdopen(fd, "w", encoding="utf-8") as f:

                json.dump(
                    memory,
                    f,
                    ensure_ascii=False,
                    indent=2
                )

                f.flush()
                os.fsync(f.fileno())

            os.replace(tmp, MEMORY_FILE)

        finally:

            if os.path.exists(tmp):
                os.unlink(tmp)


# =====================================
# LOCATION HELPER
# =====================================

def get_farmer_location(farmer_profile, loc_context):

    """
    Tafuta eneo la mkulima kutoka kwenye profile.
    """

    if isinstance(farmer_profile, dict):

        possible_fields = [
            "village",
            "village_name",
            "kata",
            "ward",
            "district",
            "wilaya",
            "region",
            "mkoa",
            "location"
        ]

        parts = []

        for field in possible_fields:

            value = farmer_profile.get(field)

            if value and str(value) not in parts:
                parts.append(str(value))

        if parts:
            return ", ".join(parts)

    if loc_context:
        return str(loc_context)

    return "Tanzania"


# =====================================
# WEATHER QUESTION DETECTOR
# =====================================

def is_weather_question(message):

    keywords = [
        "hali ya hewa",
        "utabiri wa hali ya hewa",
        "utabiri",
        "utabiri wa mvua",
        "mvua lini",
        "mvua zitanyesha",
        "siku kumi zijazo",
        "siku 10",
        "siku saba",
        "siku 7",
        "weather",
        "kunyesha",
        "mvua",
        "joto",
        "ukame",
        "tahadhari ya mvua",
        "kesho",
        "wiki hii"
    ]

    message = message.casefold()

    return any(word in message for word in keywords)


# =====================================
# TMA DIRECT WEBSITE CONNECTION
# =====================================

def create_tma_weather_context(message, farmer_profile, loc_context):

    """
    Jaribu kusoma taarifa moja kwa moja kutoka tovuti ya TMA.
    """

    location = get_farmer_location(
        farmer_profile,
        loc_context
    )

    logger.info(
        "TMA weather request for location: %s",
        location
    )

    try:

        weather = get_weather_for_location(location)

        if weather and weather.get("success"):

            forecast = weather.get(
                "forecast_text",
                ""
            )

            source = weather.get(
                "source",
                "TMA"
            )

            retrieved_at = weather.get(
                "retrieved_at",
                "Muda haujapatikana"
            )

            if not forecast:

                raise ValueError(
                    "TMA haijarudisha maandishi ya utabiri."
                )

            logger.info(
                "TMA website data retrieved successfully."
            )

            return f"""
TAARIFA ZILIZOSOMWA MOJA KWA MOJA KUTOKA TOVUTI YA TMA

Eneo lililoombwa:
{location}

Swali la mkulima:
{message}

Taarifa kutoka TMA:
{forecast}

Muda ambao mfumo ulisoma ukurasa:
{retrieved_at}

Chanzo:
{source}

MAELEKEZO MUHIMU:

1. Tumia taarifa zilizo hapo juu kujibu mkulima.
2. Tafuta kama eneo la mkulima limetajwa moja kwa moja.
3. Ikiwa Kilosa haijatajwa lakini Morogoro imetajwa,
   eleza kuwa taarifa ni ya Morogoro, si lazima iwe ya Kilosa pekee.
4. Ikiwa taarifa ni ya kanda, usidai ni utabiri wa wilaya.
5. Usibuni mvua, joto, upepo au tarehe.
6. Usitengeneze utabiri wa kila siku ikiwa TMA haijatoa taarifa hizo.
7. Taja chanzo na muda wa taarifa.
8. Ikiwa taarifa hazitoshi kujibu swali, sema wazi.
9. Toa ushauri wa kilimo unaoendana na taarifa zilizopo.
"""

        logger.warning(
            "TMA direct reader returned no usable forecast."
        )

        return """
TAARIFA ZA HALI YA HEWA HAZIJAPATIKANA.

Tovuti ya TMA haikurudisha taarifa zinazoweza kusomwa.

Usibuni utabiri wa hali ya hewa.
Mwambie mkulima kuwa taarifa rasmi hazijapatikana kwa sasa.
"""

    except Exception as error:

        logger.exception(
            "TMA direct website reading failed: %s",
            error
        )

        return """
TAARIFA ZA HALI YA HEWA HAZIJAPATIKANA.

Mfumo umeshindwa kusoma taarifa za TMA kwa sasa.

Usibuni utabiri, mvua au viwango vya joto.
Eleza kwa mkulima kuwa huduma ya taarifa za TMA
haijapatikana kwa wakati huu.
"""


# =====================================
# MARKET AND AGRICULTURE CONTEXT
# =====================================

def build_market_context(message, farmer_profile):

    try:

        return format_market_context(
            search_market_prices(
                message,
                farmer_profile
            )
        )

    except Exception:

        logger.exception("Market engine error")

        return "Taarifa za bei za soko hazijapatikana."


def build_agriculture_context(message, farmer_profile):

    try:

        return format_tanzania_agri_context(
            get_tanzania_agri_context(
                message,
                farmer_profile
            )
        )

    except Exception:

        logger.exception("Tanzania agriculture engine error")

        return "Taarifa za taasisi za kilimo hazijapatikana."


# =====================================
# SHAMBABOT AI ENGINE
# =====================================

def ask_shambabot(phone, message):

    phone = normalize_phone(phone)

    logger.info(
        "Processing farmer message: %s",
        phone
    )

    if not client:

        logger.error(
            "Gemini client haijaanzishwa. Kagua GEMINI_API_KEY."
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

        # ---------------------------------
        # DETECT QUESTION TYPES
        # ---------------------------------

        weather_terms = (
            "hali ya hewa",
            "utabiri",
            "mvua",
            "kupanda wiki",
            "siku saba",
            "siku 7",
            "siku kumi",
            "siku 10",
            "joto",
            "ukame",
            "tahadhari ya mvua",
            "kesho",
            "wiki hii"
        )

        market_terms = (
            "bei",
            "soko",
            "yanauzwa",
            "unauzwa",
            "shilingi",
            "gunia",
            "debe",
            "kilo",
            "kg"
        )

        agri_terms = (
            "tari",
            "tosci",
            "wizara ya kilimo",
            "ushauri wa kilimo",
            "mbegu",
            "mbolea",
            "magonjwa",
            "wadudu",
            "kilimo"
        )

        weather_context = (
            "Hakuna ombi la hali ya hewa katika ujumbe huu."
        )

        market_context = (
            "Hakuna ombi la bei za soko katika ujumbe huu."
        )

        agri_context = (
            "Hakuna utafutaji maalumu wa data za taasisi."
        )

        # ---------------------------------
        # TMA WEATHER
        # ---------------------------------

        if is_weather_question(message):

            weather_context = create_tma_weather_context(
                message,
                farmer_profile,
                loc_context
            )

        # ---------------------------------
        # MARKET PRICES
        # ---------------------------------

        if any(term in lower_message for term in market_terms):

            market_context = build_market_context(
                message,
                farmer_profile
            )

        # ---------------------------------
        # TANZANIA AGRICULTURE DATA
        # ---------------------------------

        if any(term in lower_message for term in agri_terms):

            agri_context = build_agriculture_context(
                message,
                farmer_profile
            )

        # ---------------------------------
        # GEMINI PROMPT
        # ---------------------------------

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

- Wewe ni ShambaBot, msaidizi wa kilimo Tanzania.
- Jibu kwa lugha ambayo mkulima ametumia.
- Tumia Kiswahili fasaha pale mkulima anapotumia Kiswahili.
- Toa majibu yenye manufaa na yanayotekelezeka.
- Uliza maswali ya ziada pale taarifa hazijakamilika.
- Usibuni taarifa za kisayansi au dawa za mimea.

KANUNI ZA HALI YA HEWA:

- Kwa maswali ya hali ya hewa, tumia taarifa za TMA
  zilizoambatanishwa kwenye prompt hii.
- Usibuni mvua, joto, upepo au utabiri.
- Ikiwa taarifa za TMA hazijapatikana, sema wazi.
- Usitumie maarifa ya jumla ya AI kama utabiri halisi.
- Usichukulie utabiri wa mkoa/kanda kuwa utabiri wa kijiji.
- Taja chanzo na muda wa taarifa pale zinapopatikana.
- Tofautisha utabiri wa siku kumi na taarifa za msimu.
- Usitoe uamuzi wa kupanda wiki hii bila taarifa zinazohitajika.

KANUNI ZA BEI:

- Kwa bei, tumia rekodi za Market Engine pekee.
- Kama rekodi hazipo, sema bei haijapatikana.
- Usibuni bei za mazao.

KANUNI ZA TAASISI:

- Usidai kuwa taarifa imetoka TARI, Wizara, TOSCI au SUA
  isipokuwa imepatikana kwenye data iliyounganishwa.

KANUNI ZA ENEO:

- Tofautisha taarifa ya mkulima, GPS, mkoa na wilaya.
- Usibuni reverse-geocoding.

KANUNI NYINGINE:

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

        # ---------------------------------
        # SAVE FARMER MESSAGE
        # ---------------------------------

        history.append({
            "role": "Mkulima",
            "content": message
        })

        # ---------------------------------
        # SAVE AI RESPONSE
        # ---------------------------------

        history.append({
            "role": "ShambaBot",
            "content": answer
        })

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

    phone = normalize_phone(phone)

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

def ask_shambabot_with_image(
    phone,
    message,
    image_bytes,
    mime_type
):

    phone = normalize_phone(phone)

    if not client:

        return (
            "Samahani, huduma ya AI haipatikani kwa sasa."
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

        prompt = f"""
{AGRICULTURE_SYSTEM}

MAELEZO YA MKULIMA:

{farmer_info}

TAARIFA ZA ENEO:

{loc_context}

WEWE NI SHAMBABOT, MSAIDIZI WA KILIMO WA KIDIJITALI.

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
            contents=[
                prompt,
                image_part
            ]
        )

        answer = (response.text or "").strip()

        if not answer:

            return (
                "Samahani, sijaweza kuchambua picha. "
                "Jaribu tena."
            )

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

        logger.exception(
            "SHAMBABOT VISION ERROR"
        )

        return (
            "Samahani mkulima, nimepata changamoto "
            "wakati wa kuchambua picha yako. "
            "Jaribu tena."
        )
