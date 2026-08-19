# AI Cloud Cost Detective

An AI-powered AWS cost investigation tool for multi-account environments. It connects to one or more AWS accounts through cross-account IAM roles, uses Cost Explorer to identify active billed services, scans only the relevant resources in a selected region, and produces AI-assisted cost optimization findings with actionable AWS CLI commands.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React (Vite + TypeScript + Tailwind) |
| Backend | Python (FastAPI) |
| Auth | Custom JWT Auth (`bcrypt` + `PyJWT`) |
| Cloud Data | AWS CLI + AWS STS + AWS Cost Explorer |
| Cloud Scope | Multi-account AWS |
| AI Analysis | OpenAI API |
| Database | PostgreSQL |
| Live Updates | FastAPI WebSocket |

## Core Flow

1. User signs up or logs in
2. User connects one or more AWS accounts by storing account metadata and a cross-account role ARN
3. User selects an AWS account and region
4. Backend assumes the configured IAM role with `sts:AssumeRole`
5. Backend uses Cost Explorer to identify active billed services for the selected account
6. Backend scans only the relevant resources for those active services
7. OpenAI generates a structured savings report with issues, severity, and AWS CLI fixes
8. Analysis history is stored in PostgreSQL and streamed live to the frontend over WebSocket

## What It Detects

- Over-provisioned EC2, RDS, ECS, EKS, and ElastiCache resources
- Unused or orphaned infrastructure such as unattached EBS volumes or unassociated Elastic IPs
- Storage inefficiencies in services like S3 and DynamoDB
- Misconfigurations and pricing-tier mismatches
- Cost optimization opportunities with actionable AWS CLI follow-up commands

## Prerequisites

- AWS CLI installed and available on the machine or container running the backend
- Base AWS credentials configured locally via `aws configure`, environment variables, or an equivalent credential source
- One or more target AWS accounts with a readable cross-account IAM role
- Cost Explorer enabled and accessible for the selected account scope
- PostgreSQL database
- OpenAI API key
- Python 3.10+
- Node.js 18+

## Required AWS Access

The operator credentials used by the backend need permission to:

- call `sts:AssumeRole` on each configured target role
- query Cost Explorer with `ce:GetCostAndUsage`
- read the AWS services you want scanned, such as:
  - `ec2:Describe*`
  - `rds:Describe*`
  - `rds:ListTagsForResource`
  - `s3:ListAllMyBuckets`
  - `s3:GetBucketLocation`
  - `s3:GetBucketTagging`
  - `elasticloadbalancing:Describe*`
  - `lambda:ListFunctions`
  - `lambda:ListTags`
  - `ecs:ListClusters`
  - `ecs:DescribeClusters`
  - `ecs:ListTagsForResource`
  - `eks:ListClusters`
  - `eks:DescribeCluster`
  - `dynamodb:ListTables`
  - `dynamodb:DescribeTable`
  - `dynamodb:ListTagsOfResource`
  - `elasticache:DescribeCacheClusters`
  - `elasticache:ListTagsForResource`

## Environment Variables

Create `backend/.env` from `backend/.env.example` and set:

```text
OPENAI_API_KEY=<your-openai-api-key>
DATABASE_URL=postgresql://username:password@hostname:5432/database_name
JWT_SECRET=<long-random-secret>
CORS_ORIGINS=http://localhost:5173
AWS_PROFILE=default
```

`AWS_PROFILE` is optional. Use it when your base AWS credentials come from a named AWS CLI profile.

## Local Development

### Backend

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

## Notes On Deployment

This backend shells out to the AWS CLI, so your deployment target must include:

- the AWS CLI binary
- base AWS credentials or an equivalent machine identity
- network access to AWS APIs

If you deploy this app to a platform such as Azure App Service, use a runtime or custom container image that includes AWS CLI and your chosen credential strategy.

## Reference Docs

- [Architecture.MD](./Architecture.MD)
- [RequestFlow.MD](./RequestFlow.MD)
