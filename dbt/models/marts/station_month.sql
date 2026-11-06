-- Monthly punctuality per station and train category.

select
    station,
    month,
    category,
    count(*)                                                    as stops,
    avg(is_canceled::int)                                       as canceled_share,
    avg(is_punctual::int)                                       as punctual_share,
    avg(is_late_15::int)                                        as late_15_share,
    avg(greatest(delay_min, 0))                                 as avg_delay_min,
    quantile_cont(greatest(delay_min, 0), 0.9)                  as p90_delay_min
from {{ ref('fct_stops') }}
group by all
