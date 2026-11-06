-- Line labels like "1" or "10" are missing their prefix (S1, RE10) and would split one line in two.
select * from {{ ref('fct_stops') }}
where regexp_matches(line, '^[0-9]+$')
