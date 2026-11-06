-- A delay of more than 10 hours, or more than 5 minutes early, is a data error that slipped through.
select * from {{ ref('fct_stops') }}
where delay_min > 600 or delay_min < -5
