"""Resolve the best available farmer location without inventing place names."""
from farmer_engine import get_farmer


def get_farmer_location(phone):
    p = get_farmer(phone) or {}
    gps = p.get('gps') or {}
    return {
        'name': p.get('name'), 'region': p.get('region'), 'district': p.get('district'),
        'ward': p.get('ward'), 'village': p.get('village'), 'gps': gps,
        'has_gps': bool(gps.get('latitude') is not None and gps.get('longitude') is not None),
        'location_text': ', '.join(str(p.get(k)) for k in ('village','ward','district','region') if p.get(k))
    }


def location_context(phone):
    loc = get_farmer_location(phone)
    if not any((loc['region'], loc['district'], loc['has_gps'])):
        return 'Eneo la mkulima halijathibitishwa. Muulize mkoa/wilaya au aombe GPS kwa hiari.'
    out = [f"Eneo lililotolewa na mkulima: {loc['location_text'] or 'halijatajwa'}"]
    if loc['has_gps']:
        out.append(f"GPS iliyoshirikiwa kwa hiari: lat={loc['gps']['latitude']}, lon={loc['gps']['longitude']}")
    out.append('Usihitimishe kuwa GPS iko shambani ikiwa mkulima hajathibitisha kuwa ni location ya shamba.')
    return '\n'.join(out)
