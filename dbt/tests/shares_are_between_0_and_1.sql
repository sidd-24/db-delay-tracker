-- Every share in the marts must be a valid proportion.
select * from {{ ref('station_month') }}
where punctual_share not between 0 and 1
   or canceled_share not between 0 and 1
   or late_15_share not between 0 and 1
