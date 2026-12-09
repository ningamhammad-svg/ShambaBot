SHAMBABOT - MAFaili YA AWAMU ZILIZOBAKI

ZIP hii ina replacement kamili za:
- farmer_engine.py
- location_engine.py
- app.py
- market_engine.py
- tanzania_data.py

JINSI YA KUWEKA
1. Hifadhi backup ya mafaili ya sasa.
2. Copy mafaili haya kwenye root ya ShambaBot na replace yenye majina yanayofanana.
3. Usifute farmers.json au memory.json. Hakikisha SHAMBABOT_DATA_DIR inaelekeza kwenye persistent disk ya Render.
4. Hakikisha requirements.txt ina Flask, requests, python-dotenv na dependencies za engine/Gemini zilizopo tayari.
5. Deploy, kisha jaribu usajili, WASIFU, BADILI, GPS, ujumbe wa maandishi na picha.

ENV VARS
- WhatsApp: WHATSAPP_TOKEN, PHONE_NUMBER_ID, VERIFY_TOKEN, GRAPH_VERSION.
- Webhook signature: META_APP_SECRET (pendekezwa kuwekwa; bila hiyo signature verification imezimwa).
- Farmer data persistence: SHAMBABOT_DATA_DIR.
- Market feed: MARKET_API_URL, MARKET_API_KEY, MARKET_TIMEOUT_SECONDS.
- Tanzania agriculture feed: TZ_AGRI_API_URL, TZ_AGRI_API_KEY, TZ_AGRI_TIMEOUT_SECONDS.

MUHIMU KUHUSU DATA FEEDS
market_engine.py na tanzania_data.py hazibuni API za TARI/Wizara/masoko. Lazima uweke endpoint halisi, iliyoidhinishwa na inayofuata JSON schema iliyoelezwa ndani ya mafaili. Bila endpoint, bot itasema data haijathibitishwa.

WEBHOOK
- Dedupe ya message ID ni ya process moja tu. Ikiwa Render ina instances nyingi, tumia Redis/database ya pamoja ili kuzuia duplicate processing kwa uhakika.
- Webhook bado inachakata ujumbe ndani ya request; kwa traffic kubwa, hatua inayofuata ni queue/background worker.
- Signature verification itawashwa tu META_APP_SECRET ikiwa imewekwa.

COMPATIBILITY
Public functions zilizohifadhiwa kwa engine.py: farmer_engine.profile_context/get_farmer/normalize_phone/process_registration_message/save_gps_location; location_engine.location_context; market_engine.search_market_prices/format_market_context; tanzania_data.get_tanzania_agri_context/format_tanzania_agri_context.
