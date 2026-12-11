from pathlib import Path
import getpass
import sys
import pandas as pd
import psycopg
from psycopg import sql

specs = {
    "weekly_company_product": (729655, ["company", "product"]),
    "weekly_state_product": (289605, ["state", "product"]),
    "weekly_product_issue": (68485, ["product", "issue"]),
}
name = sys.argv[1]
expected, dimensions = specs[name]
counts = [
    "complaint_count", "timely_yes_count", "timely_no_count",
    "timely_unknown_count", "date_order_flag_count",
]
columns = ["week_start", *dimensions, *counts, "timely_response_rate"]
keys = ["week_start", *dimensions]
frame = pd.read_parquet(
    Path.home() / f"cfpb-etl/data/summaries/{name}.parquet"
)[columns]

assert len(frame) == expected, "Unexpected row count"
assert not frame.duplicated(keys).any(), "Duplicate keys"
assert int(frame["complaint_count"].sum()) == 18653525

def convert(column, value):
    if pd.isna(value):
        return None
    if column == "week_start":
        return value.date()
    if column in counts:
        return int(value)
    if column == "timely_response_rate":
        return float(value)
    return str(value)

target = sql.Identifier("public", name)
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
    dbname="cfpb",
    user="cfpb_admin",
    password=getpass.getpass("Database password: "),
    sslmode="require",
    connect_timeout=10,
) as conn:
    with conn.cursor() as cur:
        cur.execute(sql.SQL(
            "CREATE TEMP TABLE incoming (LIKE {}) ON COMMIT DROP"
        ).format(target))
        with cur.copy(sql.SQL(
            "COPY incoming ({}) FROM STDIN"
        ).format(fields)) as copy:
            for row in frame.itertuples(index=False, name=None):
                copy.write_row(tuple(
                    convert(column, value)
                    for column, value in zip(columns, row)
                ))
        print(f"Staged: {name}", flush=True)

        cur.execute(sql.SQL("""
            INSERT INTO {} ({})
            SELECT {} FROM incoming WHERE TRUE
            ON CONFLICT ({}) DO UPDATE SET {}
        """).format(target, fields, fields, key_fields, updates))

        cur.execute(sql.SQL("""
            SELECT COUNT(*) FROM (
                (SELECT {} FROM {} EXCEPT ALL SELECT {} FROM incoming)
                UNION ALL
                (SELECT {} FROM incoming EXCEPT ALL SELECT {} FROM {})
            ) AS differences
        """).format(fields, target, fields, fields, fields, target))
        assert cur.fetchone()[0] == 0, "Database verification failed"

    conn.commit()
    print(f"Import verified: {name} | Rows: {expected}")
