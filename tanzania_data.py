"""Tanzania agricultural information connector.
Supports a configured/approved JSON endpoint. No undocumented API is assumed.
If no endpoint is configured, it returns trusted institutional references and
asks the AI to label general knowledge as such, not as a live institutional fact.
"""
import os, logging, time
import requests
from urllib.parse import quote

log = logging.getLogger('ShambaBot.TanzaniaData')
TIMEOUT = int(os.getenv('TZ_AGRI_TIMEOUT_SECONDS','12'))
API_URL = os.getenv('TZ_AGRI_API_URL','').strip()
API_KEY = os.getenv('TZ_AGRI_API_KEY','').strip()
SOURCES = [
    ('Wizara ya Kilimo', 'https://www.kilimo.go.tz/'),
    ('TARI - Tanzania Agricultural Research Institute', 'https://www.tari.go.tz/'),
    ('TOSCI - Tanzania Official Seed Certification Institute', 'https://www.tosci.go.tz/'),
    ('Sokoine University of Agriculture', 'https://www.sua.ac.tz/'),
    ('TMA', 'https://www.meteo.go.tz/'),
]


def get_tanzania_agri_context(query, profile=None):
    profile = profile or {}
    location = ', '.join(str(profile.get(k)) for k in ('district','region') if profile.get(k))
    crop = profile.get('crops') or ''
    if API_URL:
        try:
            headers = {'Accept':'application/json'}
            if API_KEY: headers['Authorization'] = f'Bearer {API_KEY}'
            r = requests.get(API_URL, params={'q':query,'location':location,'crop':crop}, headers=headers, timeout=TIMEOUT)
            r.raise_for_status()
            data = r.json()
            if isinstance(data, dict):
                return {'available':True,'source':data.get('source') or API_URL,'updated_at':data.get('updated_at'),'content':data.get('content') or data.get('results') or data}
            return {'available':True,'source':API_URL,'content':data}
        except Exception as exc:
            log.warning('Tanzania agri endpoint failed: %s', exc)
    return {
        'available':False,
        'message':'Hakuna endpoint ya data za kilimo Tanzania iliyosanidiwa au haikupatikana. Usidai kuwa majibu yametoka TARI/Wizara bila chanzo kilichosomwa.',
        'institutional_sources':SOURCES,
        'location':location,
        'crop':crop
    }


def format_tanzania_agri_context(data):
    if data.get('available'):
        return (f"DATA YA KILIMO TANZANIA ILIYOPATIKANA\nChanzo: {data.get('source')}\n"
                f"Tarehe ya chanzo: {data.get('updated_at') or 'haikutolewa'}\nMaudhui: {data.get('content')}\n"
                'Tumia tu madai yanayoungwa mkono na maudhui haya.')
    refs = '\n'.join(f"- {n}: {u}" for n,u in data.get('institutional_sources',[]))
    return (data.get('message','Data haipatikani.') + '\nTaasisi za kuangalia:\n' + refs +
            '\nUnaweza kutoa maarifa ya jumla ya kilimo lakini yatambulishe kama mwongozo wa jumla, si data rasmi iliyothibitishwa.')
