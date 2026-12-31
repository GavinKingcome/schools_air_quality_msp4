#!/bin/bash
# Bring the readings up to date after the Mac has been asleep or switched off.
#
#   bash catch_up.sh            the last 7 days
#   bash catch_up.sh 720        the last 720 hours (30 days)
#   bash catch_up.sh 168 sync   also look for new or closed sensors first
#
# Safe to run at any time, and more than once: each sensor and hour has
# only one record, so nothing is stored twice.

HOURS="${1:-168}"      # hours to look back; 168 = 7 days
SYNC="${2:-}"

case "$HOURS" in
    *[!0-9]*) echo "The first value should be a number of hours, for example: bash catch_up.sh 168"; exit 1 ;;
esac

# Work from the folder this script is in, using the project's own Python
cd "$(dirname "$0")" || exit 1
PYTHON="venv/bin/python"

echo "1. Is the database running?"
if ! nc -z localhost 5432 2>/dev/null; then
    echo "   No, so starting it..."
    brew services restart postgresql@17
    for _ in $(seq 30); do                 # wait up to 30 seconds
        nc -z localhost 5432 2>/dev/null && break
        sleep 1
    done
    sleep 3                                # a moment to finish starting up
fi
if ! nc -z localhost 5432 2>/dev/null; then
    echo "   The database didn't start. To see why, run:"
    echo '   tail -20 $(brew --prefix)/var/log/postgresql@17.log'
    exit 1
fi
echo "   Yes"

if [ "$SYNC" = "sync" ]; then
    echo; echo "Extra: looking for new or closed sensors"
    "$PYTHON" manage.py sync_laqn_sensors    || exit 1
    "$PYTHON" manage.py sync_breathe_sensors || exit 1
    "$PYTHON" manage.py set_sensor_laei      || exit 1
fi

echo; echo "2. Fetching the last $HOURS hours (look for '0 errors' on each network)"
"$PYTHON" manage.py fetch_all_readings --hours="$HOURS" || exit 1

echo; echo "3. Updating each school's sensor list"
"$PYTHON" manage.py assign_sensors > /tmp/catch_up_assign.log 2>&1 || {
    echo "   Something went wrong:"; tail -5 /tmp/catch_up_assign.log; exit 1; }
echo "   Done (details in /tmp/catch_up_assign.log)"

echo; echo "4. Readings per day (the days should look similar; today is still filling up)"
"$PYTHON" manage.py shell -c "
from collections import Counter
from datetime import timedelta
from django.db.models import F, Max
from django.utils import timezone
from air_quality.models import Reading, Sensor
now = timezone.now()
first = (now - timedelta(hours=$HOURS)).date()
stamps = Reading.objects.filter(timestamp__date__gte=first).values_list('timestamp', flat=True)
days = Counter(t.date() for t in stamps)
day = first
while day <= now.date():
    print('  ', day, days[day])
    day += timedelta(days=1)
print()
print('Active sensors with nothing in the last 48 hours:')
sensors = Sensor.objects.filter(is_active=True).annotate(last=Max('readings__timestamp')).order_by(F('last').asc(nulls_first=True))
for s in sensors:
    if s.last is None or s.last < now - timedelta(hours=48):
        print('  ', s.site_code, s.name, '- last reading', s.last.date() if s.last else 'never')
"
