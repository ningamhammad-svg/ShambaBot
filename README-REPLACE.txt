SHAMBABOT - FILES TO REPLACE

ZIP hii ina mafaili mawili tu yaliyorekebishwa baada ya ukaguzi wa ZIP uliyotuma:
1. engine.py
2. tma_weather.py

NAMNA YA KUTUMIA
1. Pakua ZIP hii na ifungue.
2. Tengeneza backup ya engine.py na tma_weather.py zilizopo kwenye GitHub/project yako.
3. Replace mafaili hayo mawili kwa yaliyomo kwenye ZIP hii.
4. Usibadilishe app.py, farmer_engine.py, market_engine.py au mafaili mengine katika hatua hii.
5. Hakikisha requirements.txt ina: requests, beautifulsoup4, pypdf, google-genai, python-dotenv, flask, gunicorn.
6. Deploy kwenye Render, kisha tuma majaribio ya bulletin ya tarehe maalumu na utabiri wa mwezi.

ENV HIARI
TMA_TIMEOUT_SECONDS=30
TMA_CACHE_SECONDS=600
TMA_MAX_PDF_FILES=40
TMA_AGROMET_PAGES=8

MUHIMU
- Code hizi zimekaguliwa kwa Python syntax (py_compile), lakini hazijajaribiwa dhidi ya tovuti ya TMA/Render ndani ya mazingira haya.
- Mfumo bado hauwezi kusoma PDF iliyoskanwa kama picha bila OCR.
- TMA inaweza kubadilisha muundo wa tovuti; log za Render ndizo zitathibitisha ufanisi wa retrieval.
- Usipakie .env au API keys kwenye GitHub.
