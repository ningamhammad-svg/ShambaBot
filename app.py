import os
import logging
import requests

from flask import Flask, request
from dotenv import load_dotenv

from engine import ask_shambabot, ask_shambabot_with_image
from farmer_engine import process_registration_message, save_gps_location, get_farmer


# =====================================
# CONFIGURATION
# =====================================

load_dotenv()

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("ShambaBot")

WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN")

PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID")

VERIFY_TOKEN = os.getenv("VERIFY_TOKEN")

PORT = int(os.getenv("PORT", 5000))

GRAPH_VERSION = os.getenv(
    "GRAPH_VERSION",
    "v23.0"
)

MAX_IMAGE_SIZE = 5 * 1024 * 1024

ALLOWED_IMAGE_TYPES = [
    "image/jpeg",
    "image/png",
    "image/webp"
]


# =====================================
# WHATSAPP MESSAGE SENDER
# =====================================

def send_whatsapp_message(phone, message):

    url = (
        f"https://graph.facebook.com/"
        f"{GRAPH_VERSION}/"
        f"{PHONE_NUMBER_ID}/messages"
    )

    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json"
    }

    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": phone,
        "type": "text",
        "text": {
            "preview_url": False,
            "body": message[:4000]
        }
    }

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=30
    )

    if not response.ok:

        logger.error(
            "WHATSAPP API ERROR: %s %s",
            response.status_code,
            response.text
        )

    response.raise_for_status()

    return response.json()


# =====================================
# DOWNLOAD WHATSAPP IMAGE
# =====================================

def download_whatsapp_image(media_id):

    logger.info(
        "Downloading farmer image: %s",
        media_id
    )

    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}"
    }

    # STEP 1: GET IMAGE URL

    media_endpoint = (
        f"https://graph.facebook.com/"
        f"{GRAPH_VERSION}/{media_id}"
    )

    response = requests.get(
        media_endpoint,
        headers=headers,
        timeout=30
    )

    response.raise_for_status()

    media_data = response.json()

    media_url = media_data.get("url")

    if not media_url:

        raise ValueError(
            "WhatsApp media URL haijapatikana."
        )

    # STEP 2: DOWNLOAD IMAGE

    image_response = requests.get(
        media_url,
        headers=headers,
        timeout=60,
        stream=True
    )

    image_response.raise_for_status()

    mime_type = image_response.headers.get(
        "Content-Type",
        ""
    ).split(";")[0].lower()

    if mime_type not in ALLOWED_IMAGE_TYPES:

        raise ValueError(
            f"Image format not supported: {mime_type}"
        )

    # STEP 3: READ IMAGE SAFELY

    image_bytes = bytearray()

    for chunk in image_response.iter_content(
        chunk_size=64 * 1024
    ):

        if not chunk:
            continue

        image_bytes.extend(chunk)

        if len(image_bytes) > MAX_IMAGE_SIZE:

            raise ValueError(
                "Image exceeds maximum size of 5MB."
            )

    if not image_bytes:

        raise ValueError(
            "Downloaded image is empty."
        )

    logger.info(
        "Image downloaded successfully. Size: %s bytes",
        len(image_bytes)
    )

    return bytes(image_bytes), mime_type


# =====================================
# WEBHOOK VERIFICATION
# =====================================

@app.route("/webhook", methods=["GET"])
def verify_webhook():

    mode = request.args.get("hub.mode")

    token = request.args.get("hub.verify_token")

    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN:

        logger.info(
            "WHATSAPP WEBHOOK VERIFIED"
        )

        return challenge, 200

    return "Verification failed", 403


# =====================================
# PROCESS TEXT MESSAGE
# =====================================

def process_text_message(phone, message):

    logger.info(
        "Processing farmer text message: %s",
        phone
    )

    handled, registration_reply = process_registration_message(phone, message)
    if handled:
        return registration_reply

    answer = ask_shambabot(
        phone,
        message
    )

    return answer


# =====================================
# PROCESS IMAGE MESSAGE
# =====================================

def process_image_message(phone, message):

    logger.info(
        "Processing farmer image: %s",
        phone
    )

    image_info = message.get(
        "image",
        {}
    )

    media_id = image_info.get("id")

    caption = image_info.get(
        "caption",
        ""
    )

    if not media_id:

        raise ValueError(
            "Image media ID haijapatikana."
        )

    # DOWNLOAD IMAGE

    image_bytes, mime_type = download_whatsapp_image(
        media_id
    )

    # SEND IMAGE TO GEMINI VISION

    answer = ask_shambabot_with_image(
        phone,
        caption,
        image_bytes,
        mime_type
    )

    return answer


# =====================================
# PROCESS WHATSAPP GPS LOCATION
# =====================================

def process_location_message(phone, message):
    location = message.get("location", {})
    latitude = location.get("latitude")
    longitude = location.get("longitude")
    if latitude is None or longitude is None:
        return "Sijaweza kusoma GPS location. Tafadhali tuma tena kupitia WhatsApp → Location."
    profile = save_gps_location(
        phone,
        latitude,
        longitude,
        location.get("name") or location.get("address")
    )
    name = profile.get("name") or "mkulima"
    return (
        f"Asante {name}! 📍 Nimepokea GPS location yako na kuihifadhi kwenye wasifu wako.\n\n"
        "Nitatumia eneo hili kuboresha utafutaji wa taarifa za karibu pale huduma husika zitakapounganishwa. "
        "Kumbuka: kupokea GPS pekee hakumaanishi tayari nimepata utabiri wa hali ya hewa au bei za soko za moja kwa moja."
    )


# =====================================
# RECEIVE WHATSAPP MESSAGES
# =====================================

@app.route("/webhook", methods=["POST"])
def receive_message():

    data = request.get_json(
        silent=True
    ) or {}

    try:

        for entry in data.get("entry", []):

            for change in entry.get("changes", []):

                value = change.get(
                    "value",
                    {}
                )

                # =================================
                # MESSAGE DELIVERY STATUS
                # =================================

                for status in value.get(
                    "statuses",
                    []
                ):

                    state = status.get("status")

                    recipient = status.get(
                        "recipient_id"
                    )

                    logger.info(
                        "WHATSAPP DELIVERY STATUS: %s",
                        status
                    )

                    if state == "failed":

                        logger.error(
                            "MESSAGE DELIVERY FAILED: %s",
                            status.get("errors")
                        )

                    elif state == "delivered":

                        logger.info(
                            "MESSAGE DELIVERED TO %s",
                            recipient
                        )

                    elif state == "read":

                        logger.info(
                            "MESSAGE READ BY %s",
                            recipient
                        )

                # =================================
                # RECEIVE FARMER MESSAGES
                # =================================

                for message in value.get(
                    "messages",
                    []
                ):

                    phone = message.get("from")

                    message_type = message.get("type")

                    if not phone:
                        continue

                    logger.info(
                        "NEW FARMER MESSAGE: %s | TYPE: %s",
                        phone,
                        message_type
                    )

                    try:

                        # =================================
                        # TEXT MESSAGE
                        # =================================

                        if message_type == "text":

                            text = message.get(
                                "text",
                                {}
                            ).get(
                                "body",
                                ""
                            ).strip()

                            if not text:
                                continue

                            logger.info(
                                "STEP 1: TEXT AI PROCESSING"
                            )

                            answer = process_text_message(
                                phone,
                                text
                            )

                        # =================================
                        # IMAGE MESSAGE
                        # =================================

                        elif message_type == "image":

                            logger.info(
                                "STEP 1: IMAGE PROCESSING"
                            )

                            answer = process_image_message(
                                phone,
                                message
                            )

                        # =================================
                        # GPS LOCATION MESSAGE
                        # =================================

                        elif message_type == "location":
                            answer = process_location_message(phone, message)

                        # =================================
                        # UNSUPPORTED MESSAGE
                        # =================================

                        else:

                            logger.info(
                                "UNSUPPORTED MESSAGE TYPE: %s",
                                message_type
                            )

                            answer = (
                                "Habari mkulima! 🌱\n\n"
                                "Kwa sasa ShambaBot anapokea "
                                "ujumbe wa maandishi na picha "
                                "za mazao.\n\n"
                                "Tafadhali tuma swali lako "
                                "au picha ya zao lako."
                            )

                        # =================================
                        # SEND AI RESPONSE
                        # =================================

                        logger.info(
                            "STEP 2: WHATSAPP RESPONSE SENDING"
                        )

                        result = send_whatsapp_message(
                            phone,
                            answer
                        )

                        logger.info(
                            "WHATSAPP API RESPONSE: %s",
                            result
                        )

                    except Exception:

                        logger.exception(
                            "MESSAGE PROCESSING ERROR"
                        )

                        try:

                            send_whatsapp_message(
                                phone,
                                (
                                    "Samahani mkulima 🌱\n\n"
                                    "Nimepata changamoto "
                                    "wakati wa kuchakata "
                                    "ujumbe wako. Tafadhali "
                                    "jaribu tena."
                                )
                            )

                        except Exception:

                            logger.exception(
                                "FAILED TO SEND ERROR MESSAGE"
                            )

    except Exception:

        logger.exception(
            "WEBHOOK PROCESSING ERROR"
        )

    return "EVENT_RECEIVED", 200


# =====================================
# HEALTH CHECK
# =====================================

@app.route("/", methods=["GET"])
def home():

    return {
        "service": "ShambaBot",
        "status": "running",
        "description": "AI Agricultural Assistant",
        "features": [
            "WhatsApp Text Messaging",
            "WhatsApp Image Reception",
            "Gemini AI Vision Integration",
            "Farmer Registration and Profile Memory",
            "WhatsApp GPS Location Capture"
        ]
    }, 200


# =====================================
# START SERVER
# =====================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=PORT,
        debug=False
    )
