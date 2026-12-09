
import os
import json
import logging
import tempfile

from threading import RLock
from pathlib import Path

from google.genai import types
from google import genai
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# =====================================
# PROJECT MODULES
# =====================================

from tma_weather import (
    get_weather_for_location,
    format_weather_context
)

from farmer_engine import (
    profile_context,
    get_farmer,
    normalize_phone
)

from location_engine import location_context, resolve_query_location

from tanzania_data import (
    get_tanzania_agri_context,
    format_tanzania_agri_context
)

from market_engine import (
    search_market_prices,
    format_market_context
)

# agriculture.py inaweza kuwa haipo kwenye project.
try:
    from agriculture import AGRICULTURE_SYSTEM
except ImportError:
    AGRICULTURE_SYSTEM = """
    Wewe ni ShambaBot, msaidizi wa kilimo Tanzania.
    Toa ushauri sahihi, wa vitendo na unaoendana na mazingira
    ya kilimo cha Tanzania. Usibuni taarifa za kisayansi.
    """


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

client = genai.Client(
    api_key=API_KEY
) if API_KEY else None

if not API_KEY:
    logger.error("GEMINI_API_KEY haijapatikana!")


# =====================================
# MEMORY DATABASE
# =====================================

DATABASE = Path(
    os.getenv("SHAMBABOT_DATA_DIR", ROOT)
)

DATABASE.mkdir(
    parents=True,
    exist_ok=True
)

MEMORY_FILE = DATABASE / "memory.json"

_MEMORY_LOCK = RLock()


def load_memory():

    with _MEMORY_LOCK:

        if not MEMORY_FILE.exists():
            MEMORY_FILE.write_text(
                "{}",
                encoding="utf-8"
            )

        try:
            data = json.loads(
                MEMORY_FILE.read_text(
                    encoding="utf-8"
                )
            )

            return data if isinstance(data, dict) else {}

        except Exception as error:

            logger.error(
                "Memory loading error: %s",
                error
            )

            return {}


def save_memory(memory):

    with _MEMORY_LOCK:

        fd, tmp = tempfile.mkstemp(
            prefix="memory_",
            suffix=".json",
            dir=str(DATABASE)
        )

        try:

            with os.fdopen(
                fd,
                "w",
                encoding="utf-8"
            ) as file:

                json.dump(
                    memory,
                    file,
                    ensure_ascii=False,
                    indent=2
                )

                file.flush()
                os.fsync(file.fileno())

            os.replace(
                tmp,
                MEMORY_FILE
            )

        finally:

            if os.path.exists(tmp):
                os.unlink(tmp)


# =====================================
# FARMER LOCATION
# =====================================

def get_farmer_location(farmer_profile, loc_context, message=""):
    """Build a location string, preferring a place explicitly named in this question."""
    text = (message or "").casefold()
    known_places = [
        "kimamba", "kilosa", "morogoro", "mbeya", "iringa", "dodoma",
        "kilombero", "ulanga", "gairo", "mvomero", "kilosa mjini",
        "dar es salaam", "pwani", "tanga", "ruvuma"
    ]
    explicit = [place for place in known_places if place in text]
    if explicit:
        # Preserve the named locality and add the farmer's region as context,
        # but do not silently substitute a profile location for the question.
        parts = list(explicit)
        if isinstance(farmer_profile, dict):
            region = farmer_profile.get("region") or farmer_profile.get("mkoa")
            if region and str(region).casefold() not in [x.casefold() for x in parts]:
                parts.append(str(region))
        return ", ".join(dict.fromkeys(parts))

    if isinstance(farmer_profile, dict):
        fields = ["village", "village_name", "kata", "ward", "district", "wilaya", "region", "mkoa", "location"]
        parts = []
        for field in fields:
            value = farmer_profile.get(field)
            if value and str(value).strip() and str(value).casefold() not in {"sijui", "haijulikani", "unknown"}:
                if str(value) not in parts:
                    parts.append(str(value).strip())
        if parts:
            return ", ".join(parts)
    if loc_context:
        return str(loc_context)
    return "Tanzania"


# =====================================
# QUESTION DETECTORS
# =====================================

def is_weather_question(message):

    keywords = [
        "hali ya hewa",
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
        "wiki hii",
        "mwelekeo wa mvua",
        "hali ya anga",
        "bulletin",
        "bulletins",
        "jarida la tma",
        "taarifa ya tma",
        "taarifa za tma",
        "tma bulletin",
        "agromet",
        "agrometeorological",
        "utabiri wa tma",
        "tma imetoa",
        "tma iliyotolewa"
    ]

    message = (message or "").casefold()

    return any(
        word in message
        for word in keywords
    )


def is_market_question(message):

    keywords = [
        "bei",
        "soko",
        "yanauzwa",
        "unauzwa",
        "shilingi",
        "gunia",
        "debe",
        "kilo",
        "kg",
        "bei ya"
    ]

    message = (message or "").casefold()

    return any(
        word in message
        for word in keywords
    )


def is_agriculture_question(message):

    keywords = [
        "tari",
        "tosci",
        "wizara ya kilimo",
        "ushauri wa kilimo",
        "mbegu",
        "mbolea",
        "magonjwa",
        "wadudu",
        "kilimo"
    ]

    message = (message or "").casefold()

    return any(
        word in message
        for word in keywords
    )


# =====================================
# TMA WEATHER AGENT
# =====================================

def create_tma_weather_context(message, farmer_profile, loc_context, phone=None):
    """Retrieve official TMA evidence using the question's explicit location first."""
    try:
        # Query location has priority over the saved profile. The resolver only
        # returns a phrase explicitly stated by the farmer, otherwise profile location.
        if phone:
            location = resolve_query_location(phone, message)
        else:
            location = get_farmer_location(farmer_profile, loc_context, message=message)

        if not location or location == "Eneo halijathibitishwa":
            location = "Tanzania"

        logger.info(
            "TMA lookup started | location=%s | query=%s",
            location,
            (message or "")[:250]
        )
        weather_result = get_weather_for_location(location=location, query=message)
        if not isinstance(weather_result, dict):
            logger.error("TMA returned unexpected result type: %s", type(weather_result).__name__)
            return "TAARIFA ZA TMA HAZIJAPATIKANA. Mfumo ulipokea jibu lisilotarajiwa. Usibuni utabiri."

        logger.info(
            "TMA lookup finished | success=%s | category=%s | docs=%s | pdfs=%s/%s",
            weather_result.get("success"),
            weather_result.get("category"),
            len(weather_result.get("documents", [])),
            weather_result.get("pdfs_read_attempted"),
            weather_result.get("pdfs_discovered")
        )
        return format_weather_context(weather_result)
    except Exception as error:
        logger.exception("TMA Agent error: %s", error)
        return (
            "TAARIFA ZA TMA HAZIJAPATIKANA. ShambaBot imeshindwa kuthibitisha "
            "taarifa za TMA kwa sasa. Usibuni mvua, joto, tarehe au utabiri."
        )


# =====================================
# MARKET CONTEXT
# =====================================

def build_market_context(
    message,
    farmer_profile
):

    try:

        result = search_market_prices(
            message,
            farmer_profile
        )

        return format_market_context(result)

    except Exception:

        logger.exception(
            "Market engine error"
        )

        return (
            "Taarifa za bei za soko hazijapatikana."
        )


# =====================================
# TANZANIA AGRICULTURE CONTEXT
# =====================================

def build_agriculture_context(
    message,
    farmer_profile
):

    try:

        result = get_tanzania_agri_context(
            message,
            farmer_profile
        )

        return format_tanzania_agri_context(
            result
        )

    except Exception:

        logger.exception(
            "Tanzania agriculture engine error"
        )

        return (
            "Taarifa za taasisi za kilimo "
            "hazijapatikana kwa sasa."
        )


# =====================================
# CONVERSATION HISTORY
# =====================================

def get_conversation_history(history):

    conversation = ""

    for item in history[-12:]:

        conversation += (
            f"{item.get('role', '')}: "
            f"{item.get('content', '')}\n"
        )

    return conversation


# =====================================
# SAVE CONVERSATION
# =====================================

def save_conversation(
    memory,
    phone,
    history,
    message,
    answer
):

    history.append({
        "role": "Mkulima",
        "content": message
    })

    history.append({
        "role": "ShambaBot",
        "content": answer
    })

    memory[phone] = history[-24:]

    save_memory(memory)


# =====================================
# SHAMBABOT AI ENGINE
# =====================================

def ask_shambabot(
    phone,
    message
):

    phone = normalize_phone(phone)

    logger.info(
        "Processing farmer message: %s",
        phone
    )

    if not client:

        return (
            "Samahani mkulima, huduma yetu ya AI "
            "haipatikani kwa sasa. Tafadhali jaribu tena."
        )

    try:

        # ---------------------------------
        # MEMORY
        # ---------------------------------

        memory = load_memory()

        if phone not in memory:
            memory[phone] = []

        history = memory[phone]

        conversation = get_conversation_history(
            history
        )

        # ---------------------------------
        # FARMER PROFILE
        # ---------------------------------

        farmer_info = profile_context(phone)

        farmer_profile = get_farmer(phone)

        loc_context = location_context(phone)
        query_location = resolve_query_location(phone, message)

        # ---------------------------------
        # INITIAL CONTEXTS
        # ---------------------------------

        weather_context = (
            "Hakuna ombi la hali ya hewa."
        )

        market_context = (
            "Hakuna ombi la bei za soko."
        )

        agri_context = (
            "Hakuna ombi maalumu la data za taasisi."
        )

        weather_requested = is_weather_question(
            message
        )

        market_requested = is_market_question(
            message
        )

        agriculture_requested = is_agriculture_question(
            message
        )

        # ---------------------------------
        # TMA WEATHER AGENT
        # ---------------------------------

        if weather_requested:

            logger.info(
                "Weather question detected."
            )

            weather_context = create_tma_weather_context(
                message,
                farmer_profile,
                loc_context,
                phone=phone
            )

        # ---------------------------------
        # MARKET ENGINE
        # ---------------------------------

        if market_requested:

            logger.info(
                "Market question detected."
            )

            market_context = build_market_context(
                message,
                farmer_profile
            )

        # ---------------------------------
        # TANZANIA AGRICULTURE DATA
        # ---------------------------------

        if agriculture_requested:

            logger.info(
                "Agriculture question detected."
            )

            agri_context = build_agriculture_context(
                message,
                farmer_profile
            )

        # ---------------------------------
        # GEMINI PROMPT
        # ---------------------------------

        prompt = f"""
{AGRICULTURE_SYSTEM}


WEWE NI SHAMBABOT

Wewe ni msaidizi wa kilimo Tanzania.
Unawasaidia wakulima kupata taarifa sahihi,
ushauri wa kilimo na kuelewa taarifa za taasisi.


TAARIFA ZA MKULIMA:

{farmer_info}


TAARIFA ZA ENEO LA MKULIMA KUTOKA KWENYE WASIFU:

{loc_context}


ENEO LINALOULIZIWA KWENYE UJUMBE HUU:

{query_location}


TAARIFA ZA HALI YA HEWA KUTOKA TMA:

{weather_context}


TAARIFA ZA TAASISI ZA KILIMO TANZANIA:

{agri_context}


TAARIFA ZA BEI ZA MASOKO:

{market_context}


MAELEKEZO YA JUMLA:

1. Jibu kwa lugha ambayo mkulima ametumia.
2. Tumia Kiswahili rahisi na fasaha.
3. Toa majibu yenye manufaa na yanayotekelezeka.
4. Tumia taarifa za mkulima zilizopo kwenye profile.
5. Uliza swali la ziada pale taarifa muhimu zinapokosekana.
6. Usibuni taarifa za kisayansi.
7. Usidai kuwa umetumia chanzo ambacho hakipo kwenye data.


KANUNI ZA TMA NA HALI YA HEWA:

1. Kwa swali la hali ya hewa AU bulletin/taarifa ya TMA,
   tumia taarifa za TMA zilizoambatanishwa hapo juu.
   Usijibu kwa maarifa ya jumla kana kwamba umeisoma bulletin.

2. Soma taarifa zote zilizopatikana, si sentensi moja tu.

3. Zingatia kama taarifa ni ya siku 10, mwezi,
   msimu au taarifa ya kilimo.

4. Tofautisha utabiri wa wilaya, mkoa na kanda.

5. Kama Kilosa haijatajwa moja kwa moja,
   usidai kuwa TMA imetoa utabiri mahsusi wa Kilosa.

6. Kama Morogoro imetajwa, eleza sehemu au ukanda
   wa Morogoro uliotajwa ikiwa chanzo kinaeleza.

7. Kama taarifa ni ya zamani, itaje kama taarifa
   ya kihistoria, si utabiri wa sasa.

8. Usibuni mvua, joto, upepo wala tarehe.

9. Usitengeneze utabiri wa kila siku kama TMA
   haijatoa utabiri huo.

10. Taja chanzo na muda wa kusoma taarifa.

11. Ikiwa taarifa hazitoshi kujibu swali,
    eleza wazi badala ya kukisia.

12. Usijibu kuwa TMA haina taarifa kabla ya
    kuchunguza maandishi yote yaliyoambatanishwa.


KANUNI ZA BEI:

1. Tumia rekodi za Market Engine pekee.
2. Kama rekodi hazipo, sema bei haijapatikana.
3. Usibuni bei za mazao.
4. Taja tarehe na chanzo ikiwa vinapatikana.


KANUNI ZA TAASISI:

Usidai kuwa taarifa imetoka TARI, TOSCI,
Wizara ya Kilimo au SUA isipokuwa imepatikana
kwenye data iliyounganishwa.


KANUNI ZA ENEO:

1. Tofautisha kijiji, kata, wilaya na mkoa.
2. Usibuni GPS au reverse-geocoding.
3. Usichukulie taarifa ya mkoa kuwa ya kijiji.


HISTORIA YA MAZUNGUMZO:

{conversation}


UJUMBE MPYA WA MKULIMA:

{message}


Jibu ujumbe mpya kwa kuzingatia taarifa zote
zilizopo kwenye mfumo.
"""

        # ---------------------------------
        # GEMINI REQUEST
        # ---------------------------------

        logger.info(
            "Sending request to Gemini: %s",
            MODEL
        )

        response = client.models.generate_content(
            model=MODEL,
            contents=prompt
        )

        answer = (
            response.text or ""
        ).strip()

        if not answer:

            return (
                "Samahani mkulima, sijapata jibu kwa sasa. "
                "Tafadhali jaribu tena."
            )

        # ---------------------------------
        # SAVE MEMORY
        # ---------------------------------

        save_conversation(
            memory,
            phone,
            history,
            message,
            answer
        )

        logger.info(
            "ShambaBot response generated successfully."
        )

        return answer

    except Exception:

        logger.exception(
            "SHAMBABOT ENGINE ERROR"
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

        conversation = get_conversation_history(
            history
        )

        farmer_info = profile_context(phone)

        loc_context = location_context(phone)

        prompt = f"""
{AGRICULTURE_SYSTEM}


WEWE NI SHAMBABOT, MSAIDIZI WA KILIMO TANZANIA.


TAARIFA ZA MKULIMA:

{farmer_info}


TAARIFA ZA ENEO:

{loc_context}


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
9. Tumia Kiswahili rahisi na fasaha.


HISTORIA YA MAZUNGUMZO:

{conversation}


UJUMBE WA MKULIMA:

{message if message else "Tafadhali chunguza picha hii."}


Toa uchambuzi wenye tahadhari na usahihi.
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

        answer = (
            response.text or ""
        ).strip()

        if not answer:

            return (
                "Samahani, sijaweza kuchambua picha. "
                "Tafadhali jaribu tena."
            )

        save_conversation(
            memory,
            phone,
            history,
            message or "[Picha ya zao]",
            answer
        )

        return answer

    except Exception:

        logger.exception(
            "SHAMBABOT VISION ERROR"
        )

        return (
            "Samahani mkulima, nimepata changamoto "
            "wakati wa kuchambua picha yako. "
            "Tafadhali jaribu tena."
        )
