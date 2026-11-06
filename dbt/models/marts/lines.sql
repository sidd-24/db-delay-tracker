-- Punctuality per line over the last 12 months, for lines with enough stops to compare.

with last_year as (
    select *
    from {{ ref('fct_stops') }}
    where month > (select max(month) from {{ ref('fct_stops') }}) - interval 12 month
)

select
    line,
    category,
    count(*)                                                    as stops,
    count(distinct station)                                     as stations,
    avg(is_canceled::int)                                       as canceled_share,
    avg(is_punctual::int)                                       as punctual_share,
    avg(is_late_15::int)                                        as late_15_share,
    avg(greatest(delay_min, 0))                                 as avg_delay_min
from last_year
group by all
having count(*) >= 1000
