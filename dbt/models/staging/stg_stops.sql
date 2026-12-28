-- One row per train stop at one of our stations, with clean types and flags.
-- The delay is the departure delay, or the arrival delay for trains that end here.

with source as (
    select * from read_parquet('{{ var("raw_glob") }}')
),

typed as (
    select
        id                                                         as stop_id,
        eva,
        train_line_ride_id                                         as ride_id,
        nullif(trim(replace(train_type, ' ', '')), '')             as train_type,
        train_number,
        line_number,
        final_destination_station                                  as destination,
        case when departure_planned_time is not null then 'departure' else 'arrival' end as event,
        coalesce(departure_planned_time, arrival_planned_time)     as planned_time,
        coalesce(departure_change_time, arrival_change_time)       as actual_time,
        case when departure_planned_time is not null then departure_is_canceled
             else arrival_is_canceled end                          as is_canceled,
        delay_in_min,
        has_plan_record,
        is_replacement_train,
        is_additional_stop
    from source
)

, labelled as (
    select
        * exclude (line_number),
        -- some operators send only the number ("1", "10"); the train type is the missing prefix
        case
            when regexp_matches(line_number, '^[0-9]+$') then train_type || line_number
            else coalesce(line_number, train_type)
        end                                                        as line
    from typed
)

select
    *,
    case
        when train_type = 'Bus' then 'other'    -- a few carry an S-Bahn line without being flagged as replacement
        when train_type in ('ICE', 'IC', 'EC', 'EN', 'NJ') then 'long distance'
        when regexp_matches(line, '^S[0-9]') or train_type in ('S', 'S3') then 'S-Bahn'
        when train_type in ('RE', 'RB', 'ag', 'ARV', 'RE90', 'DPN', 'UEX', 'AKE') then 'regional'
        else 'other'
    end                                                            as category,
    -- more than 5 minutes early is not a real departure time but a bad record
    case when is_canceled or delay_in_min < -5 then null else delay_in_min end as delay_min,
    cast(planned_time as date)                                     as service_date,
    date_trunc('month', planned_time)::date                        as month,
    extract(hour from planned_time)                                as hour,
    extract(isodow from planned_time)                              as weekday
from labelled
-- change messages whose timetable entry never reached the archive: no planned time, type or delay
where planned_time is not null
qualify row_number() over (partition by stop_id order by actual_time desc nulls last) = 1
