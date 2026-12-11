# Group 6: ETL and RDS Submission
Contributor: Ruosong Jiang

## Scope
Python ETL on EC2, weekly aggregation, RDS loading, replay isolation,
batch tracking, duplicate prevention, baseline restoration and validation.

Anomaly detection scripts are included as shared pipeline dependencies.
Haoyang Fan developed the detection algorithm. Ruosong integrated replay
processing and anomaly-result loading. Dashboard and infrastructure files
are supplied separately by the corresponding team members.

## File guide
code/etl/prepare_replay_day.py: validate and prepare one daily batch.
code/etl/import_replay_day.py: transactionally import the batch and verify aggregates.
code/etl/run_replay_day.sh: download, prepare, load, score and import anomaly results.
code/etl/run_replay_tracked.py: entry point that records run status.
code/etl/import_anomaly_replay.py: refresh anomaly results in the replay schema.
code/etl/reset_replay_baseline.py: preview or restore the demonstration baseline.
Other ETL files support initial imports and anomaly refresh.
code/earlier_versions/: earlier implementations retained for reference.
code/anomaly/: shared anomaly detection dependencies.
documentation/environment-packages.txt: installed package versions.

## Original execution environment
Amazon Linux 2023, Python 3.9 virtual environment.
ETL project: /home/ec2-user/cfpb-etl
Anomaly project: /home/ec2-user/cfpb-anomaly
The submission layout is an archive. Scripts retain their original paths
and require deployment configuration before execution elsewhere.

## Daily execution
From the original EC2 environment:
    cd ~/cfpb-etl
    source .venv/bin/activate
    python scripts/run_replay_tracked.py --date YYYY-MM-DD

Supported replay dates: 2026-10-12 through 2026-10-23.
Process new batches in date order. Database passwords are entered
interactively. AWS access uses the instance's authorized role.
Existing database tables, grants, S3 files and baseline artifacts are prerequisites.
This archive does not provision those prerequisites by itself.

## Reliability
The daily import commits data and batch tracking in one transaction.
Matching imported batches are skipped on retry. Changed batches stop processing.
Different pipeline stages commit separately, so a failed run may retain a
successful daily import. Local locks prevent overlapping runs on one EC2.
Replay processing is isolated from the original public tables.

## Baseline restoration
The reset script defaults to preview.
The --apply option modifies replay data and clears replay tracking records
after backing up the nine replay tables. Do not use it on a completed
demonstration unless intentionally resetting the replay environment.
Baseline data and manifests are required and are not included here.

## Recorded validation
Test performed on December 7, 2026:
- Baseline through October 11: 18,428,447 complaints.
- Twelve daily batches added: 225,078 complaints.
- Final total: 18,653,525 complaints across 778 weekly records.
- Latest successful batch: 2026-10-23.
- Overall anomaly observations: 776, including 33 alerts.
- Company-product alerts: 376. Combined alerts: 409.
- A retry after an authentication failure did not duplicate imported data.
- Dashboard values matched pipeline results at the checked milestones.

## Limitations
Manual initiation and interactive credentials remain required.
ETL instance recovery is manual. Input assumes append-only historical batches.
Prepared prior-day files are needed to rebuild the current week.
Only complete weeks enter anomaly detection.
Automatic triggering and atomic publication across stages are not implemented.

## Excluded material
Raw data, Parquet outputs, baseline data, database contents, virtual environments,
passwords and AWS credentials are excluded from this submission.
The historical cleaning and aggregation notebook is included at
code/full_dataset/simple_data_exploration.ipynb.
Field definitions are provided in documentation/data_dictionary.csv.
Database schema and grants are prerequisites and are not included here.
