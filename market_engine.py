"""Local crop-market price connector.
Configure MARKET_API_URL only for a data feed you are authorized to use.
Expected JSON: {"prices":[{"crop":"mahindi","market":"Soko X","district":"Kilosa","region":"Morogoro","price":1200,"currency":"TZS","unit":"kg","date":"2026-12-07","source":"..."}]}
"""
import os, logging
from datetime import datetime, timezone
import requests

log = logging.getLogger('ShambaBot.Market')
API_URL = os.getenv('MARKET_API_URL','').strip()
API_KEY = os.getenv('MARKET_API_KEY','').strip()
TIMEOUT = int(os.getenv('MARKET_TIMEOUT_SECONDS','12'))


def _fresh(date_value, max_age_days=14):
    if not date_value: return False
    try:
        dt = datetime.fromisoformat(str(date_value).replace('Z','+00:00'))
        if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc)-dt).days <= max_age_days
    except Exception: return False


def search_market_prices(query, profile=None):
    profile = profile or {}
    crops = profile.get('crops') or ''
    location = ', '.join(str(profile.get(k)) for k in ('district','region') if profile.get(k))
    if not API_URL:
        return {'available':False,'message':'Chanzo/API ya bei za masoko bado haijaunganishwa. Sitabuni bei.','location':location,'crop':crops}
    try:
        headers={'Accept':'application/json'}
        if API_KEY: headers['Authorization']=f'Bearer {API_KEY}'
        r=requests.get(API_URL,params={'q':query,'location':location,'crop':crops},headers=headers,timeout=TIMEOUT)
        r.raise_for_status(); payload=r.json()
        rows=payload.get('prices',[]) if isinstance(payload,dict) else payload
        if isinstance(rows,dict): rows=[rows]
        if not isinstance(rows,list): rows=[]
        # Keep only records with a numeric price, crop, market/location, unit, date and source.
        valid=[]
        for row in rows:
            if not isinstance(row,dict): continue
            try: price=float(row.get('price'))
            except (TypeError,ValueError): continue
            if not all(row.get(k) for k in ('crop','unit','date','source')): continue
            row=dict(row); row['price']=price; row['fresh']=_fresh(row.get('date'))
            valid.append(row)
        return {'available':bool(valid),'prices':valid[:30], 'location':location,
                'message':None if valid else 'Chanzo kimejibu lakini hakikutoa rekodi kamili za bei.'}
    except Exception as exc:
        log.warning('Market price source failed: %s',exc)
        return {'available':False,'message':'Sikuweza kufikia chanzo cha bei kwa sasa. Sitabuni bei.','location':location}


def format_market_context(data):
    if not data.get('available'):
        return f"BEI ZA SOKO HAZIJATHIBITISHWA. {data.get('message','Hakuna data.')} Eneo: {data.get('location') or 'halijulikani'}"
    lines=[]
    for p in data['prices']:
        freshness='TAARIFA MPYA (ndani ya siku 14)' if p['fresh'] else 'TAARIFA YA ZAMANI; usiiwasilishe kama bei ya leo'
        market=p.get('market') or p.get('district') or p.get('region') or 'Soko halijatajwa'
        lines.append(f"{p['crop']} | {market} | {p['price']:,.0f} {p.get('currency','TZS')}/{p['unit']} | tarehe {p['date']} | chanzo {p['source']} | {freshness}")
    return 'BEI ZA MASOKO ZILIZOREJESHWA NA CHANZO:\n'+'\n'.join(lines)+'\nUsibadilishe kipimo, tarehe au eneo; usiite bei ya zamani bei ya leo.'
