"""WhatsApp Cloud API webhook for ShambaBot."""
import os
import hmac
import hashlib
import logging
import threading
import time
from urllib.parse import urlparse

import requests
from flask import Flask, request
from dotenv import load_dotenv

from engine import ask_shambabot, ask_shambabot_with_image
from farmer_engine import process_registration_message, save_gps_location

load_dotenv()
app = Flask(__name__)
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("ShambaBot")

WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "").strip()
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID", "").strip()
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "").strip()
APP_SECRET = os.getenv("META_APP_SECRET", "").strip()
GRAPH_VERSION = os.getenv("GRAPH_VERSION", "v23.0").strip()
PORT = int(os.getenv("PORT", "5000"))
HTTP_TIMEOUT = (10, 30)
MAX_IMAGE_SIZE = int(os.getenv("MAX_IMAGE_SIZE_BYTES", str(5 * 1024 * 1024)))
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_MEDIA_HOSTS = ("facebook.com", "fbcdn.net", "fbsbx.com")

# In-process duplicate suppression. For multiple Render instances, use shared storage.
_seen_ids = {}
_inflight_ids = set()
_seen_lock = threading.Lock()
SEEN_TTL_SECONDS = int(os.getenv("WEBHOOK_DEDUPE_TTL_SECONDS", "86400"))


def _claim_message(message_id):
    """Claim an ID while processing; failed work is released for Meta retry."""
    if not message_id:
        return True
    now = time.time()
    with _seen_lock:
        expired = [key for key, ts in _seen_ids.items() if now - ts > SEEN_TTL_SECONDS]
        for key in expired:
            _seen_ids.pop(key, None)
        if message_id in _seen_ids or message_id in _inflight_ids:
            return False
        _inflight_ids.add(message_id)
        return True


def _finish_message(message_id, success):
    if not message_id:
        return
    with _seen_lock:
        _inflight_ids.discard(message_id)
        if success:
            _seen_ids[message_id] = time.time()
            if len(_seen_ids) > 10000:
                oldest = sorted(_seen_ids.items(), key=lambda item: item[1])[:2000]
                for key, _ in oldest:
                    _seen_ids.pop(key, None)


def _verify_signature(raw_body):
    if not APP_SECRET:
        # Kept permissive for backwards compatibility, but production must set this.
        logger.error("META_APP_SECRET haijawekwa; webhook signature verification is DISABLED")
        return True
    supplied = request.headers.get("X-Hub-Signature-256", "")
    if not supplied.startswith("sha256="):
        return False
    digest = hmac.new(APP_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(supplied.split("=", 1)[1], digest)


def send_whatsapp_message(phone, message):
    if not WHATSAPP_TOKEN or not PHONE_NUMBER_ID:
        raise RuntimeError("WHATSAPP_TOKEN au PHONE_NUMBER_ID haijawekwa kwenye environment.")
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": str(phone),
        "type": "text",
        "text": {"preview_url": False, "body": str(message or "Samahani, sijapata jibu.")[:4000]},
    }
    response = requests.post(
        url,
        headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}", "Content-Type": "application/json"},
        json=payload,
        timeout=HTTP_TIMEOUT,
    )
    if not response.ok:
        logger.error("WhatsApp API error %s: %s", response.status_code, response.text[:1000])
    response.raise_for_status()
    return response.json()


def download_whatsapp_image(media_id):
    if not WHATSAPP_TOKEN:
        raise RuntimeError("WHATSAPP_TOKEN haijawekwa.")
    headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}"}
    metadata_url = f"https://graph.facebook.com/{GRAPH_VERSION}/{media_id}"
    metadata = requests.get(metadata_url, headers=headers, timeout=HTTP_TIMEOUT)
    metadata.raise_for_status()
    media_url = metadata.json().get("url")
    if not media_url:
        raise ValueError("WhatsApp media URL haijapatikana.")
    parsed = urlparse(media_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == d or host.endswith("." + d) for d in ALLOWED_MEDIA_HOSTS):
        raise ValueError("Media URL si host salama inayotarajiwa kutoka Meta.")
    with requests.get(media_url, headers=headers, timeout=HTTP_TIMEOUT, stream=True) as response:
        response.raise_for_status()
        mime = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
        if mime not in ALLOWED_IMAGE_TYPES:
            raise ValueError(f"Aina ya picha haitumiki: {mime or 'haijulikani'}")
        data = bytearray()
        for chunk in response.iter_content(64 * 1024):
            if chunk:
                data.extend(chunk)
                if len(data) > MAX_IMAGE_SIZE:
                    raise ValueError("Picha imezidi ukubwa unaoruhusiwa.")
    if not data:
        raise ValueError("Picha iliyopakuliwa haina data.")
    return bytes(data), mime


@app.get("/webhook")
def verify_webhook():
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge", "")
    if mode == "subscribe" and VERIFY_TOKEN and hmac.compare_digest(token or "", VERIFY_TOKEN):
        logger.info("WhatsApp webhook verified")
        return challenge, 200
    return "Verification failed", 403


def process_text_message(phone, text):
    handled, reply = process_registration_message(phone, text)
    return reply if handled else ask_shambabot(phone, text)


def process_image_message(phone, message):
    image = message.get("image") or {}
    media_id = image.get("id")
    if not media_id:
        raise ValueError("Image media ID haijapatikana.")
    image_bytes, mime = download_whatsapp_image(media_id)
    return ask_shambabot_with_image(phone, image.get("caption", ""), image_bytes, mime)


def process_location_message(phone, message):
    location = message.get("location") or {}
    lat, lon = location.get("latitude"), location.get("longitude")
    if lat is None or lon is None:
        return "Sijaweza kusoma GPS. Tafadhali tuma tena kupitia WhatsApp → Location."
    profile = save_gps_location(phone, lat, lon, location.get("name") or location.get("address"))
    name = profile.get("name") or "mkulima"
    return (
        f"Asante {name}! 📍 Nimepokea GPS location yako na kuihifadhi.\n\n"
        "GPS pekee haithibitishi jina la kijiji/wilaya wala kuwa ni eneo la shamba. "
        "Nitaihusisha na taarifa za karibu pale chanzo kinachofaa kitakapopatikana."
    )


def _handle_one_message(message):
    phone = message.get("from")
    message_id = message.get("id")
    kind = message.get("type")
    if not phone:
        return
    if not _claim_message(message_id):
        logger.info("Ignoring duplicate/in-flight WhatsApp message id=%s", message_id)
        return

    delivered = False
    try:
        if kind == "text":
            body = (message.get("text") or {}).get("body", "").strip()
            if not body:
                _finish_message(message_id, True)
                return
            answer = process_text_message(phone, body)
        elif kind == "image":
            answer = process_image_message(phone, message)
        elif kind == "location":
            answer = process_location_message(phone, message)
        else:
            answer = (
                "Habari mkulima! 🌱 Kwa sasa unaweza kutuma ujumbe wa maandishi, picha ya zao, "
                "au GPS location kupitia WhatsApp."
            )
        send_whatsapp_message(phone, answer)
        delivered = True
    except Exception:
        logger.exception("Message processing failed; message_id=%s type=%s", message_id, kind)
        try:
            send_whatsapp_message(
                phone,
                "Samahani mkulima 🌱 Nimepata changamoto kuchakata ujumbe wako. "
                "Tafadhali jaribu tena baadaye."
            )
            delivered = True
        except Exception:
            logger.exception("Could not send fallback WhatsApp response")
    finally:
        _finish_message(message_id, delivered)


@app.post("/webhook")
def receive_message():
    raw = request.get_data(cache=True, as_text=False)
    if not _verify_signature(raw):
        logger.warning("Rejected webhook with invalid Meta signature")
        return "Invalid signature", 403
    try:
        data = request.get_json(silent=True) or {}
        for entry in data.get("entry", []) or []:
            for change in entry.get("changes", []) or []:
                value = change.get("value") or {}
                for status in value.get("statuses", []) or []:
                    logger.info("WhatsApp delivery status=%s recipient=%s", status.get("status"), status.get("recipient_id"))
                    if status.get("status") == "failed":
                        logger.error("WhatsApp delivery failed: %s", status.get("errors"))
                for message in value.get("messages", []) or []:
                    _handle_one_message(message)
    except Exception:
        logger.exception("Webhook payload processing error")
        # Return 200 after parsing failure to avoid endless Meta retries for malformed payloads.
    return "EVENT_RECEIVED", 200


@app.get("/")
def home():
    return {
        "service": "ShambaBot",
        "status": "running",
        "features": ["WhatsApp text", "image analysis", "farmer profile", "GPS location", "TMA and agriculture context"],
        "webhook_signature_check": bool(APP_SECRET),
    }, 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT, debug=False)
