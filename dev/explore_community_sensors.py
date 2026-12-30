"""
One-off check (30 Dec 2026): which of Imperial's Breathe London Communities
sensors are near our schools, and would they help? Asks the API for its
list of sensors only; saves nothing.

Needs BREATHE_COMMUNITIES_API_KEY in .env.
Run: python manage.py shell < dev/explore_community_sensors.py
"""
import math
from collections import Counter
from datetime import datetime, timedelta, timezone

import requests
from decouple import config

from air_quality.models import Sensor
from schools.models import School

URL = 'https://api.breathelondon-communities.org/api/ListSensors'
AT_SCHOOL_M = 150     # the app's limit for a school's own sensor
NEAR_M = 1000         # an urban background sensor this close gives Medium confidence
MAX_M = 2000          # the app's limit for a school's sensor list
NOW = datetime.now(timezone.utc)


def metres(lat1, lon1, lat2, lon2):
    """Distance between two points on the earth's surface, in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(a))


def flatten(data):
    """The sensors as one flat list, even if the API nests a list in a list."""
    if isinstance(data, dict):
        return [data]
    return [sensor for item in data for sensor in flatten(item)]


def when(text):
    """'2022-04-11T11:00:00.000Z' -> a date and time, or None."""
    try:
        d = datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def get_sensors():
    # The key is part of the web address, so never print the error itself
    try:
        reply = requests.get(URL, params={'key': config('BREATHE_COMMUNITIES_API_KEY')}, timeout=60)
    except requests.RequestException as e:
        print('Could not reach the API:', type(e).__name__)
        return []
    if not reply.ok:
        print('The API answered with an error, status', reply.status_code)
        return []
    try:
        return flatten(reply.json())
    except ValueError:
        print('The API did not send back a list of sensors')
        return []


schools = [(s.name, float(s.latitude), float(s.longitude)) for s in School.objects.all()]
sensors = get_sensors()
print(f'\n{len(sensors)} sensors on the list, for all of London')
if sensors:
    for field in ('SiteClassification', 'SiteActive', 'Enabled', 'OverallStatus', 'Indoor'):
        print(f'  {field}:', dict(Counter(str(s.get(field)) for s in sensors).most_common(8)))

# Keep the ones within 2 km of a school that haven't ended and have been heard from this week
near, ended, silent, no_place = [], 0, 0, 0
for s in sensors:
    try:
        lat, lon = float(s['Latitude']), float(s['Longitude'])
    except (KeyError, TypeError, ValueError):
        no_place += 1
        continue
    distance, school = min((metres(lat, lon, la, lo), name) for name, la, lo in schools)
    if distance > MAX_M:
        continue
    end, last, start = (when(s.get(k)) for k in ('EndDate', 'LastCommunication', 'StartDate'))
    if end and end < NOW:
        ended += 1
        continue
    if last is None or NOW - last > timedelta(days=7):
        silent += 1
        continue
    kind = str(s.get('SiteClassification') or 'not given')
    near.append({'code': s.get('SiteCode'), 'name': str(s.get('SiteName') or ''), 'kind': kind,
                 'background': kind.lower() == 'urban background', 'lat': lat, 'lon': lon,
                 'distance': distance, 'school': school, 'start': start,
                 'year_old': bool(start and NOW - start >= timedelta(days=365))})

print(f'\nWithin 2 km of a school: {len(near)} working '
      f'(left out: {ended} ended, {silent} not heard from in 7 days)')
if no_place:
    print(f'  {no_place} sensors anywhere in London have no position')
print('  By type:', dict(Counter(n['kind'] for n in near)))
print('  Running for a year or more:', sum(n['year_old'] for n in near))

print(f'\nWithin {AT_SCHOOL_M} m of a school:')
for n in sorted(near, key=lambda n: n['distance']):
    if n['distance'] <= AT_SCHOOL_M:
        started = n['start'].strftime('%b %Y') if n['start'] else 'unknown'
        print(f"  {n['distance']:4.0f} m  {n['school'][:38]:38} {n['code']}  {n['kind']}, since {started}")

# Would they help? Compare with the sensors the app already has
have = [(s.latitude, s.longitude) for s in
        Sensor.objects.filter(is_active=True, site_type='urban_background')]
extra = [(n['lat'], n['lon']) for n in near if n['background']]


def covered(points, limit):
    """How many schools have at least one of these sensors within the limit."""
    return sum(any(metres(la, lo, a, b) <= limit for a, b in points) for _, la, lo in schools)


print(f'\nSchools with an urban background sensor nearby, out of {len(schools)}:')
print('                  now   with community sensors')
for label, limit in (('within 150 m', AT_SCHOOL_M), ('within 1 km', NEAR_M), ('within 2 km', MAX_M)):
    print(f'  {label:13} {covered(have, limit):6} {covered(have + extra, limit):10}')
