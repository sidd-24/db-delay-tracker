-- Once a station is in the archive, every month must be (nearly) complete. A month with
-- fewer than 25 days of data means the collector missed days, and that month's figures
-- would be biased towards whichever days were collected. The first month (station added
-- mid-month) and the latest month (still being collected) are allowed to be partial.
with ranked as (
    select *,
           min(month) over (partition by station) as first_month,
           max(month) over (partition by station) as latest_month
    from {{ ref('coverage') }}
)
select * from ranked
where month > first_month and month < latest_month and days_with_data < 25
