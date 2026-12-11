from pathlib import Path
from datetime import date
import argparse
import fcntl
import getpass
import subprocess
import sys
import psycopg

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    args = parser.parse_args()
    day = date.fromisoformat(args.date)
    assert args.date == day.isoformat()
    assert date(2026, 10, 12) <= day <= date(2026, 10, 23)

    root = Path.home() / "cfpb-etl"
    lock_path = root / "data/replay/tracked_pipeline.lock"

    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another tracked pipeline is running")

        with psycopg.connect(
            host="cfpb-db.cbkokwqu6bso.us-east-1.rds.amazonaws.com",
            port=5432, dbname="cfpb", user="cfpb_admin",
            password=getpass.getpass("Tracking admin password: "),
            sslmode="require", connect_timeout=10,
            autocommit=True,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO replay.pipeline_runs (batch_date)
                    VALUES (%s) RETURNING run_id
                """, (day,))
                run_id = cur.fetchone()[0]

            print(f"Run {run_id}: running", flush=True)
            status = "failed"
            error = None
            exit_code = 1
            try:
                result = subprocess.run([
                    "bash",
                    str(root / "scripts/run_replay_day.sh"),
                    args.date,
                ])
                exit_code = result.returncode
                if exit_code == 0:
                    status = "success"
                else:
                    error = f"Pipeline exited with code {exit_code}"
            except KeyboardInterrupt:
                error = "Run interrupted by user"
                exit_code = 130
            except Exception as exc:
                error = f"Runner error: {type(exc).__name__}"
            finally:
                with conn.cursor() as cur:
                    cur.execute("""
                        UPDATE replay.pipeline_runs
                        SET status = %s,
                            finished_at = clock_timestamp(),
                            error_message = %s
                        WHERE run_id = %s AND status = 'running'
                    """, (status, error, run_id))
                    assert cur.rowcount == 1

            print(f"Run {run_id}: {status}", flush=True)
            return exit_code if exit_code >= 0 else 1

if __name__ == "__main__":
    sys.exit(main())
