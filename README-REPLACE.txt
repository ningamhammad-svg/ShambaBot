SHAMBABOT - FULL REPLACEMENT PACKAGE

ZIP hii imetengenezwa kutoka kwenye ZIP ya ShambaBot-main (2).zip uliyotuma.
Ina mafaili yafuatayo ya kubadilisha:
- engine.py
- tma_weather.py
- farmer_engine.py
- location_engine.py
- app.py
- market_engine.py
- tanzania_data.py
- requirements.txt

KABLA YA KUBADILISHA
1. Hifadhi nakala ya project ya sasa.
2. Usifute farmers.json au memory.json zilizopo kwenye Render persistent disk.
3. Usipakie .env, GEMINI_API_KEY, WHATSAPP_TOKEN, META_APP_SECRET au API keys GitHub.

KUWEKA
1. Fungua ZIP.
2. Copy mafaili yaliyotajwa hapo juu kwenye root ya ShambaBot na uruhusu Replace.
3. Usibadilishe agriculture.py, weather_engine.py, farmers.json au memory.json kwa hatua hii.
4. Commit/push GitHub; Render itafanya deploy kulingana na mipangilio yako.

ENV VARS MUHIMU RENDER
- GEMINI_API_KEY
- WHATSAPP_TOKEN
- PHONE_NUMBER_ID
- VERIFY_TOKEN
- META_APP_SECRET (muhimu kuwasha uthibitishaji wa sahihi ya webhook)
- SHAMBABOT_DATA_DIR (elekeza kwenye persistent disk ya Render)

ENV VARS HIARI
- TMA_TIMEOUT_SECONDS=30
- TMA_CACHE_SECONDS=600
- TMA_MAX_PDF_FILES=40
- TMA_AGROMET_PAGES=8
- MARKET_API_URL (HTTPS endpoint halisi ya mtoa huduma wa bei)
- MARKET_API_KEY (ikiwa provider anaitaka)
- TZ_AGRI_API_URL (HTTPS endpoint halisi ya taarifa za kilimo)
- TZ_AGRI_API_KEY (ikiwa provider anaitaka)

MUHIMU KUHUSU DATA
- Market Engine na Tanzania Data hazibuni bei au taarifa. Bila endpoint halisi iliyosanidiwa, zitaripoti data haipatikani.
- TMA PDF iliyoskanwa kama picha inaweza kushindwa kusomeka bila OCR.
- Utafutaji wa tarehe unaonyesha kama tarehe imetajwa ndani ya nyaraka; tarehe hiyo lazima bado ihakikiwe kuwa ni tarehe ya kuchapishwa, si kipindi cha utabiri.
- WhatsApp deduplication ni ya process moja. Kwa Render instances nyingi, tumia database/Redis ya pamoja ili kupata deduplication ya uhakika.
- META_APP_SECRET ikikosekana, webhook signature verification imezimwa kwa uoanifu; weka secret kwenye Render kwa usalama.

MAJARIBIO BAADA YA DEPLOY
1. Tafuta bulletin ya TMA iliyotolewa tarehe 2 Desemba 2026 kuhusu kilimo.
2. Nipe utabiri wa TMA wa Morogoro kwa mwezi Desemba 2026.
3. Nipe muhtasari wa utabiri wa mvua wa tarehe 1 hadi 10 Desemba 2026.
4. Niko Kimamba, Kilosa. Tumia taarifa za Morogoro na maeneo yanayohusiana kunieleza hali ya hewa.
5. Tuma SASISHA TAARIFA kisha BADILI: mkoa=Morogoro kuthibitisha sasisho la wasifu.

UKAGUZI ULIOFANYWA
- Python syntax check kwa mafaili yote yaliyotolewa.
- Basic unit checks za location resolver, crop/location filtering na date parsing.
- Hakuna madai kwamba Render, WhatsApp, Gemini au TMA live endpoint zimejaribiwa kutoka mazingira haya.
