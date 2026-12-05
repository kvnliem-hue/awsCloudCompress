# api/ (future, not built yet)

This folder will hold the user-facing part of CloudCompress, after the 25% milestone:

- **Google OAuth** sign-in, so the app may read and replace files in the user's Drive (scope `https://www.googleapis.com/auth/drive`). The refresh token goes to Secrets Manager or SSM Parameter Store.
- **API Gateway** endpoint where the user picks a Google Drive folder.
- **"scan" Lambda** that lists the videos in that folder with the Drive API, writes a `QUEUED` item per video to DynamoDB and submits one AWS Batch job per video (`PROVIDER=google`).
- **SNS** notification when all videos of a job are finished.

See [../docs/architecture.md](../docs/architecture.md) for the diagram and [../docs/contracts.md](../docs/contracts.md) for the data formats.
