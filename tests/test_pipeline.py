import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pandas as pd
import pytest

import ingest
import report

ROOT = Path(__file__).resolve().parent.parent
DBT = shutil.which("dbt", path=str(Path(sys.executable).parent)) or "dbt"


def dbt_build(raw_glob: str, warehouse: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "WAREHOUSE": str(warehouse)}
    return subprocess.run(
        [DBT, "build", "--project-dir", "dbt", "--profiles-dir", "dbt", "--vars", f"{{raw_glob: '{raw_glob}'}}"],
        cwd=ROOT, env=env, capture_output=True, text=True)


# ─── Extract ───────────────────────────────────────────────────────────────────

def test_months_to_fetch_takes_missing_months_and_refreshes_the_newest():
    available = ["2026-08", "2026-09", "2026-10"]
    assert ingest.months_to_fetch(available, {"2026-08", "2026-09", "2026-10"}, None) == ["2026-10"]
    # 2026-09 was the newest month last time, so it may have been incomplete then
    assert ingest.months_to_fetch(available, {"2026-08", "2026-09"}, None) == ["2026-09", "2026-10"]
    assert ingest.months_to_fetch(available, set(), None) == available
    assert ingest.months_to_fetch(available, set(), ["2026-09", "2030-01"]) == ["2026-09"]


def test_extract_sql_filters_on_station_ids():
    sql = ingest.extract_sql("2026-10", ["08000284", "08001844"], Path("data/raw/stops-2026-10.parquet"))
    assert "data-2026-10.parquet" in sql and "eva IN ('08000284', '08001844')" in sql
    assert "TO 'data/raw/stops-2026-10.parquet'" in sql


def test_station_list_comes_from_the_dbt_seed():
    assert ingest.station_ids() == ["08000284", "08000114", "08001844", "08000025"]


class FakeConnection:
    """Fails each call with the next queued error; succeeds once the queue is empty."""
    def __init__(self, target: Path, errors: list[Exception]):
        self.target, self.errors, self.calls = target, errors, 0

    def execute(self, sql: str):
        self.calls += 1
        self.target.write_text("partial")
        if self.errors:
            raise self.errors.pop(0)


def test_fetch_month_waits_out_the_rate_limit_and_retries(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(ingest.time, "sleep", waits.append)
    con = FakeConnection(tmp_path / "stops-2026-11.parquet", [duckdb.HTTPException("HTTP GET error (HTTP 429)")])
    ingest.fetch_month(con, "2026-11", ["08000284"], con.target)
    assert con.calls == 2 and waits == [ingest.RATE_LIMIT_WAIT]


def test_fetch_month_fails_on_other_errors_without_leaving_a_partial_file(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest.time, "sleep", lambda s: pytest.fail("should not wait"))
    con = FakeConnection(tmp_path / "stops-2026-11.parquet", [duckdb.IOException("HTTP 404")])
    with pytest.raises(duckdb.IOException):
        ingest.fetch_month(con, "2026-11", ["08000284"], con.target)
    assert not con.target.exists()


def test_readme_results_table_is_replaced_between_the_markers():
    by_category = pd.DataFrame({"category": ["long distance", "S-Bahn", "regional"], "stops": [100, 2000, 300],
                                "punctual_share": [0.5, 0.933, 0.8], "late_15_share": [0.25, 0.014, 0.05],
                                "canceled_share": [0.04, 0.012, 0.015]})
    period = pd.DataFrame({"first_day": ["2024-07-01"], "last_day": ["2026-11-30"], "stops": [2400]})
    block = report.results_block(by_category, period, pd.Timestamp("2026-11-01"))
    readme = "intro\n<!-- results:start -->\nold table\n<!-- results:end -->\nnotes"
    updated = report.replace_block(readme, "results", block)
    assert "old table" not in updated and updated.startswith("intro\n") and updated.endswith("notes")
    assert "(December 2025 – November 2026)" in block and "2,400 stops from 1 July 2024 to 30 November 2026" in block
    assert block.splitlines()[-3:] == ["| S-Bahn | 2,000 | **93.3 %** | 1.4 % | 1.2 % |",
                                       "| Regional (RE, RB) | 300 | **80.0 %** | 5.0 % | 1.5 % |",
                                       "| Long distance (ICE, IC, NJ) | 100 | **50.0 %** | 25.0 % | 4.0 % |"]


def test_readme_line_table_is_sorted_and_leaves_out_lines_that_no_longer_run():
    lines = pd.DataFrame({"line": ["ICE", "S2", "RB99"], "stops": [73000, 41000, 1200],
                          "punctual_share": [0.6, 0.96, 0.9], "late_15_share": [0.24, 0.01, 0.02]})
    block = report.lines_block(lines).splitlines()
    assert block[2:4] == ["| S2 | 41,000 | 96.0 % | 1.0 % |", "| ICE | 73,000 | 60.0 % | 24.0 % |"]
    assert "All 3 lines" in block[-1] and "RB99" not in "".join(block)


# ─── Transform: the dbt models on edge cases ───────────────────────────────────

EDGE_CASES = """
SELECT * FROM (VALUES
  -- id, train, line, dep planned, dep actual, arr planned, arr actual, dep canceled, delay, planned?, replacement?
  ('a', 'S',   '1',    TIMESTAMP '2026-10-01 10:00', TIMESTAMP '2026-10-01 10:02', NULL, NULL, false, 2,   true,  false),
  ('a', 'S',   '1',    TIMESTAMP '2026-10-01 10:00', TIMESTAMP '2026-10-01 10:03', NULL, NULL, false, 3,   true,  false),
  ('b', 'RE',  'RE10', TIMESTAMP '2026-10-01 11:00', TIMESTAMP '2026-10-01 11:00', NULL, NULL, true,  0,   true,  false),
  ('c', 'ICE', NULL,   TIMESTAMP '2026-10-01 12:00', TIMESTAMP '2026-10-01 12:20', NULL, NULL, false, 20,  true,  false),
  ('d', 'RB',  'RB11', TIMESTAMP '2026-10-01 13:00', TIMESTAMP '2026-10-01 12:40', NULL, NULL, false, -20, true,  false),
  ('e', 'Bus', 'RE10', TIMESTAMP '2026-10-01 14:00', TIMESTAMP '2026-10-01 14:30', NULL, NULL, false, 30,  false, true),
  ('f', NULL,  '4',    NULL, TIMESTAMP '2026-10-01 15:00', NULL, NULL, false, NULL, false, false),
  ('h', 'Bus', 'S1',   TIMESTAMP '2026-10-01 17:00', TIMESTAMP '2026-10-01 17:30', NULL, NULL, false, 30,  true,  false),
  ('g', 'RE',  '14',   NULL, NULL, TIMESTAMP '2026-10-01 16:00', TIMESTAMP '2026-10-01 16:07', false, 7, true, false)
) AS t(id, train_type, line_number, departure_planned_time, departure_change_time, arrival_planned_time,
       arrival_change_time, departure_is_canceled, delay_in_min, has_plan_record, is_replacement_train)
"""


@pytest.fixture(scope="module")
def edge_case_warehouse(tmp_path_factory):
    folder = tmp_path_factory.mktemp("edge")
    raw = folder / "stops-edge.parquet"
    duckdb.execute(f"""
        COPY (SELECT id, '08000284' AS eva, 'ride-' || id AS train_line_ride_id, train_type, '123' AS train_number,
                     line_number, 'Somewhere' AS final_destination_station, delay_in_min::INTEGER AS delay_in_min,
                     departure_planned_time, departure_change_time, arrival_planned_time, arrival_change_time,
                     departure_is_canceled, false AS arrival_is_canceled, has_plan_record, is_replacement_train,
                     false AS is_additional_stop
              FROM ({EDGE_CASES})) TO '{raw.as_posix()}' (FORMAT parquet)""")
    warehouse = folder / "warehouse.duckdb"
    result = dbt_build(raw.as_posix(), warehouse)
    assert result.returncode == 0, result.stdout[-3000:]
    con = duckdb.connect(str(warehouse), read_only=True)
    yield {row[0]: row for row in con.execute(
        "SELECT stop_id, line, category, event, delay_min, is_canceled, is_punctual, is_late_15 FROM fct_stops").fetchall()}
    con.close()


def test_duplicate_stops_keep_the_latest_update(edge_case_warehouse):
    assert edge_case_warehouse["a"][4] == 3


def test_line_numbers_get_their_prefix(edge_case_warehouse):
    assert edge_case_warehouse["a"][1:3] == ("S1", "S-Bahn")
    assert edge_case_warehouse["g"][1] == "RE14" and edge_case_warehouse["c"][1:3] == ("ICE", "long distance")


def test_cancelled_stops_have_no_delay_or_punctuality(edge_case_warehouse):
    assert edge_case_warehouse["b"][4:7] == (None, True, None)


def test_punctuality_flags(edge_case_warehouse):
    assert edge_case_warehouse["a"][6:8] == (True, False)
    assert edge_case_warehouse["c"][6:8] == (False, True)            # 20 min late
    assert edge_case_warehouse["g"][3:7] == ("arrival", 7, False, False)


def test_implausible_early_delays_are_dropped(edge_case_warehouse):
    assert edge_case_warehouse["d"][4] is None and edge_case_warehouse["d"][6] is None


def test_replacement_buses_and_unplanned_records_are_excluded(edge_case_warehouse):
    assert not {"e", "f", "h"} & set(edge_case_warehouse)       # "h" is a bus not flagged as replacement


def test_full_pipeline_and_data_tests_pass_on_real_sample(tmp_path):
    result = dbt_build("tests/fixtures/*.parquet", tmp_path / "warehouse.duckdb")
    assert result.returncode == 0, result.stdout[-3000:]
    con = duckdb.connect(str(tmp_path / "warehouse.duckdb"), read_only=True)
    assert con.execute("SELECT count(*) FROM fct_stops").fetchone()[0] > 4000
    assert con.execute("SELECT count(DISTINCT station) FROM station_month").fetchone()[0] == 4
