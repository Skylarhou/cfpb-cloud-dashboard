# CFPB Complaint Analytics Platform — AWS Configuration Export

Team 6 · APAN 5450 · Exported 2026-12-09, target group updated 2026-12-11 (v3) from AWS account 3397-1300-3093 (us-east-1, AWS Academy Learner Lab)

All resources were created in the AWS console. These JSON files are read-only exports
(`aws ... describe-*` / `get-*`) of the deployed configuration. They contain no passwords or secrets.

| File | What it shows |
|---|---|
| `vpc.json` | VPC `cfpb-vpc` (10.0.0.0/16) |
| `subnets.json` | 2 public + 2 private subnets across us-east-1a / us-east-1b |
| `route-tables.json` | Public route table (0.0.0.0/0 → internet gateway); private route tables have only the local route and the S3 endpoint — no internet route |
| `vpc-endpoints.json` | S3 Gateway Endpoint — EC2 reaches S3 without the internet |
| `security-groups.json` | `cfpb-alb-sg` (HTTP 80 from internet), `cfpb-flask-sg` (5000 from `cfpb-alb-sg` only; SSH via EC2 Instance Connect prefix list), `cfpb-etl-sg` (SSH via Instance Connect only), `cfpb-rds-sg` (5432 from `cfpb-flask-sg` and `cfpb-etl-sg` only) |
| `launch-template.json` | `cfpb-flask-lt` — dashboard AMI, t3.micro, LabInstanceProfile, IMDSv2 required (version 2 = final dashboard) |
| `auto-scaling-group.json` | `cfpb-flask-asg` — min = max = desired = 1, two Availability Zones, ELB health checks, 180 s grace period; running launch template version 2 |
| `asg-notifications.json` | Auto Scaling launch / terminate / failure notifications to SNS |
| `load-balancer.json` | Application Load Balancer `cfpb-alb`, internet-facing, two public subnets |
| `listeners.json` | HTTP :80 → forward to `cfpb-flask-tg` |
| `target-group.json` | `cfpb-flask-tg` — HTTP :5000, health check `/healthz` every 30 s, timeout 10 s, 2 successes = healthy, 3 failures = unhealthy, success codes 200,404 (see note below) |
| `rds.json` | RDS PostgreSQL `cfpb-db` — db.t4g.micro, private, not publicly accessible, KMS-encrypted, automated backups |
| `db-subnet-group.json` | DB subnet group spanning both private subnets (ready for Multi-AZ) |
| `s3-bucket-policy.json` | Deny any request not using HTTPS |
| `s3-encryption.json` | SSE-S3 encryption at rest with Bucket Key |
| `s3-public-access-block.json` | Block Public Access fully enabled |
| `cloudwatch-alarms.json` | `cfpb-rds-cpu-high` (RDS CPU > 80%), `cfpb-flask-cpu-high` (web server CPU > 70%), `cfpb-etl-status-check` (ETL instance status check) → SNS `cfpb-alerts`; all tested |
| `cloudwatch-dashboard.json` | Dashboard `cfpb-platform-monitoring` (RDS CPU / connections / free storage, ETL CPU, alarm status) |
| `sns-topic.json` | Topic `cfpb-alerts` used by alarms and Auto Scaling |

**Health check change (2026-12-11).** The health check originally requested the dashboard home page `/`, which runs a large database query on every request. After a Learner Lab restart the database was slow, the query hit the app's 10-second statement timeout, health checks failed, and Auto Scaling repeatedly replaced healthy web servers — which added even more query load. The health check now requests `/healthz`, a path the app answers instantly with 404 without touching the database, and 404 is accepted as healthy. This confirms the web server is running without loading the database. Production improvement: add a dedicated `/health` route that returns 200.

Not included: application code (submitted separately by each owner), data, and credentials.
Learner Lab note: IAM roles cannot be created, so all compute uses the provided LabRole / LabInstanceProfile.
