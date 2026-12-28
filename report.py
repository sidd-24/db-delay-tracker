"""
Analysis on top of the dbt marts: charts in docs/, the headline numbers in results/summary.json
and the two tables in README.md.

    python report.py
"""
import json
from pathlib import Path

import duckdb
import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

WAREHOUSE = "data/warehouse.duckdb"
CATEGORIES = ["S-Bahn", "regional", "long distance"]
COLORS = {"S-Bahn": "#16a34a", "regional": "#2563eb", "long distance": "#dc2626"}
FULL_HISTORY = "station in (select station from coverage group by station having min(month) = (select min(month) from coverage))"
SHARES = "avg(is_punctual::int) as punctual_share, avg(is_canceled::int) as canceled_share, avg(is_late_15::int) as late_15_share"
LAST_12_MONTHS = "month > (select max(month) from fct_stops) - interval 12 month"
README_LINES = ["S2", "S1", "RE19", "RE14", "RE10", "IC", "ICE", "NJ"]
CATEGORY_LABELS = {"S-Bahn": "S-Bahn", "regional": "Regional (RE, RB)", "long distance": "Long distance (ICE, IC, NJ)"}


def query(con, sql: str) -> pd.DataFrame:
    return con.execute(sql).df()


def style(ax, ylabel="Punctual (< 6 min late)"):
    ax.set_ylabel(ylabel)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.spines[["top", "right"]].set_visible(False)


def last_12_months(con) -> pd.DataFrame:
    return query(con, f"select station, category, count(*) as stops, {SHARES} from fct_stops where {LAST_12_MONTHS} group by all order by all")


def plot_stations(table: pd.DataFrame, path):
    stations = table.groupby("station")["stops"].sum().sort_values(ascending=False).index
    fig, ax = plt.subplots(figsize=(8, 3.6))
    width = 0.26
    for i, category in enumerate(CATEGORIES):
        part = table[(table.category == category) & (table.stops >= 1000)].set_index("station").reindex(stations)
        bars = ax.bar([x + (i - 1) * width for x in range(len(stations))], part["punctual_share"], width,
                      label=category, color=COLORS[category])
        ax.bar_label(bars, labels=[f"{v:.0%}" if v == v else "" for v in part["punctual_share"]], fontsize=7, padding=2)
    ax.set_xticks(range(len(stations)), stations)
    ax.set_ylim(0, 1.18)
    ax.legend(frameon=False, fontsize=8, ncols=3, loc="upper right")
    ax.set_title("Punctuality by station, last 12 months", fontsize=10)
    style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_trend(con, path) -> pd.DataFrame:
    trend = query(con, f"""
        select month, category, avg(is_punctual::int) as punctual_share
        from fct_stops where {FULL_HISTORY} group by all order by month""")
    fig, ax = plt.subplots(figsize=(8, 3.4))
    for category in CATEGORIES:
        part = trend[trend.category == category]
        ax.plot(part["month"], part["punctual_share"], marker="o", markersize=3, color=COLORS[category], label=category)
    ax.legend(frameon=False, fontsize=8, ncols=3)
    ax.set_title("Monthly punctuality, Nürnberg Hbf, Fürth Hbf and Bamberg", fontsize=10)
    style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return trend


def plot_hours(con, path):
    hours = query(con, "select * from hour_of_day where day_type = 'Mon-Fri' and stops >= 300 order by hour")
    fig, ax = plt.subplots(figsize=(8, 3.2))
    for category in CATEGORIES:
        part = hours[hours.category == category]
        ax.plot(part["hour"], part["punctual_share"], marker="o", markersize=3, color=COLORS[category], label=category)
    ax.set_xlabel("Planned hour (Mon-Fri)")
    ax.set_xticks(range(0, 24, 2))
    ax.legend(frameon=False, fontsize=8, ncols=3)
    ax.set_title("Punctuality through the day, last 12 months", fontsize=10)
    style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def year_on_year(con) -> pd.DataFrame:
    """Last 12 months vs the 12 months before, for the stations with full history."""
    return query(con, f"""
        select category, case when {LAST_12_MONTHS} then 'last 12 months' else 'previous 12 months' end as period,
               avg(is_punctual::int) as punctual_share, avg(is_canceled::int) as canceled_share
        from fct_stops
        where {FULL_HISTORY} and month > (select max(month) from fct_stops) - interval 24 month
        group by all order by category, period""")


def results_block(by_category: pd.DataFrame, period: pd.DataFrame, last_month: pd.Timestamp) -> str:
    """The README's headline table, so each monthly refresh updates it too."""
    first_month, p = last_month - pd.DateOffset(months=11), period.iloc[0]
    first_day, last_day = pd.Timestamp(p.first_day), pd.Timestamp(p.last_day)
    rows = by_category.set_index("category").loc[CATEGORIES]
    return "\n".join([
        f"**Last 12 months** ({first_month:%B %Y} – {last_month:%B %Y}). The data covers {int(p.stops):,} stops from "
        f"{first_day.day} {first_day:%B %Y} to {last_day.day} {last_day:%B %Y} and is refreshed every month. "
        "A stop counts as punctual when it is less than 6 minutes late, which is DB's own definition.",
        "",
        "| | Stops | Punctual | ≥ 15 min late | Cancelled |",
        "|---|---:|---:|---:|---:|",
        *(f"| {CATEGORY_LABELS[c]} | {int(r.stops):,} | **{r.punctual_share:.1%}** | {r.late_15_share:.1%} | {r.canceled_share:.1%} |"
          .replace("%", " %") for c, r in rows.iterrows()),
    ])


def lines_block(lines: pd.DataFrame) -> str:
    rows = lines[lines.line.isin(README_LINES)].sort_values("punctual_share", ascending=False)
    return "\n".join([
        "| Line | Stops | Punctual | ≥ 15 min late |",
        "|---|---:|---:|---:|",
        *(f"| {r.line} | {int(r.stops):,} | {r.punctual_share:.1%} | {r.late_15_share:.1%} |".replace("%", " %")
          for r in rows.itertuples()),
        "",
        f"All {len(lines)} lines with at least 1,000 stops are in [`results/summary.json`](results/summary.json).",
    ])


def replace_block(readme: str, name: str, block: str) -> str:
    """Replaces the text between <!-- name:start --> and <!-- name:end -->."""
    start_marker = f"<!-- {name}:start -->"
    start, end = readme.index(start_marker) + len(start_marker), readme.index(f"<!-- {name}:end -->")
    return f"{readme[:start]}\n{block}\n{readme[end:]}"


def main():
    Path("docs").mkdir(exist_ok=True)
    Path("results").mkdir(exist_ok=True)
    con = duckdb.connect(WAREHOUSE, read_only=True)

    stations = last_12_months(con)
    plot_stations(stations, "docs/stations.png")
    plot_trend(con, "docs/trend.png")
    plot_hours(con, "docs/hours.png")
    yoy = year_on_year(con)
    lines = query(con, "select * from lines order by stops desc")
    by_category = query(con, f"select category, count(*) as stops, {SHARES} from fct_stops where {LAST_12_MONTHS} group by all order by all")
    period = query(con, "select min(service_date) as first_day, max(service_date) as last_day, count(*) as stops from fct_stops")

    summary = {"period": period.astype(str).to_dict("records")[0], "last_12_months_by_category": by_category.to_dict("records"),
               "last_12_months_by_station": stations.to_dict("records"), "year_on_year": yoy.to_dict("records"),
               "lines": lines.to_dict("records")}
    Path("results/summary.json").write_text(json.dumps(summary, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    last_month = pd.Timestamp(query(con, "select max(month) as m from fct_stops").m[0])
    text = Path("README.md").read_text(encoding="utf-8")
    text = replace_block(text, "results", results_block(by_category, period, last_month))
    Path("README.md").write_text(replace_block(text, "lines", lines_block(lines)), encoding="utf-8")
    for name, table in [("by category", by_category), ("by station", stations), ("year on year", yoy)]:
        print(f"\n{name}\n{table.round(3).to_string(index=False)}")


if __name__ == "__main__":
    main()
