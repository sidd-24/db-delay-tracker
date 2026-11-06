"""
Extract: copies the train stops of our stations from the public Deutsche Bahn archive
(monthly parquet files with every station in Germany) into one local parquet file per month.

DuckDB reads the remote files directly and only downloads the parts it needs, so a month
(about 15 million stops, 360 MB) takes a few seconds instead of a full download.

    python ingest.py                     # all months not yet downloaded, plus the latest one again
    python ingest.py --months 2026-09 2026-10
"""
import argparse
import csv
import json
import urllib.request
from pathlib import Path

import duckdb

DATASET = "https://huggingface.co/datasets/piebro/deutsche-bahn-data"
LISTING = "https://huggingface.co/api/datasets/piebro/deutsche-bahn-data/tree/main/monthly_processed_data"
RAW = Path("data/raw")
STATIONS = Path("dbt/seeds/stations.csv")


def available_months() -> list[str]:
    with urllib.request.urlopen(LISTING) as response:
        files = [entry["path"] for entry in json.load(response)]
    return sorted(Path(f).stem.removeprefix("data-") for f in files if f.endswith(".parquet"))


def station_ids() -> list[str]:
    with STATIONS.open(encoding="utf-8") as f:
        return [row["eva"] for row in csv.DictReader(f)]


def extract_sql(month: str, stations: list[str], target: Path) -> str:
    url = f"{DATASET}/resolve/main/monthly_processed_data/data-{month}.parquet"
    ids = ", ".join(f"'{s}'" for s in stations)
    return f"COPY (SELECT * FROM read_parquet('{url}') WHERE eva IN ({ids})) TO '{target.as_posix()}' (FORMAT parquet)"


def months_to_fetch(available: list[str], present: set[str], requested: list[str] | None) -> list[str]:
    """Missing months, plus the newest one again, since the archive keeps adding to it."""
    if requested:
        return [m for m in requested if m in available]
    missing = [m for m in available if m not in present]
    return sorted(set(missing) | {available[-1]}) if available else []


def main(requested: list[str] | None = None) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    present = {p.stem.removeprefix("stops-") for p in RAW.glob("stops-*.parquet")}
    stations = station_ids()
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; SET enable_progress_bar = false")
    for month in months_to_fetch(available_months(), present, requested):
        target = RAW / f"stops-{month}.parquet"
        con.execute(extract_sql(month, stations, target))
        rows = con.execute(f"SELECT count(*) FROM '{target.as_posix()}'").fetchone()[0]
        print(f"{month}: {rows:,} stops")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--months", nargs="*")
    main(parser.parse_args().months)
