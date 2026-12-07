# ShambaBot – Tanzania Farmer Profile & GPS update

This update adds the first ShambaBot 2.0 foundation: farmer registration, persistent farmer profiles, WhatsApp GPS location capture, and passing the saved profile into Gemini text/image prompts.

## Files changed

- `farmer_engine.py` (new): registration flow, profile storage, GPS validation/storage.
- `app.py`: handles incoming WhatsApp `location` messages and starts registration for a new WhatsApp number.
- `engine.py`: includes the farmer profile as context in text and image AI requests.

## Setup

1. Back up your current deployment and existing data before replacing files.
2. Copy the updated `app.py`, `engine.py`, and new `farmer_engine.py` into the project directory.
3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Keep the existing `.env` values for WhatsApp Cloud API and Gemini:

   ```env
   WHATSAPP_TOKEN=...
   PHONE_NUMBER_ID=...
   VERIFY_TOKEN=...
   GEMINI_API_KEY=...
   GEMINI_MODEL=gemini-3.1-flash-lite
   GRAPH_VERSION=v23.0
   PORT=5000
   ```

5. Deploy/restart the Flask application and confirm the WhatsApp webhook is subscribed to `messages`.

## Farmer flow

- A first-time WhatsApp user is prompted to register.
- Fields are collected one at a time: name, region, district, ward, village, crops, farm size, and soil type.
- After registration, the farmer can share their current WhatsApp location using **Attach/+ → Location → Send your current location**.
- A location message stores latitude/longitude and optional WhatsApp place label.
- `WASIFU` displays the saved profile; `SASISHA TAARIFA` restarts collection from the first missing field.

Profiles are stored in `database/farmers.json`, keyed by WhatsApp sender number. Set `SHAMBABOT_DATA_DIR` to a persistent mounted directory in production; otherwise data may be lost on platforms with ephemeral filesystems.

## Important scope note

This release implements registration and GPS capture only. It does **not yet** connect to TMA live weather, TARI/Wizara agricultural datasets, geocoding, or verified live market prices. The bot is explicitly instructed not to claim current weather or market prices without connected data sources. Those integrations are the next development phase.

## Test

Syntax check:

```bash
python -m py_compile app.py engine.py farmer_engine.py agriculture.py
```


## TMA Weather Intelligence (incremental module)

- Added `weather_engine.py`; existing WhatsApp and registration files are not rewritten.
- Weather questions in `engine.py` now request public TMA bulletin information and pass the source excerpt to Gemini.
- Supported query intent: 5-day (default), 10-day, 24-hour, monthly, seasonal, and agricultural weather page. Public TMA site layouts may change; unavailable data is reported as unavailable, never invented.
- The public pages checked do not expose a documented public JSON API. For commercial/automated production use, confirm data access and redistribution terms with TMA and configure an approved feed if provided.

Optional `.env` settings:

```env
TMA_HOME_URL=https://www.meteo.go.tz/
TMA_10DAY_URL=https://meteo.go.tz/index.php/ten_days_forecasts
TMA_AGROMET_URL=https://www.meteo.go.tz/services/agromet-services
TMA_TIMEOUT_SECONDS=12
TMA_CACHE_SECONDS=1800
```

`requests` is already listed in `requirements.txt`; no new dependency is required.
