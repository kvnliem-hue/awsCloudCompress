# Architecture

## Goal

CloudCompress compresses videos **cloud to cloud**: the videos never pass through the user's own computer. The full version will compress every video in a Google Drive folder and replace each original with the smaller version. The first milestone (25%) proves the core pipeline inside AWS.

## Milestone 1 (25%): the core pipeline

> A video in S3 → a job is triggered → a container on AWS compresses it with ffmpeg → the smaller file is written back to S3 → the status is recorded in DynamoDB as `DONE`.

```mermaid
flowchart LR
    U[Team member<br/>submit_job.sh] -->|1. upload video| IN[(S3<br/>input/)]
    U -->|2. status QUEUED| DB[(DynamoDB<br/>cloudcompress-jobs)]
    U -->|3. submit job| Q[AWS Batch<br/>job queue]
    Q -->|4. start container| W[Worker container<br/>Python + ffmpeg<br/>from ECR]
    IN -->|5. download| W
    W -->|6. upload if smaller| OUT[(S3<br/>output/)]
    W -->|RUNNING → DONE / SKIPPED / FAILED| DB
    W -->|logs| CW[CloudWatch Logs]
```

### Step by step

1. `infra/submit_job.sh` uploads a video to `s3://cloudcompress-<accountid>/input/<jobId>/<fileName>`.
2. It writes a DynamoDB item with `status = QUEUED`.
3. It submits an AWS Batch job and passes the job details as environment variables (`JOB_ID`, `FILE_ID`, `INPUT_KEY`, ...; see [contracts.md](contracts.md)).
4. Batch starts a container from the `cloudcompress-worker` image in ECR. Compute only exists while a job runs.
5. The worker sets the status to `RUNNING`, downloads the video and compresses it with ffmpeg (H.264, CRF 28, preset veryfast).
6. If the result is smaller, the worker uploads it to `output/<jobId>/<fileName>` and sets `DONE` with both sizes. If not, it sets `SKIPPED` and uploads nothing. On any error it sets `FAILED` with the message.
7. Everything the worker prints goes to CloudWatch Logs, so each run can be checked afterwards.

### Components

| Component | AWS service | Why this choice |
|---|---|---|
| Video storage | **S3** | Cheap, durable, and the natural input/output for batch jobs. A 1-day lifecycle rule deletes test videos automatically. |
| Job status | **DynamoDB** (on-demand) | Serverless, no idle cost, simple key lookups by `jobId` + `fileId`. Pay per request suits a few jobs a day. |
| Container image | **ECR** | Private registry in the same region, Batch pulls from it directly. |
| Compute | **AWS Batch** (Fargate or EC2 Spot) | Built for "run this container until it finishes". `minvCpus = 0` means nothing runs (and nothing costs) when there are no jobs. Spot is up to ~70% cheaper. |
| Compression | **ffmpeg** in a Python container | Industry-standard encoder. The same image runs locally, on Batch and on ECS. |
| Logs | **CloudWatch Logs** | Batch sends container output there automatically. |
| Permissions | Existing **LabRole** | AWS Academy Learner Lab does not allow creating IAM roles. |

### Design decisions

- **Containers instead of Lambda.** Lambda has a 15-minute limit and limited temporary disk space; compressing a long video can exceed both. A container has no time limit and can use as much disk as it needs.
- **One job per video.** Videos are compressed in parallel and one broken file does not stop the others.
- **Only replace when smaller.** Some videos are already well compressed; re-encoding them can make them bigger. The worker compares sizes and keeps the original in that case (`SKIPPED`).
- **Public subnet, no NAT Gateway.** A NAT Gateway costs about $32/month even when idle, which would use our whole budget. Compute runs in the default VPC's public subnets with a public IP instead.
- **Cost control.** Budget is about $25 in total. Nothing runs when idle (`minvCpus = 0`), test clips are short (10–30 s), and `infra/teardown.sh` deletes every resource after a demo.
- **Fallback.** If AWS Batch is blocked in Learner Lab, the same container runs with ECS Fargate `RunTask`. The worker does not depend on any Batch-specific feature.
- **Built to extend.** The worker reads and writes files through a small storage interface chosen by `PROVIDER` (`s3` now, `google` later), so adding Google Drive does not change the compression code.

## Future: the full Google Drive version (not built yet)

```mermaid
flowchart LR
    User -->|sign in| OAuth[Google OAuth]
    User -->|pick folder| API[API Gateway]
    API --> Scan[Lambda: scan<br/>list videos in Drive folder]
    Scan -->|QUEUED items| DB[(DynamoDB)]
    Scan -->|1 job per video| Batch[AWS Batch]
    Batch --> W[Worker<br/>PROVIDER=google]
    W <-->|download / replace in place| Drive[Google Drive API]
    W --> DB
    DB --> SNS[SNS: notify when finished]
```

- The user signs in with Google and picks a Drive folder.
- A "scan" Lambda lists the videos and submits one Batch job per video.
- The worker downloads from Drive and, if the result is smaller, **replaces the original in place** with the Drive API (`files.update`).
- A public share link is read-only, so writing back to Drive requires **OAuth** with the `https://www.googleapis.com/auth/drive` scope. The refresh token will be stored in Secrets Manager or SSM Parameter Store, never in the code.
- SNS sends a notification when the whole job is finished.
