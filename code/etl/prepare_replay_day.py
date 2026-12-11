from pathlib import Path
from io import BytesIO
import argparse
import hashlib
import json
import pandas as pd

parser = argparse.ArgumentParser()
parser.add_argument("--date", required=True)
args = parser.parse_args()
day = pd.Timestamp(args.date)
assert args.date == day.strftime("%Y-%m-%d"), "Use YYYY-MM-DD"
assert pd.Timestamp("2026-10-12") <= day <= pd.Timestamp("2026-10-23")

root = Path.home() / "cfpb-etl/data/replay"
source = root / f"raw/date={args.date}/complaints.csv"
target = root / f"prepared/date={args.date}"
content = source.read_bytes()
raw = pd.read_csv(BytesIO(content), dtype="string", encoding="utf-8-sig")

required = [
    "Complaint ID", "Date received", "Date sent to company",
    "Company", "Product", "State", "Issue", "Timely response?",
]
assert set(required).issubset(raw.columns), "Missing required columns"
assert len(raw) > 0, "Empty input"

for col in raw.columns:
    raw[col] = raw[col].str.strip().replace("", pd.NA)

received = pd.to_datetime(raw["Date received"], errors="coerce")
sent = pd.to_datetime(raw["Date sent to company"], errors="coerce")
assert received.notna().all() and received.eq(day).all(), "Wrong date"
assert raw["Complaint ID"].notna().all(), "Missing complaint ID"
assert not raw["Complaint ID"].duplicated().any(), "Duplicate ID"

df = pd.DataFrame({
    "complaint_id": raw["Complaint ID"],
    "date_received": received,
    "week_start": received - pd.to_timedelta(
        received.dt.dayofweek, unit="D"
    ),
    "company": raw["Company"], "product": raw["Product"],
    "state": raw["State"], "issue": raw["Issue"],
})
timely = raw["Timely response?"].str.casefold()
yes = timely.eq("yes").fillna(False)
no = timely.eq("no").fillna(False)
df["complaint_count"] = 1
df["timely_yes_count"] = yes.astype("int64")
df["timely_no_count"] = no.astype("int64")
df["timely_unknown_count"] = (~(yes | no)).astype("int64")
df["date_order_flag_count"] = sent.lt(received).fillna(False).astype("int64")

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
target.mkdir(parents=True, exist_ok=True)
manifest_path = target / "manifest.json"
manifest_path.unlink(missing_ok=True)
outputs = {"cleaned_daily": df}

for name, dims in groups.items():
    result = df.groupby(
        ["week_start"] + dims, dropna=False
    )[counts].sum().reset_index()
    denominator = result["timely_yes_count"] + result["timely_no_count"]
    result["timely_response_rate"] = (
        result["timely_yes_count"] / denominator.where(denominator.ne(0))
    )
    pd.testing.assert_series_equal(
        result[counts].sum(), df[counts].sum(), check_names=False
    )
    outputs[name] = result

hashes = {}
for name, frame in outputs.items():
    path = target / f"{name}.parquet"
    frame.to_parquet(path, index=False)
    pd.testing.assert_frame_equal(pd.read_parquet(path), frame)
    hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    print(f"Verified: {name} | Rows: {len(frame):,}")

manifest = {
    "batch_date": args.date,
    "source_key": f"raw/daily/date={args.date}/complaints.csv",
    "source_sha256": hashlib.sha256(content).hexdigest(),
    "row_count": len(df),
    "output_sha256": hashes,
}
manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
print(f"Prepared: {args.date} | Complaints: {len(df):,}")
print("Preparation completed; no database changes performed.")
