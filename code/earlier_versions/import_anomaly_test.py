from pathlib import Path
import getpass
import math
import pandas as pd
import psycopg
from psycopg import sql

columns = [
    "analysis_level", "segment", "company", "product",
    "week_start", "complaint_count", "baseline_count",
    "baseline_std", "excess_count", "anomaly_score",
    "history_weeks", "is_anomaly",
]
keys = ["analysis_level", "segment", "week_start"]
floats = [
    "baseline_count", "baseline_std",
    "excess_count", "anomaly_score",
]

path = Path.home() / "cfpb-etl/data/anomaly/pipeline_test/weekly_anomaly_scores.csv"
df = pd.read_csv(path)[columns]
df["week_start"] = pd.to_datetime(df["week_start"], errors="raise")

assert len(df) > 0, "Input file is empty"
assert not df.duplicated(keys).any(), "Duplicate keys"
assert not df[keys].isna().any().any(), "Missing key"
assert pd.api.types.is_bool_dtype(df["is_anomaly"])
expected_flags = int(df["is_anomaly"].sum())
expected_missing = int(df["anomaly_score"].isna().sum())

def convert(column, value):
    if pd.isna(value):
        return None
    if column == "week_start":
        return value.date()
    if column in ["complaint_count", "history_weeks"]:
        assert float(value).is_integer(), "Non-integer count"
        return int(value)
    if column == "is_anomaly":
        return bool(value)
    if column in floats:
        assert math.isfinite(float(value)), "Non-finite value"
        return float(value)
    return str(value)

fields = sql.SQL(", ").join(map(sql.Identifier, columns))
key_fields = sql.SQL(", ").join(map(sql.Identifier, keys))
updates = sql.SQL(", ").join(
    sql.SQL("{} = EXCLUDED.{}").format(
        sql.Identifier(column), sql.Identifier(column)
    )
    for column in columns if column not in keys
)

with psycopg.connect(
    host="cfpb-db.cbkokwqu6bso.us-east-1.rds.amazonaws.com",
    port=5432,
    dbname="cfpb",
    user="cfpb_admin",
    password=getpass.getpass("Admin database password: "),
    sslmode="require",
    connect_timeout=10,
) as conn:
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TEMP TABLE incoming
            (LIKE public.weekly_anomaly_scores_test) ON COMMIT DROP
        """)
        with cur.copy(sql.SQL(
            "COPY incoming ({}) FROM STDIN"
        ).format(fields)) as copy:
            for row in df.itertuples(index=False, name=None):
                copy.write_row(tuple(
                    convert(column, value)
                    for column, value in zip(columns, row)
                ))

        cur.execute(sql.SQL("""
            INSERT INTO public.weekly_anomaly_scores_test ({})
            SELECT {} FROM incoming WHERE TRUE
            ON CONFLICT ({}) DO UPDATE SET {}
        """).format(fields, fields, key_fields, updates))


        cur.execute("""
            DELETE FROM public.weekly_anomaly_scores_test AS old
            WHERE NOT EXISTS (
                SELECT 1 FROM incoming AS new
                WHERE new.analysis_level = old.analysis_level
                  AND new.segment = old.segment
                  AND new.week_start = old.week_start
            )
        """)
        print(f"Removed obsolete test rows: {cur.rowcount}")

        cur.execute(sql.SQL("""
            SELECT COUNT(*) FROM (
                (SELECT {} FROM public.weekly_anomaly_scores_test
                 EXCEPT ALL SELECT {} FROM incoming)
                UNION ALL
                (SELECT {} FROM incoming
                 EXCEPT ALL SELECT {} FROM public.weekly_anomaly_scores_test)
            ) AS differences
        """).format(fields, fields, fields, fields))
        assert cur.fetchone()[0] == 0, "Database content mismatch"

        cur.execute("""
            SELECT COUNT(*),
                   COUNT(*) FILTER (WHERE is_anomaly),
                   COUNT(*) FILTER (WHERE anomaly_score IS NULL)
            FROM public.weekly_anomaly_scores_test
        """)
        records, flags, missing = cur.fetchone()
        assert (records, flags, missing) == (len(df), expected_flags, expected_missing)

        cur.execute("""
            SELECT analysis_level, COUNT(*),
                   COUNT(*) FILTER (WHERE is_anomaly)
            FROM public.weekly_anomaly_scores_test
            GROUP BY analysis_level
            ORDER BY analysis_level
        """)
        breakdown = cur.fetchall()

    conn.commit()

print("Import verified: public.weekly_anomaly_scores_test")
print(f"Records: {records}")
print(f"Anomaly flags: {flags}")
print(f"NULL anomaly scores: {missing}")
for level, count, anomalies in breakdown:
    print(f"{level}: {count} records, {anomalies} anomalies")
