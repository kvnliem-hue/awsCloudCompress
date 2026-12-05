# CloudCompress: Project Brief for AI Coding Agents

> Put this file in the repo root. For Claude Code, save a copy as `CLAUDE.md`. For Antigravity or other agents, save a copy as `AGENTS.md`, or paste it as the first message.

## 1. What we're building

CloudCompress is a cloud-to-cloud video compression app for a university cloud computing course (Group H, 3 students).

**Full vision:** a user signs in with Google and picks a Google Drive folder. AWS compresses every video in it with ffmpeg and replaces each original in Drive, in place, with the smaller version. The user never downloads anything to their own computer.

**Current goal: 25% milestone (this is the only scope right now).**
Prove the core pipeline works inside AWS:

> A video in S3 → a job is triggered → a container on AWS compresses it with ffmpeg → the smaller file is written back to S3 → the status is recorded in DynamoDB as `DONE`.

Google Drive, OAuth, API Gateway, Lambda, SNS and any UI are **out of scope** for this milestone. Don't build them yet, but keep the code easy to extend toward them (see section 9).

## 2. Hard constraints (must follow)

| Constraint | Detail |
|---|---|
| **AWS environment** | AWS Academy **Learner Lab**. You **cannot create IAM roles or users**. Use the existing `LabRole` (ARN `arn:aws:iam::<ACCOUNT_ID>:role/LabRole`) and `LabInstanceProfile` everywhere. |
| **Region** | `us-east-1` (Learner Lab usually allows only us-east-1 / us-west-2). |
| **Budget** | About **$25 USD** of credit in total. The 25% milestone should cost **under $2**. |
| **No NAT Gateway** | Never create one. Run compute in a **public subnet** of the default VPC with a public IP. |
| **No idle compute** | Batch compute environment `minvCpus = 0`. Use Spot if it's allowed. Use a small instance type (`c5.large` / `c5.xlarge`, or Fargate 2 vCPU / 4 GB). |
| **Secrets** | Never commit AWS keys, `.env` files or credentials. Learner Lab credentials are temporary and are pasted into `~/.aws/credentials` per session. |
| **Sessions** | Lab sessions expire after a few hours, so the setup must be easy to redeploy or resume. |
| **Service availability** | If AWS Batch is blocked in Learner Lab, fall back to **ECS Fargate `RunTask`** with the same container. The worker must not depend on Batch-specific features. |

## 3. Repository structure

Folders are named **by function, not by person**.

```
cloudcompress/
├── README.md              # overview, setup, how to run, team ownership table
├── PROJECT_BRIEF.md       # this file
├── .gitignore             # .env, *credentials*, __pycache__/, .aws-sam/, *.mp4, *.mov, samples/
├── .github/CODEOWNERS     # folder → owner GitHub usernames
├── docs/
│   ├── contracts.md       # shared data formats (section 4)
│   └── architecture.md    # diagram + explanation for the report
├── worker/                # MILESTONE FOCUS
│   ├── Dockerfile
│   ├── requirements.txt   # boto3
│   ├── worker.py          # entrypoint
│   ├── compress.py        # ffmpeg wrapper + size check
│   ├── storage.py         # S3 download/upload (later: drive_client.py)
│   ├── status.py          # DynamoDB status updates
│   └── test_local.sh      # run on a sample video with no AWS
├── infra/
│   ├── setup.sh           # create S3 bucket, DynamoDB table, ECR repo, Batch resources via AWS CLI
│   ├── submit_job.sh      # upload a sample video + submit one job
│   └── teardown.sh        # delete EVERYTHING created (cost safety)
└── api/                   # placeholder only for now (README describing future scan Lambda + API)
```

Team ownership (fill in names): **A** = repo, docs, DynamoDB, report · **B** = `worker/` · **C** = `infra/`, ECR, Batch, S3.

## 4. Contracts (`docs/contracts.md`)

**DynamoDB table `cloudcompress-jobs`** (on-demand billing)
- Partition key: `jobId` (String). Sort key: `fileId` (String).
- Attributes: `fileName`, `status`, `originalSize` (bytes), `newSize` (bytes), `error`, `updatedAt` (ISO 8601).
- `status` values: `QUEUED` → `RUNNING` → `DONE` | `SKIPPED` (output not smaller) | `FAILED`.

**S3 bucket `cloudcompress-<accountid>`**
- `input/<jobId>/<fileName>`: original videos
- `output/<jobId>/<fileName>`: compressed videos
- Lifecycle rule: delete all objects after **1 day**.

**Worker environment variables**
| Var | Example | Notes |
|---|---|---|
| `JOB_ID` | `job-001` | |
| `FILE_ID` | `sample1` | later becomes the Google Drive file ID |
| `INPUT_KEY` | `input/job-001/sample1.mp4` | |
| `BUCKET` | `cloudcompress-123456789012` | |
| `TABLE` | `cloudcompress-jobs` | |
| `PROVIDER` | `s3` | later: `google` |
| `CRF` | `28` | optional, default 28 |
| `PRESET` | `veryfast` | optional, default veryfast |

## 5. Worker spec (`worker/`)

**Dockerfile:** `python:3.12-slim` + `apt-get install -y --no-install-recommends ffmpeg` + `pip install boto3`. Entrypoint `python worker.py`. Keep the image small.

**`worker.py` flow:**
1. Read the env vars and set the DynamoDB item to `RUNNING` (create the item if it's missing).
2. Download `INPUT_KEY` from S3 to `/tmp/in.<ext>`.
3. Compress:
   `ffmpeg -y -i in.mp4 -c:v libx264 -crf 28 -preset veryfast -c:a aac -b:a 128k -movflags +faststart out.mp4`
4. If `out` is smaller than `in`: upload it to `output/<jobId>/<fileName>` and set the status to `DONE` with both sizes. Otherwise set it to `SKIPPED` and upload nothing.
5. On any exception: set `FAILED` with the error message, then exit non-zero.
6. Log clearly (sizes, % saved, duration) to stdout so the logs show up in CloudWatch.

**Design for later extension:** put download and upload behind a small interface in `storage.py` (`download(src) -> path`, `upload(path, dest)`), chosen by `PROVIDER`. Later a `google` provider will download from Drive and **replace the file in place** with Drive API `files.update` (media upload).

**`test_local.sh`:** builds the image and runs ffmpeg on `samples/test.mp4` with a local mode (`PROVIDER=local`, no S3 or DynamoDB) so the worker can be debugged at zero cost.

## 6. Infra spec (`infra/`)

Use plain **AWS CLI bash scripts** (simplest option in Learner Lab; no IAM role creation needed). Every script must be **idempotent** where practical and must use `LabRole` / `LabInstanceProfile`.

`setup.sh` creates:
- the S3 bucket and its 1-day lifecycle rule
- the DynamoDB table (PAY_PER_REQUEST)
- the ECR repo `cloudcompress-worker`, then builds and pushes the image
- the Batch compute environment (managed, EC2 Spot or Fargate, `minvCpus 0`, default VPC public subnets, `LabInstanceProfile` / `LabRole`), the job queue `cloudcompress-queue` and the job definition `cloudcompress-worker` (2 vCPU, 4 GB)

`submit_job.sh <video-file>`: uploads the file to `input/`, writes a `QUEUED` item to DynamoDB, submits a Batch job with the env vars, and prints the job ID plus the command to watch it.

`teardown.sh`: deletes the job queue, compute environment, job definition, ECR repo (with images), the S3 bucket (emptied first) and the DynamoDB table.

## 7. Acceptance criteria for the 25% milestone

- [ ] `worker/test_local.sh` compresses a sample video locally and prints the before and after sizes.
- [ ] Image pushed to ECR.
- [ ] `infra/submit_job.sh samples/test.mp4` runs a job on AWS that finishes successfully.
- [ ] The compressed file appears in `s3://…/output/…` and is smaller than the input.
- [ ] The DynamoDB item shows `status = DONE` with `originalSize` and `newSize`.
- [ ] `infra/teardown.sh` removes everything.
- [ ] README explains setup, running and teardown; `docs/architecture.md` has the diagram and an explanation for the report.

## 8. Cost rules for the agent

- Test with **short clips (10–30 s)**.
- Never leave compute running. Verify `minvCpus = 0`.
- Never create NAT Gateways, load balancers, Elastic IPs or RDS.
- Prefer local testing over AWS runs while debugging.
- Remind the user to run `teardown.sh` after the demo.

## 9. Future scope (do NOT build now; context only)

```
User → Google OAuth → API Gateway → Lambda "scan" (lists videos in a Drive folder via Drive API,
writes QUEUED items to DynamoDB, submits 1 Batch job per video) → worker (PROVIDER=google:
download from Drive → ffmpeg → replace original in place via files.update if smaller)
→ DynamoDB status → SNS notification when the job finishes.
```

Important design decision: a **public share link is read-only**, so writing back to Drive requires **OAuth** (Drive API scope `https://www.googleapis.com/auth/drive`). The refresh token will be stored in Secrets Manager or SSM.

## 10. How the agent should work

- Start with `worker/` and get `test_local.sh` passing before touching AWS.
- Then `infra/setup.sh` → `submit_job.sh` → verify → `teardown.sh`.
- Keep the code simple and readable; this is a student project that will be explained in a report.
- Ask before running anything that creates AWS resources or costs money.
