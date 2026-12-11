#!/usr/bin/env python3
"""CFPB weekly spike detection: read-only PostgreSQL -> local CSV.

Adapted from CFPB_Weekly_Anomaly_Detection_Revised(1).ipynb.
No DDL, INSERT, UPDATE, DELETE, or writes to RDS are performed.

Run (on the project EC2, inside its existing .venv):
    python anomaly_detection.py

The password is requested securely at runtime, or can be provided using
CFPB_DB_PASSWORD in a controlled environment. Do not put a password in this file.
"""

from __future__ import annotations

import argparse
import getpass
import os
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg

WINDOW = 8
MIN_HISTORY = 8
Z_THRESHOLD = 3.0
MIN_BASELINE = 5.0
MIN_EXCESS = 10
MAX_SEGMENTS = 30
RANK_LOOKBACK_WEEKS = 52

EXPORT_COLS = [
    "analysis_level", "segment", "company", "product", "week_start",
    "complaint_count", "baseline_count", "baseline_std", "excess_count",
    "anomaly_score", "history_weeks", "is_anomaly",
]


def fetch_frame(conn: psycopg.Connection, query: str, params=None) -> pd.DataFrame:
    """Read SQL query into a DataFrame without requiring SQLAlchemy."""
    with conn.cursor() as cur:
        cur.execute(query, params)
        data = cur.fetchall()
        columns = [col.name for col in cur.description]
    return pd.DataFrame(data, columns=columns)


def prep_counts(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    required_columns = {"week_start", "complaint_count", *keys}
    absent = required_columns - set(frame.columns)
    if absent:
        raise ValueError(f"Missing columns: {sorted(absent)}")
    out = frame[["week_start", *keys, "complaint_count"]].copy()
    out["week_start"] = pd.to_datetime(out["week_start"], errors="raise").dt.normalize()
    out["complaint_count"] = pd.to_numeric(out["complaint_count"], errors="raise")
    if out["week_start"].isna().any() or out["complaint_count"].isna().any():
        raise ValueError("Missing dates or complaint counts")
    if (out["complaint_count"] < 0).any():
        raise ValueError("Negative complaint counts found")
    if out.duplicated(["week_start", *keys]).any():
        raise ValueError("Duplicate week/group keys in prepared data")
    return out


def score_one_series(frame: pd.DataFrame, window: int = WINDOW) -> pd.DataFrame:
    """Notebook's unchanged causal 8-week, upward-only Z-score logic."""
    out = frame.sort_values("week_start").copy()
    count = out["complaint_count"].astype(float)
    history = count.shift(1)
    out["baseline_count"] = history.rolling(window, min_periods=window).mean()
    out["baseline_std"] = history.rolling(window, min_periods=window).std(ddof=1)
    out["excess_count"] = count - out["baseline_count"]
    valid_std = out["baseline_std"].where(out["baseline_std"] > 0)
    out["anomaly_score"] = out["excess_count"] / valid_std
    out["history_weeks"] = history.rolling(window, min_periods=window).count().fillna(0).astype(int)
    out["is_anomaly"] = (
        out["history_weeks"].ge(MIN_HISTORY)
        & out["anomaly_score"].ge(Z_THRESHOLD)
        & out["baseline_count"].ge(MIN_BASELINE)
        & out["excess_count"].ge(MIN_EXCESS)
    )
    return out


def get_complete_weeks(conn, as_of_week: str | None) -> pd.DatetimeIndex:
    # The project's original weekly_calendar has this boolean column; the RDS
    # deployment must expose the same field. Fail visibly if schema differs.
    cal = fetch_frame(conn, """
        SELECT week_start, within_observed_date_bounds
        FROM replay.weekly_calendar
        ORDER BY week_start
    """)
    cal["week_start"] = pd.to_datetime(cal["week_start"], errors="raise").dt.normalize()
    if cal["week_start"].isna().any() or cal["week_start"].duplicated().any():
        raise ValueError("Invalid or duplicate weeks in RDS weekly_calendar")
    valid_flag = cal["within_observed_date_bounds"].astype(str).str.strip().str.lower()
    if not valid_flag.isin(["true", "false"]).all():
        raise ValueError("Unexpected within_observed_date_bounds values in RDS")
    complete = pd.DatetimeIndex(cal.loc[valid_flag.eq("true"), "week_start"].sort_values())
    if as_of_week:
        cutoff = pd.Timestamp(as_of_week).normalize()
        if cutoff.dayofweek != 0:
            raise ValueError("--as-of-week must be a Monday (YYYY-MM-DD)")
        complete = complete[complete <= cutoff]
    if len(complete) < WINDOW + 1:
        raise ValueError("Fewer than 9 complete weeks available")
    if not complete.to_series().diff().dropna().eq(pd.Timedelta(days=7)).all():
        raise ValueError("Non-contiguous complete weeks")
    return complete


def get_overall(conn, weeks: pd.DatetimeIndex) -> pd.DataFrame:
    frame = fetch_frame(conn, """
        SELECT week_start, complaint_count
        FROM replay.weekly_overall
        WHERE week_start BETWEEN %s AND %s
        ORDER BY week_start
    """, (weeks.min().date(), weeks.max().date()))
    frame = prep_counts(frame, [])
    frame = frame.loc[frame["week_start"].isin(weeks)].sort_values("week_start")
    if frame["week_start"].tolist() != weeks.tolist():
        raise ValueError("RDS overall has missing complete weeks")
    return frame


def get_selected_company_product(conn, weeks: pd.DatetimeIndex) -> pd.DataFrame:
    """Perform the notebook's recent-52-week top-30 selection on RDS.

    IS NOT DISTINCT FROM ensures missing company/product values join correctly.
    Only selected histories are sent to EC2 (~15k rows instead of ~730k).
    """
    lookback_start = weeks[-min(RANK_LOOKBACK_WEEKS, len(weeks))].date()
    frame = fetch_frame(conn, """
        WITH top_groups AS (
            SELECT company, product, SUM(complaint_count) AS recent_count
            FROM replay.weekly_company_product
            WHERE week_start BETWEEN %s AND %s
            GROUP BY company, product
            ORDER BY recent_count DESC, company NULLS FIRST, product NULLS FIRST
            LIMIT %s
        )
        SELECT w.week_start, w.company, w.product, w.complaint_count
        FROM replay.weekly_company_product AS w
        JOIN top_groups AS t
          ON w.company IS NOT DISTINCT FROM t.company
         AND w.product IS NOT DISTINCT FROM t.product
        WHERE w.week_start BETWEEN %s AND %s
        ORDER BY w.week_start, w.company, w.product
    """, (lookback_start, weeks.max().date(), MAX_SEGMENTS,
          weeks.min().date(), weeks.max().date()))
    if frame.empty:
        raise ValueError("No company/product data returned from RDS")
    return frame


def score_grouped(frame: pd.DataFrame, weeks: pd.DatetimeIndex) -> pd.DataFrame:
    # Same reindex-and-score behavior as the revised notebook.
    keys = ["company", "product"]
    cleaned = prep_counts(frame, keys)
    cleaned = cleaned.loc[cleaned["week_start"].isin(weeks)].copy()
    for key in keys:
        cleaned[key] = cleaned[key].astype("string").fillna("(missing)")

    outputs = []
    for group_key, part in cleaned.groupby(keys, sort=False, dropna=False):
        first_week = part["week_start"].min()
        active_weeks = weeks[weeks >= first_week]
        part = (part.set_index("week_start")[["complaint_count"]]
                .reindex(active_weeks, fill_value=0).rename_axis("week_start").reset_index())
        for key, value in zip(keys, group_key):
            part[key] = value
        outputs.append(score_one_series(part))
    result = pd.concat(outputs, ignore_index=True)
    result["analysis_level"] = "company_product"
    result["segment"] = result[keys].astype(str).agg(" | ".join, axis=1)
    return result


def make_export(overall_scored: pd.DataFrame,
                company_product_scored: pd.DataFrame) -> pd.DataFrame:
    overall_out = overall_scored.copy()
    overall_out["analysis_level"] = "overall"
    overall_out["company"] = ""
    overall_out["product"] = ""
    overall_out["segment"] = "ALL"
    combined = pd.concat([
        overall_out[EXPORT_COLS],
        company_product_scored[EXPORT_COLS]
    ], ignore_index=True)
    key_cols = ["analysis_level", "segment", "week_start"]
    if combined.duplicated(key_cols).any():
        raise ValueError("Duplicate anomaly score keys")
    combined = combined.sort_values(key_cols).copy()
    combined["week_start"] = pd.to_datetime(combined["week_start"]).dt.strftime("%Y-%m-%d")
    return combined


def main() -> None:
    parser = argparse.ArgumentParser(description="Read CFPB RDS weekly data and export Z-score results")
    parser.add_argument("--output-dir", default="anomaly_outputs",
                        help="Directory for local CSV (default: anomaly_outputs)")
    parser.add_argument("--as-of-week", default=None,
                        help="Optional last complete Monday included (YYYY-MM-DD); for replay testing")
    args = parser.parse_args()

    password = os.environ.get("CFPB_DB_PASSWORD")
    if not password:
        password = getpass.getpass("RDS reader password: ")

    # All work on RDS uses SELECT queries. No schema or data are modified.
    with psycopg.connect(
        host=os.getenv("CFPB_DB_HOST", "cfpb-db.cbkokwqu6bso.us-east-1.rds.amazonaws.com"),
        port=int(os.getenv("CFPB_DB_PORT", "5432")),
        dbname=os.getenv("CFPB_DB_NAME", "cfpb"),
        user=os.getenv("CFPB_DB_USER", "cfpb_reader"),
        password=password,
        sslmode="require",
        connect_timeout=10,
        options="-c default_transaction_read_only=on",
    ) as conn:
        weeks = get_complete_weeks(conn, args.as_of_week)
        overall = get_overall(conn, weeks)
        company_product = get_selected_company_product(conn, weeks)

    print(f"Complete weeks: {len(weeks):,} | {weeks.min().date()} to {weeks.max().date()}")
    overall_scored = score_one_series(overall)
    company_product_scored = score_grouped(company_product, weeks)
    combined = make_export(overall_scored, company_product_scored)

    output_dir = Path(args.output_dir).expanduser()
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "weekly_anomaly_scores.csv"
    # pandas writes unavailable baseline scores as empty CSV fields, not zeros.
    with np.errstate(invalid="ignore"):
        combined.to_csv(output_path, index=False)
    overall_flags = int(overall_scored["is_anomaly"].sum())
    cp_flags = int(company_product_scored["is_anomaly"].sum())
    print(f"Overall: {len(overall_scored):,} weeks, {overall_flags:,} flags")
    print(f"Company/Product: {company_product_scored['segment'].nunique()} segments, "
          f"{len(company_product_scored):,} rows, {cp_flags:,} flags")
    print(f"Saved: {output_path} ({len(combined):,} rows; {overall_flags + cp_flags:,} flags)")
    print("RDS mode: READ ONLY (no results written to the database)")


if __name__ == "__main__":
    main()
