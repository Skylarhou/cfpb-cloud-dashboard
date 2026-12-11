# CFPB Cloud Analytics and Monitoring Platform

An AWS course project for exploring consumer complaint trends and reviewing weekly anomaly detection results from the **CFPB Consumer Complaint Database**.

The repository combines a Flask dashboard, standalone anomaly scoring, replay preparation notebooks, team ETL pipeline code, AWS infrastructure configuration exports, and supporting documentation. The `main` branch organizes the ETL materials under `code/` and the AWS evidence under `documentation/`.

## Dashboard

[Open the project dashboard](http://cfpb-alb-1172053664.us-east-1.elb.amazonaws.com)

The Application Load Balancer provides the shared entry point. Availability depends on the AWS Academy Learner Lab environment and running resources. The current listener uses **HTTP**, not HTTPS.

### Features

- Complaint totals, timely response rate, and date-order data quality flags.
- Weekly complaint volume chart and Top 10 company/product rankings.
- Inclusive filtering by week-start dates. Either date can be left empty.
- Company and product search boxes that narrow dropdown options.
- Linked dropdowns showing options with data for the selected dates and counterpart filter.
- Weekly anomaly records, historical baselines, Z-scores, and alert status.
- Alerts-only or all-observations views, with 25 records per page.
- Separate messages for unscored observations and scopes outside monitoring coverage.
- Latest successful data batch date.

**Search behavior:** typing narrows the options but does not apply a data filter. Selecting a company or product submits the filter. Date changes are applied with **Apply Filters**. **Reset** clears the selections.

**Updates:** the page queries RDS on each request. After a processing batch commits its results, manually refresh the browser to load the latest stored data. The latest batch date comes from successful records in `replay.pipeline_runs`; it is not the browser refresh time or necessarily the latest scored week.

## Repository Structure

The repository is organized by function. The paths below reflect the intended final layout after removing duplicate root files and moving the replay notebook into `code/etl/`. Verify that the moves are committed on `main` before submitting.

```text
.
├── README.md
├── .gitignore
├── requirements.txt                 # Flask dashboard dependencies
├── app.py                           # Flask dashboard; queries replay tables
├── code/
│   ├── anomaly/                     # Standalone and replay anomaly detection
│   │   ├── anomaly_detection.py
│   │   └── anomaly_detection_replay.py
│   ├── earlier_versions/            # Earlier or experimental scripts
│   ├── etl/
│   │   ├── replay_daily_batches.ipynb
│   │   ├── prepare_replay_day.py
│   │   ├── import_replay_day.py
│   │   ├── run_replay_day.sh
│   │   ├── run_replay_tracked.py
│   │   ├── import_anomaly_replay.py
│   │   └── ...                      # Other ETL/import/test helpers
│   └── full_dataset/                # Historical full-dataset processing
├── documentation/                   # AWS screenshots and validation evidence
└── infrastructure-config/          # AWS console configuration exports
```

The `code/` subfolders reflect the GitHub layout; not every filename is shown in the screenshots. The `code/anomaly/` and `code/etl/` file placements should be verified in the actual repository before submission.

### ETL and replay code

The team has supplied the following scripts for the ETL/replay workflow. In the submission, ETL execution and import helpers belong in `code/etl/`, while anomaly scoring belongs in `code/anomaly/`. Preserve the actual committed subfolder organization and avoid duplicate files.

| File | Role |
|---|---|
| `run_replay_tracked.py` | Tracked daily runner; writes `replay.pipeline_runs` status. |
| `run_replay_day.sh` | Downloads daily S3 input and executes ETL plus replay anomaly refresh. |
| `prepare_replay_day.py` | Validates and prepares daily Parquet aggregates and manifest. |
| `import_replay_day.py` | Loads daily complaint data and weekly aggregates into replay tables. |
| `import_replay_first_day.py` | Special first-day import used during initial setup/testing. |
| `anomaly_detection_replay.py` | Computes replay rolling-Z-score results into a local CSV. |
| `import_anomaly_replay.py` | Imports replay anomaly results into RDS. |
| `reset_replay_baseline.py` | Controlled baseline restoration (not a normal daily operation). |
| `import_anomaly.py`, `import_anomaly_refresh.py`, `import_anomaly_test.py` | Original, refresh and test anomaly-import utilities. |
| `import_dimension.py` | Historical dimension import utility. |
| `run_anomaly_refresh.sh`, `run_anomaly_test.sh` | Earlier refresh and test-only workflows. |

Other exploratory files, such as `simple_data_exploration.ipynb`, may remain under `code/full_dataset/` or another existing appropriate folder. Keep only one copy of the public-schema `anomaly_detection.py` under `code/anomaly/`; downloaded suffixes such as `(6)` or `(7)` do not indicate new source versions.

### Scope and reproducibility

- `code/anomaly/anomaly_detection.py` reads `public` weekly tables and exports a local CSV; `code/anomaly/anomaly_detection_replay.py` is the separate replay-schema scorer used by the daily pipeline. The two files should not be conflated or renamed without updating their callers.
- `app.py` reads the `replay` schema. A standalone CSV export by itself does not update the dashboard; the replay importer must load the calculated results to RDS.
- `run_replay_tracked.py` starts the shell pipeline and records `running`, `success`, and `failed` states in `replay.pipeline_runs`.
- The replay notebook prepares source CSV files for manual S3 upload; it does not independently execute the ETL.
- The scripts require an **already deployed** AWS/RDS environment, data, database tables, permissions, and the EC2 directory structure. Infrastructure JSON files are snapshots, **not** Terraform or CloudFormation provisioning templates.
- `requirements.txt` currently lists dashboard dependencies, not the full ETL/notebook environment. Pipeline scripts additionally import packages such as pandas, numpy, pyarrow (for Parquet), and psycopg.
- **Deployment path caution:** current shell/Python code uses absolute paths such as `$HOME/cfpb-etl/scripts` and `$HOME/cfpb-anomaly/anomaly_detection_replay.py`. Moving repository files under `code/` improves submission organization but does not automatically make those scripts runnable from a fresh clone. Keep the documented deployed paths or adjust calls in a separate deployment step.
- The database DDL, complete raw/baseline data, EC2 systemd unit definitions and AMIs are not established as complete runnable artifacts in the submitted source set. The repository is evidence and source code for the team's existing deployment, not a one-command rebuild.

## Platform Architecture

```text
CFPB source CSV
    |
    v
Replay preparation notebook
    |
    v
S3 daily files
    |
    v
Team's manually launched ETL and anomaly update workflow
    |
    v
RDS PostgreSQL: replay aggregates, scores, and pipeline runs
    |
    v
Flask / Gunicorn on EC2, managed by systemd
    |
    v
Application Load Balancer -> browser
```

The exported web Auto Scaling group has **minimum = desired = maximum = 1**, with two eligible Availability Zones. It replaces failed instances, but does not provide two simultaneously serving web instances or automatic capacity growth above one. The exported RDS instance is private and **Single-AZ**.

For networking, security groups, alarms, and resource details, see the repository folders `infrastructure-config/` and `documentation/`.

## Run the Dashboard

### Prerequisites

- The project dashboard environment used Python 3.9.25.
- Network access to the project's private RDS database, normally from an authorized EC2 instance.
- Existing database tables and a reader account with the required permissions.

Cloning the repository alone does not create the database or its data. An ordinary laptop cannot directly reach the private RDS endpoint without an authorized network path.

### Install

```bash
git clone https://github.com/Skylarhou/cfpb-cloud-dashboard.git
cd cfpb-cloud-dashboard
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

`requirements.txt` pins the Flask/Gunicorn/Psycopg dashboard dependencies. The scoring script and notebook require additional dependencies described below.

### Configure the connection

`app.py` currently fixes the RDS host, port, database name, and reader username in `home()`. Review those settings before using another database. The dashboard reads its password from **`DB_PASSWORD`**; it does not automatically load a `.env` file.

In a Bash terminal, enter the password without displaying it:

```bash
read -s -p 'RDS reader password: ' DB_PASSWORD
export DB_PASSWORD
```

Do not commit credentials or environment files.

### Start locally on the authorized machine

```bash
gunicorn --bind 127.0.0.1:5000 app:app
```

Open `http://127.0.0.1:5000/` on that machine. A localhost binding is not publicly reachable. The existing AWS deployment uses Gunicorn on the web instance's port 5000 behind the ALB, with systemd managing the process.

### Required dashboard tables

| Table | Purpose |
|---|---|
| `replay.weekly_overall` | Overall weekly counts and quality/response totals |
| `replay.weekly_company_product` | Weekly company/product counts and linked filter options |
| `replay.weekly_anomaly_scores` | Stored weekly scores and anomaly flags |
| `replay.pipeline_runs` | Most recent successful batch date |

Summary queries require `week_start`, `complaint_count`, `timely_yes_count`, `timely_no_count`, and `date_order_flag_count`. The company/product table also requires `company` and `product`. The batch-date query requires `batch_date` and `status`.

The timely response rate is the sum of timely responses divided by the sum of known yes/no responses, rather than an average of weekly percentages. Date-order flags represent data quality issues and are separate from anomaly flags.

### Request parameters

| Parameter | Meaning |
|---|---|
| `start`, `end` | Inclusive week-start dates in `YYYY-MM-DD` format |
| `company`, `product` | Exact selected values |
| `anomaly_view` | `alerts` (default) or `all` |
| `anomaly_page` | Anomaly table page number |

Example: `/?start=2025-01-06&end=2025-12-29`

## Standalone Anomaly Scoring

`code/anomaly/anomaly_detection.py` reads these existing tables:

- `public.weekly_calendar`, including `within_observed_date_bounds`.
- `public.weekly_overall`.
- `public.weekly_company_product`.

It uses complete weeks and selects up to 30 company/product groups by complaint volume over the most recent 52 eligible weeks. Each series uses the **previous eight observations**, excluding the current week, to calculate its baseline.

```text
Z-score = (current weekly count - previous 8-week mean)
          / previous 8-week sample standard deviation
```

An alert requires all of the following:

- At least eight prior weeks.
- A positive baseline standard deviation.
- Z-score >= 3.
- Baseline mean >= 5.
- Excess complaints >= 10.

Install the additional scoring dependencies and run:

```bash
python -m pip install pandas numpy
python code/anomaly/anomaly_detection.py
```

The script securely prompts for the reader password if `CFPB_DB_PASSWORD` is unset. It supports:

| Variable | Purpose |
|---|---|
| `CFPB_DB_PASSWORD` | Optional alternative to the password prompt |
| `CFPB_DB_HOST` | Host override |
| `CFPB_DB_PORT` | Port override, default 5432 |
| `CFPB_DB_NAME` | Database override, default `cfpb` |
| `CFPB_DB_USER` | User override, default `cfpb_reader` |

These `CFPB_DB_*` variables configure the scoring script, not `app.py`.

Optional arguments:

```bash
python code/anomaly/anomaly_detection.py --output-dir anomaly_outputs --as-of-week 2026-10-12
```

`--as-of-week` must be a Monday. The default output is `anomaly_outputs/weekly_anomaly_scores.csv`. Database access is read-only and uses SSL. A separate authorized ingestion step is needed to load results into the dashboard's `replay` tables.

Anomaly rows represent weekly observations, not individual complaints. A score describes statistical deviation, not a calibrated risk probability or proof of misconduct. Unavailable scores remain missing rather than becoming zero.

## Prepare Historical Replay Files

The preparation notebook is located at `code/etl/replay_daily_batches.ipynb` in the intended final GitHub layout.

The project used historical replay after attempted CFPB API requests from AWS returned HTTP 403. Lambda/EventBridge ingestion and scheduled triggering are **not implemented** in this repository.

The notebook prepares October 12–23, 2026 as 12 daily batches, with data through October 11 serving as the baseline. Its documented project result is **225,078 rows** across the daily files.

```bash
python -m pip install pandas jupyterlab
jupyter lab code/etl/replay_daily_batches.ipynb
```

Before running, review the notebook's paths:

- Input: `~/Downloads/complaints.csv`.
- Output: `~/Downloads/cfpb_replay/daily/date=YYYY-MM-DD/complaints.csv`.

The notebook reads the CSV in chunks, filters by `Date received`, preserves source columns, and checks the date range and uniqueness of complaint IDs. The source CSV is not included.

The notebook documents manual S3 upload to:

```text
s3://cfpb-team6-data-339713003093/raw/daily/date=YYYY-MM-DD/complaints.csv
```

Uploading these files does not automatically start processing. The deployed ETL workflow is manually initiated and is separate from this notebook.

## Incremental Replay and Anomaly Update Workflow

The deployed workflow processes **one day at a time**, from 2026-10-12 through 2026-10-23, after restoring the baseline through 2026-10-11. It is launched **manually**, not by EventBridge or Lambda:

```text
run_replay_tracked.py --date YYYY-MM-DD
    -> scripts/run_replay_day.sh YYYY-MM-DD
        -> S3 raw/daily/date=YYYY-MM-DD/complaints.csv
        -> scripts/prepare_replay_day.py
        -> scripts/import_replay_day.py
        -> anomaly_detection_replay.py (local CSV output)
        -> scripts/import_anomaly_replay.py (RDS upsert)
```

The tracked runner uses a lock and writes a row to `replay.pipeline_runs`, including status and completion information; the shell workflow uses an additional lock to avoid concurrent day imports. The ETL scripts validate dates, complaint IDs, checksums/manifests and aggregate totals, and use transactional database operations. Re-importing a completed batch checks its stored hash and row count to prevent duplicate additions. The anomaly importer compares staged data with the stored RDS table before committing.

The wrappers and scripts are **not standalone from a laptop**: they expect the project EC2 environment, its file layout, pre-existing schema/data, AWS CLI/S3 access, and permission to connect to the private RDS database. Administrative database passwords are requested interactively; no password should be committed. The baseline-reset utility is for controlled restoration/testing only and should **not** be run as part of daily processing.

The historical replay demonstration processed **12 batches** totaling **225,078** complaints; the combined dataset contained **18,653,525** complaints. Standalone anomaly scoring and database validation reported **16,289 weekly observation rows**, **409 flags** and **1,977 missing Z-scores** for the documented scoring snapshot. These figures are validation outputs, not constants that a new dataset must produce.

## Deployment and Monitoring Notes

The exports document an HTTP ALB forwarding to web instances on port 5000. Security groups allow web traffic to that port from the ALB security group and database traffic from the authorized web/ETL security groups.

**Health checks:** the exported target group requests `/healthz` and accepts status codes `200,404`. The included Flask application has no `/healthz` handler, so it returns 404 without querying RDS. This checks HTTP responsiveness, not database readiness. A dedicated health endpoint returning 200 is a production improvement. See `infrastructure-config/README.md` if that file is present in the committed folder.

**Alarms:** the documented deployment includes web CPU, RDS CPU, and ETL status-check alarms with SNS notifications. The web CPU alarm in the infrastructure snapshot references a particular EC2 instance ID and does not automatically follow Auto Scaling replacements.

Project validation included SQL-to-dashboard comparisons, CPU alarm email delivery, systemd process restart, and Auto Scaling instance replacement. Screenshot evidence belongs in `documentation/`; the JSON exports in `infrastructure-config/` alone do not reproduce those tests.

## Limitations and Next Steps

- Manual historical replay instead of live API ingestion or scheduled processing.
- The ETL and anomaly import source code is included, but database schema initialization, raw data/baseline snapshots, full AWS provisioning, and EC2 deployment artifacts are still required for a complete rebuild.
- HTTP browser access, despite SSL on database connections.
- One serving web instance and Single-AZ RDS in the exported configuration.
- Account-specific endpoints, ARNs, instance IDs, and AMI references.
- A fallback health-check approach and an instance-specific CPU alarm that need production refinement.
- Chart.js loads from a CDN and requires browser connectivity to that resource.

Potential improvements include a dedicated health endpoint, HTTPS, scheduled processing, complete reproducible deployment/database setup, and monitoring that follows replacement instances.

## Team

| Member | Contribution |
|---|---|
| Wentao Hou | Flask dashboard, RDS result integration, live demo, and CPU alarm email testing |
| Haoyang Fan | Business objectives, anomaly detection on EC2, and anomaly results stored in RDS |
| Tong Li | AWS networking/security, ALB, Auto Scaling, recovery testing, and cost/scalability analysis |
| Mingjian Lu | Data sourcing, S3 organization, historical replay preparation, and project conclusions |
| Ruosong Jiang | RDS setup, incremental ETL, weekly aggregation, batch tracking, and replay validation |

## Data Source

[CFPB Consumer Complaint Database](https://www.consumerfinance.gov/data-research/consumer-complaints/)

Complaints do not establish legal violations. Counts describe the source data and selected analytical scope.
