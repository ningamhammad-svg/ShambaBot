# ShambaBot – Combined Intelligence Patch

This is an incremental update based on the ZIP supplied on 7 December 2026. It does not replace the WhatsApp webhook or image pipeline.

## Files included in this patch

- `farmer_engine.py` – normalized WhatsApp sender IDs, durable farmer profiles, multi-field location parsing, profile display/update, GPS saving.
- `location_engine.py` – consistent region/district/ward/village/GPS context.
- `weather_engine.py` – TMA public bulletin reader from the supplied project; it does not claim an official API or invent a forecast.
- `tanzania_data.py` – adapter for an authorized Tanzania agricultural information API/feed; institutional reference list when no feed is configured.
- `market_engine.py` – adapter for a configured market-price feed; validates crop, price, unit, date and source, and labels records older than 14 days.
- `engine.py` – routes weather, market and Tanzania agriculture questions into the corresponding modules and passes the farmer/location context to Gemini.
- `.env.example`, `requirements.txt` – configuration/dependencies.

## Install safely

1. Back up the deployed project and, separately, download the live `farmers.json` and `memory.json` from the hosting persistent disk.
2. Upload/replace ONLY the code/config files listed above. Do not overwrite or reset the live JSON data files.
3. Keep your current `.env` secrets. Add optional settings from `.env.example` only when applicable.
4. Install dependencies: `pip install -r requirements.txt`.
5. Restart/redeploy the service.

## Persistent storage is required

The ZIP intentionally does not contain replacement `farmers.json` or `memory.json` files. Keep the production data files. If the hosting filesystem is ephemeral, configure `SHAMBABOT_DATA_DIR` to a persistent mounted directory and move/copy BOTH JSON databases there before restart. Do not point the app to an empty directory or the bot will appear to forget farmers.

## Features and honest limitations

### Farmer memory + registration
- Sender phone is normalized to digits so `+255...`, spaces and punctuation do not create separate profiles.
- A completed profile is not sent back through registration when the farmer asks a normal question.
- A combined location message such as `Morogoro, wilaya ya Kilosa, kata ya Kimamba, kijiji cha Kimamba` is parsed into separate fields.
- `WASIFU` shows the stored profile. `BADILI: mkoa=Morogoro` updates one field.

### Location intelligence
- Uses farmer-entered administrative location and optional WhatsApp GPS.
- GPS is not silently treated as the farm location unless the farmer says it is.
- This patch does not perform a verified reverse-geocoding lookup from coordinates to village/ward.

### Weather (TMA)
- Reads public TMA web pages/bulletins as the existing project did.
- TMA has not been represented here as a confirmed public JSON API. Public bulletin layout can change and the connector may return unavailable.
- It will not invent daily rainfall, temperature or village-level forecasts. Regional bulletins are labelled as regional.
- For production/commercial use, obtain TMA's approved feed/access and terms directly.

### Tanzania agricultural information
- `TZ_AGRI_API_URL` is an adapter slot, not a made-up TARI/Wizara API. Configure only an endpoint/feed you are authorized to use.
- Without it, the AI receives official institutional reference websites and is instructed not to claim that generic knowledge came from an institution.

### Market prices
- `MARKET_API_URL` is an adapter slot for a provider-approved feed. No live price source is assumed.
- Records without crop, numeric price, unit, date and source are discarded.
- Records older than 14 days are labelled old, not today's price.

## Suggested smoke tests

1. Complete a test registration and send `WASIFU`.
2. Send `Morogoro, wilaya ya Kilosa, kata ya Kimamba, kijiji cha Kimamba` during registration; verify all four fields are captured and the next question asks about crops.
3. Ask a normal agriculture question after registration; the bot should not restart registration.
4. Send `WASIFU` before and after a server restart; the profile must persist on the hosting disk.
5. Ask for Kilosa weather; if TMA does not publish a matching extract, the bot must say it could not verify local data.
6. Ask for maize prices; until an authorized market feed is configured, the bot must say prices are unavailable.

## Important

This patch improves routing and data adapters. It does not magically create access to private/undocumented TMA, TARI or market APIs. Those connections require real endpoint details, credentials/permission, and provider-specific response schemas.
