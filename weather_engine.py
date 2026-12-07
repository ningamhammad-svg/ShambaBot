"""TMA weather bulletin connector for ShambaBot.

Uses publicly accessible TMA web pages only. TMA does not publish a documented
public JSON API in the sources checked for this patch, so this adapter extracts
published bulletin text and NEVER fabricates point forecasts. For a production
API/feed, set TMA_WEATHER_URL only after TMA grants/provides an endpoint and
schema. This module deliberately labels regional vs district-level coverage.
"""
from __future__ import annotations

import os
import re
import time
import logging
from html.parser import HTMLParser
from urllib.parse import urljoin

import requests

log = logging.getLogger("ShambaBot.Weather")
TMA_HOME = os.getenv("TMA_HOME_URL", "https://www.meteo.go.tz/")
TMA_10DAY = os.getenv("TMA_10DAY_URL", "https://meteo.go.tz/index.php/ten_days_forecasts")
TMA_AGROMET = os.getenv("TMA_AGROMET_URL", "https://www.meteo.go.tz/services/agromet-services")
TMA_TIMEOUT = int(os.getenv("TMA_TIMEOUT_SECONDS", "12"))
CACHE_SECONDS = int(os.getenv("TMA_CACHE_SECONDS", "1800"))
_cache = {}

class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts=[]; self.links=[]; self._anchor=[]; self._href=None
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self._href = dict(attrs).get('href'); self._anchor=[]
        if tag in ('p','li','h1','h2','h3','br','tr'):
            self.parts.append('\n')
    def handle_endtag(self, tag):
        if tag == 'a' and self._href:
            label=' '.join(''.join(self._anchor).split())
            if label: self.links.append((label, self._href))
            self._href=None; self._anchor=[]
        if tag in ('p','li','h1','h2','h3','tr'):
            self.parts.append('\n')
    def handle_data(self, data):
        s=data.strip()
        if s:
            self.parts.append(s+' ')
            if self._href is not None: self._anchor.append(s)

def _fetch(url):
    now=time.time(); cached=_cache.get(url)
    if cached and now-cached[0] < CACHE_SECONDS: return cached[1]
    headers={'User-Agent':'ShambaBot-Tanzania/1.0 (agricultural weather information; contact: configure TMA-approved access)'}
    response=requests.get(url, headers=headers, timeout=TMA_TIMEOUT)
    response.raise_for_status()
    parser=_TextParser(); parser.feed(response.text)
    text=re.sub(r'[ \t]+',' ', ''.join(parser.parts))
    text=re.sub(r'\n\s*\n+', '\n', text).strip()
    result={'url':url,'text':text,'links':parser.links,'fetched_at':time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}
    _cache[url]=(now,result)
    return result

def _discover_link(home, terms):
    for label, href in home['links']:
        low=label.lower()
        if any(term in low for term in terms): return urljoin(home['url'], href)
    return None

def _location_terms(profile, explicit_location=None):
    vals=[]
    if explicit_location: vals.append(str(explicit_location))
    if profile:
        for k in ('village','ward','district','region'):
            v=profile.get(k)
            if v and str(v).lower() not in ('haijulikani','sijui','—'): vals.append(str(v))
    # Prioritize specific names (village/ward/district) before region.
    return list(dict.fromkeys(v.strip() for v in vals if v.strip()))

def _extract_relevant(text, terms):
    lines=[re.sub(r'\s+',' ', x).strip(' -•\t') for x in re.split(r'[\n.!?]+', text) if x.strip()]
    weather_words=('mvua','joto','mawingu','radi','upepo','ukavu','utabiri','thundershower','rain','temperature','hali ya hewa','tahadhari')
    matches=[]
    for line in lines:
        low=line.lower()
        if any(t.lower() in low for t in terms) and any(w in low for w in weather_words):
            if line not in matches: matches.append(line)
    return matches[:8]

def get_tma_weather(profile=None, query='', forecast='auto', explicit_location=None):
    """Return a Swahili evidence packet or an honest unavailable message."""
    profile=profile or {}
    terms=_location_terms(profile, explicit_location)
    if not terms:
        return {'available':False,'message':'Sijapata eneo la mkulima. Taja mkoa na wilaya au shiriki GPS ya shamba.'}
    q=(query or '').lower()
    kind=forecast
    if kind=='auto':
        if any(x in q for x in ('siku kumi','siku 10','siku 10')): kind='10day'
        elif any(x in q for x in ('siku saba','siku 7','wiki')): kind='10day'
        elif any(x in q for x in ('tahadhari', 'hali mbaya ya hewa', 'alert')): kind='alerts'
        elif any(x in q for x in ('maeneo madogo', 'eneo dogo', 'kijiji', 'gps')): kind='small_area'
        elif any(x in q for x in ('ushauri wa kilimo', 'hali ya hewa kilimo', 'agromet')): kind='agromet'
        elif 'msimu' in q: kind='seasonal'
        elif 'mwezi' in q: kind='monthly'
        elif 'saa 24' in q or 'kesho' in q: kind='24h'
        else: kind='5day'
    try:
        home=_fetch(TMA_HOME)
        if kind=='10day':
            page=_fetch(TMA_10DAY)
            coverage='Utabiri wa siku 10 wa TMA (eneo/kanda kulingana na bulletin)'
        elif kind=='agromet':
            page=_fetch(TMA_AGROMET)
            coverage='Huduma/ushauri wa TMA wa hali ya hewa kwa kilimo; ukurasa huu unaweza kuelekeza kwenye jarida badala ya utabiri wa kila siku.'
        else:
            terms_map={
                '24h':(('saa 24','saa ishirini na nne','24 hours'), 'Utabiri wa saa 24 wa TMA'),
                '5day':(('siku tano','five days','5 days'), 'Utabiri wa siku 5 wa TMA'),
                'monthly':(('kila mwezi','mwezi','monthly'), 'Utabiri wa mwezi wa TMA'),
                'seasonal':(('msimu','seasonal'), 'Mwelekeo wa msimu wa TMA'),
                'alerts':(('tahadhari','alert','hali mbaya'), 'Tahadhari za TMA'),
                'small_area':(('maeneo madogo','small area','eneo dogo'), 'Utabiri wa maeneo madogo wa TMA'),
            }
            labels,coverage=terms_map.get(kind,terms_map['5day'])
            url=_discover_link(home, labels)
            page=_fetch(url) if url else home
        relevant=_extract_relevant(page['text'], terms)
        # If only region is available in a line, report it as regional, never district-specific.
        specific=terms[:-1] if len(terms)>1 else terms
        district_match=any(any(s.lower() in line.lower() for s in specific) for line in relevant) if specific else False
        if not relevant:
            return {'available':False,'kind':kind,'location':', '.join(terms),
                    'source':'Tanzania Meteorological Authority (TMA)', 'source_url':page['url'],
                    'fetched_at':page['fetched_at'],
                    'message':f"Nimefungua chanzo rasmi cha TMA lakini sikuona kipande cha utabiri kinachotaja {', '.join(terms)}. Siwezi kuhitimisha hali ya hewa ya eneo hilo kutokana na taarifa ya mkoa mwingine."
            }
        return {'available':True,'kind':kind,'location':', '.join(terms),
                'coverage':'Wilaya/eneo limetajwa' if district_match else 'Taarifa ya kikanda/mkoa tu; si utabiri mahsusi wa kijiji au shamba',
                'summary':'\n'.join('- '+x for x in relevant),
                'source':'Tanzania Meteorological Authority (TMA)', 'source_url':page['url'],
                'fetched_at':page['fetched_at'], 'forecast_label':coverage}
    except requests.RequestException as exc:
        log.warning('TMA fetch failed: %s', exc)
        return {'available':False,'location':', '.join(terms),
                'message':'Kwa sasa sijaweza kufikia tovuti ya TMA. Tafadhali jaribu tena baadaye; sitabuni utabiri.'}
    except Exception:
        log.exception('Unexpected TMA weather connector error')
        return {'available':False,'location':', '.join(terms),
                'message':'Kumetokea hitilafu wakati wa kusoma taarifa za TMA. Sitatoa utabiri ambao sijauhakiki.'}

def format_weather_context(data):
    if not data.get('available'):
        return ('TAARIFA ZA HALI YA HEWA ZA TMA HAZIJAPATIKANA.\n'
                + data.get('message','Hakuna data iliyothibitishwa.')
                + '\nUsibuni mvua, joto, uwezekano wa mvua, wala ushauri wa kupanda unaotegemea utabiri.')
    return (f"TAARIFA ILIYOPATIKANA KUTOKA TMA\nEneo lililotafutwa: {data['location']}\n"
            f"Aina: {data.get('forecast_label', data.get('kind'))}\nKiwango cha eneo: {data['coverage']}\n"
            f"Maudhui ya bulletin:\n{data['summary']}\nChanzo: {data['source']} ({data['source_url']})\n"
            f"Muda wa kusoma ukurasa: {data['fetched_at']}\n"
            'Usiongeze vipimo vya mvua/joto au hitimisho lisilopo kwenye bulletin. Tofautisha taarifa ya kanda na ya wilaya.')
