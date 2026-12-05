# Contracts

The shared data formats every part of CloudCompress agrees on. The worker (`worker/`) and the infrastructure scripts (`infra/`) must both follow this file. If something here needs to change, change it here first and tell the team.

## Region and naming

| Thing | Value |
|---|---|
| Region | `us-east-1` |
| S3 bucket | `cloudcompress-<accountid>` (e.g. `cloudcompress-123456789012`) |
| DynamoDB table | `cloudcompress-jobs` |
| ECR repository | `cloudcompress-worker` |
| Batch job queue | `cloudcompress-queue` |
| Batch job definition | `cloudcompress-worker` |
| IAM | Existing `LabRole` / `LabInstanceProfile` only (Learner Lab cannot create IAM roles) |

## S3 bucket `cloudcompress-<accountid>`

| Prefix | Contents |
|---|---|
| `input/<jobId>/<fileName>` | Original videos |
| `output/<jobId>/<fileName>` | Compressed videos (same file name as the input) |

- Lifecycle rule: delete all objects after **1 day** (cost safety).
- Public access stays blocked. Compute reads and writes through `LabRole`.

Example: `input/job-001/test.mp4` → `output/job-001/test.mp4`

## DynamoDB table `cloudcompress-jobs`

- Billing: on-demand (`PAY_PER_REQUEST`)
- Partition key: `jobId` (String)
- Sort key: `fileId` (String)

One item per video. A job (`jobId`) can contain many videos (`fileId`).

| Attribute | Type | Description |
|---|---|---|
| `jobId` | String | Job the video belongs to, e.g. `job-001` |
| `fileId` | String | Video ID, e.g. `sample1` (later: the Google Drive file ID) |
| `fileName` | String | Original file name, e.g. `test.mp4` |
| `status` | String | See status values below |
| `originalSize` | Number | Input size in bytes |
| `newSize` | Number | Output size in bytes |
| `error` | String | Error message, only when `FAILED` (or why it was `SKIPPED`) |
| `updatedAt` | String | Last change, ISO 8601 UTC, e.g. `2026-12-05T14:03:22Z` |

### Status values

```
QUEUED ──► RUNNING ──► DONE      compressed file is smaller and was uploaded
                   ├─► SKIPPED   compressed file was not smaller, nothing uploaded
                   └─► FAILED    an error happened, see `error`
```

| Status | Set by | When |
|---|---|---|
| `QUEUED` | `infra/submit_job.sh` | The video is uploaded and the job is submitted |
| `RUNNING` | worker | The container has started (creates the item if missing) |
| `DONE` | worker | Output uploaded; `originalSize` and `newSize` set |
| `SKIPPED` | worker | Output not smaller; both sizes set, nothing uploaded |
| `FAILED` | worker | Any exception; `error` set; container exits non-zero |

### Create the table

```bash
aws dynamodb create-table \
  --table-name cloudcompress-jobs \
  --attribute-definitions AttributeName=jobId,AttributeType=S AttributeName=fileId,AttributeType=S \
  --key-schema AttributeName=jobId,KeyType=HASH AttributeName=fileId,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST \
  --region us-east-1
```

### Delete the table

```bash
aws dynamodb delete-table --table-name cloudcompress-jobs --region us-east-1
```

## Worker environment variables

The worker container is configured only through these variables, so it runs the same way on AWS Batch, ECS Fargate or locally.

| Variable | Example | Required | Notes |
|---|---|---|---|
| `JOB_ID` | `job-001` | yes | |
| `FILE_ID` | `sample1` | yes | Later becomes the Google Drive file ID |
| `INPUT_KEY` | `input/job-001/sample1.mp4` | yes | S3 key of the original |
| `BUCKET` | `cloudcompress-123456789012` | yes (S3) | |
| `TABLE` | `cloudcompress-jobs` | yes (S3) | |
| `PROVIDER` | `s3` | no | `s3` (default), `local` for testing without AWS, later `google` |
| `CRF` | `28` | no | Default `28`. Higher = smaller file, lower quality |
| `PRESET` | `veryfast` | no | Default `veryfast`. Slower presets compress better but cost more compute time |

## ffmpeg settings

```bash
ffmpeg -y -i in.mp4 -c:v libx264 -crf 28 -preset veryfast \
  -c:a aac -b:a 128k -movflags +faststart out.mp4
```

- H.264 video + AAC audio plays everywhere (browsers, phones, Google Drive preview).
- `+faststart` moves the index to the start of the file so it can start playing before it is fully downloaded.
