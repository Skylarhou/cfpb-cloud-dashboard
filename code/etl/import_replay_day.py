from pathlib import Path
from datetime import date, timedelta
import argparse
import hashlib
import json
import getpass
import pandas as pd
import psycopg
from psycopg import sql

root = Path.home() / "cfpb-etl/data/replay"
counts = [
    "complaint_count", "timely_yes_count", "timely_no_count",
    "timely_unknown_count", "date_order_flag_count",
]
groups = {
    "weekly_overall": [],
    "weekly_company_product": ["company", "product"],
    "weekly_state_product": ["state", "product"],
    "weekly_product_issue": ["product", "issue"],
}

def native(value):
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if hasattr(value, "item"):
        return value.item()
    return value

def load_day(day, digest, row_count):
    label = day.isoformat()
    raw = root / f"raw/date={label}/complaints.csv"
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == digest, (
        f"Source file changed: {label}"
    )
    frame = pd.read_parquet(
        root / f"prepared/date={label}/cleaned_daily.parquet"
    )
    assert len(frame) == row_count, f"Row count mismatch: {label}"
    assert pd.to_datetime(frame["date_received"]).eq(
        pd.Timestamp(day)
    ).all(), f"Wrong received date: {label}"
    assert frame["complaint_id"].notna().all()
    assert not frame["complaint_id"].duplicated().any()
    assert frame["complaint_id"].str.strip().ne("").all()
    expected_week = pd.Timestamp(day - timedelta(days=day.weekday()))
    assert pd.to_datetime(frame["week_start"]).eq(expected_week).all()
    assert frame["complaint_count"].eq(1).all()
    assert (
        frame["timely_yes_count"] + frame["timely_no_count"]
        + frame["timely_unknown_count"]
    ).eq(1).all()
    return frame

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    args = parser.parse_args()
    day = date.fromisoformat(args.date)
    assert args.date == day.isoformat()
    assert date(2026, 10, 12) <= day <= date(2026, 10, 23)
    week = day - timedelta(days=day.weekday())
    folder = root / f"prepared/date={args.date}"
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["batch_date"] == args.date
    source_key = f"raw/daily/date={args.date}/complaints.csv"
    assert manifest["source_key"] == source_key
    for name, expected in manifest["output_sha256"].items():
        assert name in {
            "cleaned_daily.parquet",
            *(f"{table}.parquet" for table in groups),
        }, "Unexpected manifest file"
        assert hashlib.sha256(
            (folder / name).read_bytes()
        ).hexdigest() == expected, f"Prepared file changed: {name}"

    digest = manifest["source_sha256"]
    row_count = manifest["row_count"]
    assert row_count > 0
    detail = load_day(day, digest, row_count)

    with psycopg.connect(
        host="cfpb-db.cbkokwqu6bso.us-east-1.rds.amazonaws.com",
        port=5432, dbname="cfpb", user="cfpb_admin",
        password=getpass.getpass("Admin database password: "),
        sslmode="require", connect_timeout=10,
    ) as conn:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL lock_timeout = '10s'")
            cur.execute("""
                LOCK TABLE replay.processed_batches IN EXCLUSIVE MODE
            """)
            cur.execute("""
                SELECT source_sha256, row_count
                FROM replay.processed_batches WHERE batch_date = %s
            """, (day,))
            existing = cur.fetchone()
            if existing:
                assert existing == (digest, row_count), (
                    "Previously processed input differs; stopped"
                )
                print("Already processed; no data added.")
                return

            cur.execute("""
                SELECT COALESCE(MAX(batch_date), DATE '2026-10-11')
                FROM replay.processed_batches
            """)
            assert day == cur.fetchone()[0] + timedelta(days=1), (
                "Process days in order without gaps"
            )
            cur.execute("""
                SELECT batch_date, source_sha256, row_count
                FROM replay.processed_batches
                WHERE batch_date >= %s ORDER BY batch_date
            """, (week,))
            frames = [
                load_day(d, h, n) for d, h, n in cur.fetchall()
            ]
            frames.append(detail)
            combined = pd.concat(frames, ignore_index=True)
            assert not combined["complaint_id"].duplicated().any()

            cur.execute("""
                INSERT INTO replay.processed_batches
                    (batch_date, source_key, source_sha256, row_count)
                VALUES (%s, %s, %s, %s)
            """, (day, source_key, digest, row_count))
            with cur.copy("""
                COPY replay.processed_complaints
                    (complaint_id, batch_date) FROM STDIN
            """) as copy:
                for complaint_id in detail["complaint_id"]:
                    copy.write_row((str(complaint_id), day))

            for name, dims in groups.items():
                frame = combined.groupby(
                    ["week_start"] + dims, dropna=False
                )[counts].sum().reset_index()
                denominator = (
                    frame["timely_yes_count"] + frame["timely_no_count"]
                )
                frame["timely_response_rate"] = (
                    frame["timely_yes_count"]
                    / denominator.where(denominator.ne(0))
                )
                pd.testing.assert_series_equal(
                    frame[counts].sum(), combined[counts].sum(),
                    check_names=False,
                )
                table = sql.Identifier("replay", name)
                columns = sql.SQL(", ").join(
                    sql.Identifier(col) for col in frame.columns
                )
                cur.execute(sql.SQL(
                    "CREATE TEMP TABLE incoming "
                    "(LIKE {} INCLUDING ALL) ON COMMIT DROP"
                ).format(table))
                with cur.copy(sql.SQL(
                    "COPY incoming ({}) FROM STDIN"
                ).format(columns)) as copy:
                    for row in frame.itertuples(index=False, name=None):
                        copy.write_row(tuple(native(v) for v in row))

                cur.execute(sql.SQL(
                    "DELETE FROM {} WHERE week_start = %s"
                ).format(table), (week,))
                cur.execute(sql.SQL(
                    "INSERT INTO {} ({}) SELECT {} FROM incoming"
                ).format(table, columns, columns))
                cur.execute(sql.SQL("""
                    SELECT COUNT(*) FROM (
                        (SELECT {cols} FROM {table} WHERE week_start = %s
                         EXCEPT ALL SELECT {cols} FROM incoming)
                        UNION ALL
                        (SELECT {cols} FROM incoming
                         EXCEPT ALL SELECT {cols} FROM {table}
                         WHERE week_start = %s)
                    ) differences
                """).format(cols=columns, table=table), (week, week))
                assert cur.fetchone()[0] == 0, f"Mismatch: {name}"
                cur.execute("DROP TABLE incoming")
                print(f"Verified: replay.{name} | Groups: {len(frame):,}")

            cur.execute("""
                INSERT INTO replay.weekly_calendar (
                    week_start, week_end, within_observed_date_bounds,
                    source_min_date, source_max_date
                )
                SELECT %s, %s, %s, MIN(source_min_date), %s
                FROM replay.weekly_calendar
                ON CONFLICT (week_start) DO UPDATE
                SET source_max_date = EXCLUDED.source_max_date,
                    within_observed_date_bounds =
                        EXCLUDED.within_observed_date_bounds
            """, (week, week + timedelta(days=6),
                  day >= week + timedelta(days=6), day))
            cur.execute("""
                UPDATE replay.weekly_calendar SET source_max_date = %s
            """, (day,))
            cur.execute("""
                SELECT SUM(row_count) FROM replay.processed_batches
            """)
            processed = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM replay.processed_complaints")
            assert cur.fetchone()[0] == processed
            cur.execute("""
                SELECT SUM(complaint_count) FROM replay.weekly_overall
            """)
            total = cur.fetchone()[0]
            assert total == 18428447 + processed

        conn.commit()
        print(f"Imported: {day} | Complaints: {row_count:,}")
        print(f"Current week complaints: {len(combined):,}")
        print(f"Replay total complaints: {total:,}")
        print("Daily import committed; formal tables unchanged.")

if __name__ == "__main__":
    main()
