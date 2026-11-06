-- Which months the archive covers per station, and how completely. Stations added to the
-- archive later (Erlangen, from November 2025) must not be compared on the full period.

with daily as (
    select station, service_date, month, count(*) as stops
    from {{ ref('fct_stops') }}
    group by all
)

select
    station,
    month,
    count(*)                                                    as days_with_data,
    day(last_day(month))                                        as days_in_month,
    sum(stops)                                                  as stops,
    min(stops)                                                  as fewest_stops_in_a_day
from daily
group by all
