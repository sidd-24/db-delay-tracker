-- Timetabled passenger train stops: the basis of every punctuality figure.
-- Replacement buses, unplanned extra trains and other services are left out, as in DB's own statistics.

select
    s.stop_id,
    s.eva,
    st.station,
    s.ride_id,
    s.category,
    s.train_type,
    s.train_number,
    s.line,
    s.destination,
    s.event,
    s.planned_time,
    s.actual_time,
    s.service_date,
    s.month,
    s.hour,
    s.weekday,
    s.is_canceled,
    s.delay_min,
    -- DB counts a stop as punctual when it is less than 6 minutes late
    case when not s.is_canceled and s.delay_min is not null then s.delay_min < 6 end  as is_punctual,
    case when not s.is_canceled and s.delay_min is not null then s.delay_min >= 15 end as is_late_15
from {{ ref('stg_stops') }} as s
join {{ ref('stations') }} as st using (eva)
where s.has_plan_record
  and not s.is_replacement_train
  and s.category <> 'other'
