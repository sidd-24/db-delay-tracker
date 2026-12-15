# Deutsche Bahn Delay Tracker

![tests](https://github.com/sidd-24/db-delay-tracker/actions/workflows/tests.yml/badge.svg)

A data pipeline that tracks train punctuality on the Nürnberg – Fürth – Erlangen – Bamberg corridor. It uses real stop-level data from Deutsche Bahn for four stations, from July 2024 onwards, and refreshes itself every month.

```mermaid
flowchart LR
    A[DB archive<br/>monthly parquet, all of Germany] -->|DuckDB, only our stations| B[data/raw<br/>one file per month]
    B --> C[dbt staging<br/>types, flags, clean labels]
    C --> D[dbt marts<br/>punctuality by station, month,<br/>hour and line]
    D --> E[report.py<br/>charts + summary]
    F[GitHub Actions<br/>monthly] -.-> A
```

## Results

<!-- results:start -->
**Last 12 months** (December 2025 – November 2026). The data covers 1,628,661 stops from 1 July 2024 to 30 November 2026 and is refreshed every month. A stop counts as punctual when it is less than 6 minutes late, which is DB's own definition.

| | Stops | Punctual | ≥ 15 min late | Cancelled |
|---|---:|---:|---:|---:|
| S-Bahn | 247,689 | **93.3 %** | 1.5 % | 1.3 % |
| Regional (RE, RB) | 361,947 | **84.1 %** | 4.5 % | 1.6 % |
| Long distance (ICE, IC, NJ) | 81,809 | **59.9 %** | 24.3 % | 4.1 % |
<!-- results:end -->

*The table above and the charts are refreshed every month. The notes below describe November 2025 – October 2026.*

![Punctuality by station](docs/stations.png)

- **Long-distance trains are late at 4 in 10 stops**, and a quarter of their stops are 15 minutes or more late. Night trains (NJ) are punctual at only 30 % of stops.
- **Regional trains are least punctual at Nürnberg Hbf** (79 %, against 88 % at Erlangen and Bamberg). Many regional lines end at Nürnberg after a long run, so they arrive with the delay they collected on the way.
- **The S-Bahn is equally punctual at all four stations** (93 %).

![Punctuality through the day](docs/hours.png)

- **Long-distance delays build up during the day.** On weekdays, 89 % of long-distance stops at 6 am are punctual, 54 % at noon and 41 % at 11 pm. Regional and S-Bahn trains stay roughly level.

![Monthly trend](docs/trend.png)

- **No improvement over time.** Comparing the last 12 months with the 12 before (only the three stations with full history):
  - **S-Bahn** punctuality rose from 91.2 % to 93.3 %.
  - **Regional** punctuality slipped from 84.0 % to 83.2 %, but cancellations fell from 2.6 % to 1.6 %.
  - **Long distance** punctuality fell from 62.1 % to 59.0 %.
- **Summer and autumn are the weakest months** in both years, which matches the construction season.

| Line | Stops | Punctual | ≥ 15 min late |
|---|---:|---:|---:|
| S2 | 41,582 | 96.5 % | 0.8 % |
| S1 | 124,564 | 92.9 % | 1.7 % |
| RE19 | 32,087 | 90.5 % | 2.4 % |
| RE14 | 51,415 | 85.3 % | 3.5 % |
| RE10 | 28,038 | 76.7 % | 5.8 % |
| IC | 7,660 | 66.4 % | 17.8 % |
| ICE | 73,032 | 59.7 % | 24.0 % |
| NJ | 2,745 | 30.4 % | 60.7 % |

All 39 lines with at least 1,000 stops are in [`results/summary.json`](results/summary.json).

## Pipeline

**Extract** ([`ingest.py`](ingest.py)).
- The source is the [public Deutsche Bahn archive](https://huggingface.co/datasets/piebro/deutsche-bahn-data) (CC BY 4.0). Each month is one parquet file with every station in Germany: about 15 million stops and 360 MB.
- DuckDB reads the remote file directly and filters to our four stations. It downloads only what it needs, so each month takes seconds.
- One local parquet file is written per month. New months are added, and the newest month is fetched again, because the archive keeps adding to it.

**Transform** ([`dbt/`](dbt)), with dbt on DuckDB:
- `stg_stops`: types, train category, a single "delay at this station" (departure delay, or arrival delay for trains ending here), and deduplication to the latest update per stop.
- `fct_stops`: timetabled passenger stops only, with punctuality flags.
- Marts: `station_month`, `hour_of_day`, `lines` and `coverage`.

**Data tests** (13, run on every build): unique and not-null keys, accepted values, the station relationship, plus four custom checks:
- shares between 0 and 1;
- no implausible delays;
- every line label has its prefix;
- no gaps in the archive's coverage.

**Schedule.** A [GitHub Actions workflow](.github/workflows/refresh.yml) runs on the 5th of each month. It loads the new month, rebuilds the models, regenerates the charts and commits them.

## Data quality issues found

The tests and the exploration found problems that would have skewed the numbers if left in:

| Issue | Handling |
|---|---|
| Erlangen only appears in the archive from November 2025; the others from July 2024 | `coverage` model; stations are compared on the last 12 months only, and the trend uses the three stations with full history |
| 5,829 change messages for trains whose timetable entry is missing: no planned time, train type or delay | dropped in staging; a not-null test guards it |
| Some operators send line "1" or "10" instead of "S1" or "RE10", which split one line into two | prefix restored from the train type; a test fails if a bare number appears |
| Cancelled stops carry a delay of 0 | delay set to empty, so cancellations don't count as punctual |
| 464 delays of more than 5 minutes early, which are impossible | treated as bad records |
| 10,353 replacement services, mostly buses | excluded, as in DB's own statistics |

## Running it

```bash
python -m venv .venv
.venv\Scripts\activate             # source .venv/bin/activate on Mac/Linux
pip install -r requirements.txt

python ingest.py                                       # every month since July 2024; waits if Hugging Face rate-limits
dbt build --project-dir dbt --profiles-dir dbt         # models + 13 data tests
python report.py                                       # charts and results/summary.json
pytest                                                 # 13 tests, no download needed
```

The tests run the real dbt project twice:
- on hand-made edge cases (duplicates, cancellations, bare line numbers, replacement buses, bad delays), checking the output row by row;
- on a two-day sample of real data in `tests/fixtures/`.

To track other stations, add them to [`dbt/seeds/stations.csv`](dbt/seeds/stations.csv) with their EVA number and run `ingest.py` again.

## Project structure

```
ingest.py               extract: remote parquet -> data/raw, via DuckDB
dbt/
  seeds/stations.csv    the stations to track
  models/staging/       stg_stops
  models/marts/         fct_stops, station_month, hour_of_day, lines, coverage
  tests/                custom data tests
report.py               charts and summary from the marts
results/summary.json    headline numbers
docs/                   charts
tests/                  extract tests, dbt on edge cases and a real sample
.github/workflows/      tests on every push, monthly refresh
```

## Limitations

- **Delay is measured per stop at our four stations, not per journey.** A train that is late at Nürnberg counts there, even if it catches up later.
- **The archive is collected by a third party from DB's timetable API.** Coverage is checked, but individual missed updates can't be detected.
- **Different from DB's published figures.** DB publishes punctuality for its whole network, and its exact method isn't public, so the numbers here aren't directly comparable.
