# CloudCompress

Cloud-to-cloud video compression on AWS. University cloud computing course, Group H.

**Full vision:** a user signs in with Google and picks a Google Drive folder. AWS compresses every video in it with ffmpeg and replaces each original in Drive, in place, with the smaller version. The user never downloads anything.

**Current milestone (25%):** prove the core pipeline inside AWS:

> A video in S3 → a job is triggered → a container on AWS compresses it with ffmpeg → the smaller file is written back to S3 → the status is recorded in DynamoDB as `DONE`.

- Architecture and design decisions: [docs/architecture.md](docs/architecture.md)
- Data formats (S3 paths, DynamoDB table, worker variables): [docs/contracts.md](docs/contracts.md)

## Team

| Role | Member | Owns |
|---|---|---|
| A | _name_ | Repository, docs, DynamoDB, report |
| B | _name_ | `worker/` (container, ffmpeg) |
| C | _name_ | `infra/` (S3, ECR, AWS Batch, scripts) |

## Repository structure

```
├── README.md
├── PROJECT_BRIEF.md     full project brief and acceptance criteria
├── docs/
│   ├── contracts.md     shared data formats
│   └── architecture.md  diagrams and design decisions
├── worker/              Docker image: Python + ffmpeg
├── infra/               AWS CLI scripts: setup, submit job, teardown
└── api/                 future Google Drive / API part (not built yet)
```

## Progress

| Part | Status |
|---|---|
| Compression with ffmpeg (size check, output validation) | ✅ Works locally and on EC2 |
| Docker image | ✅ Builds and runs |
| Docs, contracts, architecture | ✅ Done |
| Worker reads env vars, S3 download/upload, DynamoDB status | ⏳ In progress |
| `infra/setup.sh`, `submit_job.sh`, `teardown.sh` (S3, ECR, Batch) | ⏳ Not started |
| Google Drive, OAuth, API | 🔜 After the milestone |

## Prerequisites

- An **AWS Academy Learner Lab** session (region `us-east-1`). Learner Lab cannot create IAM roles, so everything uses the existing `LabRole` / `LabInstanceProfile`.
- **AWS CLI v2** with the temporary Learner Lab credentials pasted into `~/.aws/credentials` (AWS Details → AWS CLI → Show). They expire with the session.
- **Docker**
- A short test video (10–30 seconds) in `samples/`. Videos are ignored by git.

**Never commit credentials** (`.env`, `credentials`, `*.pem`). They are listed in `.gitignore`.

## Run the worker locally (no AWS, no cost)

```bash
docker build -t cloudcompress-worker worker
mkdir -p /tmp/data && cp samples/test.mp4 /tmp/data/in.mp4
docker run --rm -v /tmp/data:/data cloudcompress-worker /data/in.mp4 /data/out.mp4
```

The last line is a JSON summary with `status` (`SUCCEEDED`, `SKIPPED` or `FAILED`), both sizes and `savedPercent`. Optional: `--crf 28 --preset veryfast` after the file names.

## Run it on AWS (current demo)

Until the Batch scripts are ready, the container runs on an EC2 instance:

1. **S3:** create the bucket `cloudcompress-<accountid>` and upload the video to `input/job-001/test.mp4`.
2. **EC2:** launch a `t3.small` (or bigger) Amazon Linux 2023 instance in the default VPC with a public IP and IAM instance profile **`LabInstanceProfile`**. Connect with EC2 Instance Connect.
3. **On the instance:**
   ```bash
   sudo dnf install -y docker git && sudo systemctl start docker
   git clone https://github.com/kvnliem-hue/awsCloudCompress.git && cd awsCloudCompress
   sudo docker build -t cloudcompress-worker worker
   B=s3://cloudcompress-<accountid>
   mkdir -p /tmp/data
   aws s3 cp $B/input/job-001/test.mp4 /tmp/data/in.mp4
   sudo docker run --rm -v /tmp/data:/data cloudcompress-worker /data/in.mp4 /data/out.mp4
   aws s3 cp /tmp/data/out.mp4 $B/output/job-001/test.mp4
   aws s3 ls $B --recursive --human-readable
   ```

## Run the full milestone pipeline (once `infra/` is ready)

```bash
./infra/setup.sh                       # S3 bucket, DynamoDB table, ECR image, Batch
./infra/submit_job.sh samples/test.mp4 # upload + QUEUED + submit Batch job
# check: output file in s3://cloudcompress-<accountid>/output/...
#        DynamoDB item with status = DONE, originalSize, newSize
./infra/teardown.sh                    # delete everything
```

## Cost rules

Budget is about **$25** for the whole project; this milestone should cost under **$2**.

- **Always clean up after a demo.** Stop or terminate EC2 instances, and run `infra/teardown.sh` once it exists.
- Never create NAT Gateways, load balancers, Elastic IPs or RDS.
- AWS Batch uses `minvCpus = 0`, so nothing runs while there are no jobs.
- Test with short clips (10–30 s). The S3 bucket deletes objects after 1 day.
