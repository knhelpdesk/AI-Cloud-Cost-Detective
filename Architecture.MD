## AI Cloud Cost Detective - Architecture

```text
                               ┌──────────────┐
                               │     USER     │
                               └──────┬───────┘
                                      │
                                      ▼
                            ┌───────────────────┐
                            │  REACT FRONTEND   │
                            │                   │
                            │ · Auth UI         │
                            │ · AWS Accounts UI │
                            │ · Dashboard       │
                            │ · Progress View   │
                            │ · Report / History│
                            └────────┬──────────┘
                                     │
                                     ▼
                            ┌───────────────────┐
                            │  PYTHON BACKEND   │
                            │    (FastAPI)      │
                            │                   │
                            │ · JWT Auth        │
                            │ · Account Registry│
                            │ · Analysis API    │
                            │ · WebSocket       │
                            └───┬─────────┬─────┘
                                │         │
                ┌───────────────┘         └───────────────┐
                │                                         │
                ▼                                         ▼
       ┌──────────────────┐                    ┌──────────────────┐
       │   POSTGRESQL     │                    │     OPENAI API   │
       │                  │                    │                  │
       │ · users          │                    │ Cost Analysis    │
       │ · aws_accounts   │                    │ Recommendations  │
       │ · analyses       │                    │ Savings Ideas    │
       └────────┬─────────┘                    └──────────────────┘
                │
                │ stores account links,
                │ history, and results
                ▼
       ┌──────────────────────────────────────────────────────────┐
       │                  AWS MULTI-ACCOUNT LAYER                │
       │                                                          │
       │  Connected AWS Account A     Connected AWS Account B     │
       │  Connected AWS Account C     ...                         │
       └───────────────────────────┬──────────────────────────────┘
                                   │
                                   ▼
                        ┌────────────────────────┐
                        │ AWS STS AssumeRole     │
                        │ Temporary Credentials  │
                        └───────────┬────────────┘
                                    │
                     ┌──────────────┴──────────────┐
                     │                             │
                     ▼                             ▼
          ┌─────────────────────┐      ┌─────────────────────┐
          │ AWS Cost Explorer   │      │  AWS CLI / APIs     │
          │                     │      │                     │
          │ Active billed       │      │ EC2 / RDS / S3      │
          │ services by account │      │ ELB / Lambda / ECS  │
          │ and billing period  │      │ and other active    │
          └──────────┬──────────┘      │ services only       │
                     │                 └──────────┬──────────┘
                     │ cost-driven discovery      │ resource metadata
                     └──────────────┬─────────────┘
                                    ▼
                           ┌───────────────────┐
                           │  FASTAPI          │
                           │ Progress Events   │
                           │ Final Analysis    │
                           └────────┬──────────┘
                                    │
                                    ▼
                           ┌───────────────────┐
                           │  REACT FRONTEND   │
                           │ Final Report      │
                           │ Progress Tracker  │
                           │ History View      │
                           └───────────────────┘
```
