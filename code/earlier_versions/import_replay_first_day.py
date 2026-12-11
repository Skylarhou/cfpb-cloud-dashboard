from pathlib import Path
from datetime import date
import hashlib
import getpass
import pandas as pd
import psycopg
from psycopg import sql

root = Path.home() / "cfpb-etl/data/replay"
day = date(2026, 10, 12)
folder = root / "prepared/date=2026-10-12"
raw = root / "raw/date=2026-10-12/complaints.csv"
digest = hashlib.sha256(raw.read_bytes()).hexdigest()
detail = pd.read_parquet(folder / "cleaned_daily.parquet")
names = [
    "weekly_overall", "weekly_company_product",
    "weekly_state_product", "weekly_product_issue",
]

assert len(detail) == 22430
assert detail["complaint_id"].notna().all()
assert not detail["complaint_id"].duplicated().any()
assert pd.to_datetime(detail["date_received"]).eq(
    pd.Timestamp(day)
).all()

def native(value):
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if hasattr(value, "item"):
        return value.item()
    return value

def main():
    with psycopg.connect(
        host="cfpb-db.cbkokwqu6bso.us-east-1.rds.amazonaws.com",
        port=5432, dbname="cfpb", user="cfpb_admin",
        password=getpass.getpass("Admin database password: "),
        sslmode="require", connect_timeout=10,
    ) as conn:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL lock_timeout = '10s'")
            cur.execute("""
                LOCK TABLE replay.processed_batches
                IN EXCLUSIVE MODE
            """)
            cur.execute("""
                SELECT source_sha256, row_count
                FROM replay.processed_batches
                WHERE batch_date = %s
            """, (day,))
            existing = cur.fetchone()
            if existing:
                assert existing == (digest, len(detail)), (
                    "Previously processed file differs; stopped"
                )
                print("Already processed; no data added.")
                return

            cur.execute("SELECT COUNT(*) FROM replay.processed_batches")
            assert cur.fetchone()[0] == 0, "First-day importer only"

            cur.execute("""
                INSERT INTO replay.processed_batches
                    (batch_date, source_key, source_sha256, row_count)
                VALUES (%s, %s, %s, %s)
            """, (
                day, "raw/daily/date=2026-10-12/complaints.csv",
                digest, len(detail),
            ))

            with cur.copy("""
                COPY replay.processed_complaints
                    (complaint_id, batch_date) FROM STDIN
            """) as copy:
                for complaint_id in detail["complaint_id"]:
                    copy.write_row((str(complaint_id), day))

            for name in names:
                df = pd.read_parquet(folder / f"{name}.parquet")
                assert pd.to_datetime(df["week_start"]).eq(
                    pd.Timestamp(day)
                ).all()
                assert int(df["complaint_count"].sum()) == len(detail)

                table = sql.Identifier("replay", name)
                columns = sql.SQL(", ").join(
                    sql.Identifier(col) for col in df.columns
                )
                cur.execute(sql.SQL(
                    "SELECT COUNT(*) FROM {} WHERE week_start >= %s"
                ).format(table), (day,))
                assert cur.fetchone()[0] == 0, (
                    f"Unexpected existing replay rows: {name}"
                )

                cur.execute(sql.SQL(
                    "CREATE TEMP TABLE incoming "
                    "(LIKE {} INCLUDING ALL) ON COMMIT DROP"
                ).format(table))
                with cur.copy(sql.SQL(
                    "COPY incoming ({}) FROM STDIN"
                ).format(columns)) as copy:
                    for row in df.itertuples(index=False, name=None):
                        copy.write_row(tuple(native(v) for v in row))

                cur.execute(sql.SQL(
                    "INSERT INTO {} ({}) SELECT {} FROM incoming"
                ).format(table, columns, columns))

                cur.execute(sql.SQL("""
                    SELECT COUNT(*) FROM (
                        (SELECT {cols} FROM {table}
                         WHERE week_start = %s
                         EXCEPT ALL SELECT {cols} FROM incoming)
                        UNION ALL
                        (SELECT {cols} FROM incoming
                         EXCEPT ALL SELECT {cols} FROM {table}
                         WHERE week_start = %s)
                    ) differences
                """).format(cols=columns, table=table), (day, day))
                assert cur.fetchone()[0] == 0, (
                    f"Database verification failed: {name}"
                )
                cur.execute("DROP TABLE incoming")
                print(f"Verified: replay.{name} | Groups: {len(df):,}")

            cur.execute("""
                INSERT INTO replay.weekly_calendar (
                    week_start, week_end, within_observed_date_bounds,
                    source_min_date, source_max_date
                )
                SELECT DATE '2026-10-12', DATE '2026-10-18', FALSE,
                       MIN(source_min_date), DATE '2026-10-12'
                FROM replay.weekly_calendar
            """)
            cur.execute("""
                UPDATE replay.weekly_calendar
                SET source_max_date = DATE '2026-10-12'
            """)
            cur.execute("""
                SELECT SUM(complaint_count)
                FROM replay.weekly_overall
            """)
            total = cur.fetchone()[0]
            assert total == 18428447 + len(detail)

            cur.execute("""
                SELECT COUNT(*) FROM replay.processed_complaints
                WHERE batch_date = %s
            """, (day,))
            assert cur.fetchone()[0] == len(detail)

        conn.commit()
        print(f"Imported complaints: {len(detail):,}")
        print(f"Replay total complaints: {total:,}")
        print("First day committed successfully; formal tables unchanged.")

if __name__ == "__main__":
    main()
