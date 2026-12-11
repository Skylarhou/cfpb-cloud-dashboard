from pathlib import Path
from datetime import datetime, timezone
from io import BytesIO
import argparse
import fcntl
import getpass
import hashlib
import json
import pandas as pd
import psycopg
from psycopg import sql

project = Path.home() / "cfpb-etl"
baseline = project / "data/replay/baseline_2026-10-11"
sources = {
    "weekly_overall": "weekly_overall.parquet",
    "weekly_company_product": "weekly_company_product.parquet",
    "weekly_state_product": "weekly_state_product.parquet",
    "weekly_product_issue": "weekly_product_issue.parquet",
    "weekly_calendar": "weekly_calendar.parquet",
    "weekly_anomaly_scores":
        "anomaly_outputs/weekly_anomaly_scores.csv",
}
tracking = [
    "processed_complaints", "processed_batches", "pipeline_runs"
]

def native(value):
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if hasattr(value, "item"):
        return value.item()
    return value

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    manifest = json.loads(
        (baseline / "reset_manifest.json").read_text()
    )
    assert manifest["baseline_through"] == "2026-10-11"
    assert set(manifest["files"]) == set(sources.values())

    frames = {}
    for table, relative in sources.items():
        content = (baseline / relative).read_bytes()
        expected = manifest["files"][relative]
        assert hashlib.sha256(content).hexdigest() == expected["sha256"], (
            f"Baseline file changed: {relative}"
        )
        if relative.endswith(".csv"):
            df = pd.read_csv(BytesIO(content))
            assert pd.api.types.is_bool_dtype(df["is_anomaly"])
            assert int(df["is_anomaly"].sum()) == 414
        else:
            df = pd.read_parquet(BytesIO(content))
        assert len(df) == expected["rows"]
        for col in [
            "week_start", "week_end", "source_min_date", "source_max_date"
        ]:
            if col in df:
                df[col] = pd.to_datetime(df[col], errors="raise")
                assert df[col].notna().all()
        assert df["week_start"].max() == pd.Timestamp("2026-10-05")
        frames[table] = df
        print(f"Validated: {table} | Baseline rows: {len(df):,}")

    assert int(
        frames["weekly_overall"]["complaint_count"].sum()
    ) == 18428447
    assert frames["weekly_calendar"]["source_max_date"].eq(
        pd.Timestamp("2026-10-11")
    ).all()

    if not args.apply:
        print("\nPREVIEW ONLY: database connection not opened.")
        print("Apply will back up all nine replay tables.")
        print("Restore six baseline tables; clear three tracking tables.")
        print("Dashboard progress will have no run record until the next run.")
        print("Public tables and S3 files will remain unchanged.")
        return

    locks = []
    try:
        for name in ["tracked_pipeline.lock", "pipeline.lock"]:
            handle = (project / "data/replay" / name).open("a")
            locks.append(handle)
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

        archive = "replay_backup_" + datetime.now(
            timezone.utc
        ).strftime("%Y%m%d_%H%M%S_%f")

        with psycopg.connect(
            host="cfpb-db.cbkokwqu6bso.us-east-1.rds.amazonaws.com",
            port=5432, dbname="cfpb", user="cfpb_admin",
            password=getpass.getpass("Admin database password: "),
            sslmode="require", connect_timeout=10,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL lock_timeout = '10s'")
                tables = list(sources) + tracking
                identifiers = sql.SQL(", ").join(
                    sql.Identifier("replay", name) for name in tables
                )
                cur.execute(sql.SQL(
                    "LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE"
                ).format(identifiers))
                cur.execute("""
                    SELECT COUNT(*) FROM replay.pipeline_runs
                    WHERE status = 'running'
                """)
                assert cur.fetchone()[0] == 0, (
                    "Unfinished run record found; investigate before reset"
                )

                cur.execute(sql.SQL("CREATE SCHEMA {}").format(
                    sql.Identifier(archive)
                ))
                for name in tables:
                    current = sql.Identifier("replay", name)
                    backup = sql.Identifier(archive, name)
                    cur.execute(sql.SQL(
                        "CREATE TABLE {} AS TABLE {}"
                    ).format(backup, current))
                    cur.execute(sql.SQL("""
                        SELECT COUNT(*) FROM (
                            (TABLE {a} EXCEPT ALL TABLE {b})
                            UNION ALL
                            (TABLE {b} EXCEPT ALL TABLE {a})
                        ) differences
                    """).format(a=current, b=backup))
                    assert cur.fetchone()[0] == 0
                print(f"Backup verified: {archive}")

                for name, df in frames.items():
                    table = sql.Identifier("replay", name)
                    columns = sql.SQL(", ").join(
                        sql.Identifier(col) for col in df.columns
                    )
                    cur.execute(sql.SQL(
                        "CREATE TEMP TABLE baseline_stage "
                        "(LIKE {} INCLUDING ALL) ON COMMIT DROP"
                    ).format(table))
                    with cur.copy(sql.SQL(
                        "COPY baseline_stage ({}) FROM STDIN"
                    ).format(columns)) as copy:
                        for row in df.itertuples(index=False, name=None):
                            copy.write_row(tuple(native(v) for v in row))
                    cur.execute(sql.SQL("DELETE FROM {}").format(table))
                    cur.execute(sql.SQL(
                        "INSERT INTO {} ({}) SELECT {} FROM baseline_stage"
                    ).format(table, columns, columns))
                    cur.execute(sql.SQL("""
                        SELECT COUNT(*) FROM (
                            (SELECT {cols} FROM {table}
                             EXCEPT ALL SELECT {cols} FROM baseline_stage)
                            UNION ALL
                            (SELECT {cols} FROM baseline_stage
                             EXCEPT ALL SELECT {cols} FROM {table})
                        ) differences
                    """).format(cols=columns, table=table))
                    assert cur.fetchone()[0] == 0, f"Mismatch: {name}"
                    cur.execute("DROP TABLE baseline_stage")
                    print(f"Restored and verified: replay.{name}")

                for name in tracking:
                    table = sql.Identifier("replay", name)
                    cur.execute(sql.SQL("DELETE FROM {}").format(table))
                    cur.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(table))
                    assert cur.fetchone()[0] == 0
            conn.commit()
        print(f"Reset committed. Data backup schema: {archive}")
        print("Baseline through: 2026-10-11 | Complaints: 18,428,447")
        print("Public tables unchanged.")
    finally:
        for handle in reversed(locks):
            handle.close()

if __name__ == "__main__":
    main()
