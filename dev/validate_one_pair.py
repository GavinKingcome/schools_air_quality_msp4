import pandas as pd
from air_quality.models import Reading, Sensor

rows = Reading.objects.filter(timestamp__date__gte='2026-11-01', no2__isnull=False).values_list('sensor__site_code', 'timestamp', 'no2')
df = pd.DataFrame(list(rows), columns=['site_code', 'hour', 'no2'])
hourly = df.groupby(['hour', 'site_code'])['no2'].mean().unstack().asfreq('h')

school = Sensor.objects.get(site_code='LB4')      # the pretend school
helper = Sensor.objects.get(site_code='BL0068')   # the sensor we estimate from
roadside = Sensor.objects.get(site_code='SK5')    # the comparison to LB4

laei_school = school.laei_no2_2022        # its own 20 m square, like a real school
laei_helper = helper.laei_no2_2022_area   # the 100 m median, as it's a background sensor
laei_roadside = roadside.laei_no2_2022    # SK5: its own square, as it's roadside

estimate = hourly['BL0068'] * laei_school / laei_helper
estimate_sk5 = hourly['SK5'] * laei_school / laei_roadside
error = estimate - hourly['LB4']  

def report(name, guess):
    miss = guess - hourly['LB4']
    print(f'{name:22} average error {miss.mean():6.1f}   typical miss {miss.abs().mean():5.1f}')

print()
report('Our estimate', estimate)
report('BL0068, not adjusted', hourly['BL0068'])
report('LAEI only', laei_school)
report('Perfect average', hourly['LB4'].mean())
report('From SK5', estimate_sk5)

# above 0 means we guessed too high
print(f'BL0068 {laei_helper}, LB4 {laei_school}')
print('Hours compared:', error.count())
print('LB4 really measured, on average:', round(hourly['LB4'].mean(), 1))
print('Average error:', round(error.mean(), 1))
print('Typical miss, either way:', round(error.abs().mean(), 1))