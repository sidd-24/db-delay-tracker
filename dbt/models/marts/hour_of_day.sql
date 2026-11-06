-- Punctuality by hour of the planned time, weekdays vs weekends, over the last 12 months.

with last_year as (
    select *
    from {{ ref('fct_stops') }}
    where month > (select max(month) from {{ ref('fct_stops') }}) - interval 12 month
)

select
    category,
    case when weekday <= 5 then 'Mon-Fri' else 'Sat-Sun' end    as day_type,
    hour,
    count(*)                                                    as stops,
    avg(is_punctual::int)                                       as punctual_share,
    avg(greatest(delay_min, 0))                                 as avg_delay_min
from last_year
group by all
