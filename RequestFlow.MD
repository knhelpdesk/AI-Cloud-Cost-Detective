## AI Cloud Cost Detective - Request Flow

```text
①  User ─·─·─► React ─·─·─► FastAPI Auth ─·─·─► JWT (PostgreSQL)

②  User connects one or more AWS accounts
    React ─·─·─► FastAPI ─·─·─► aws_accounts table

③  User selects AWS account + region
    React ─·─·─► FastAPI Analyze API

④  Python backend ─·─·─► AWS STS AssumeRole
    Temporary credentials are created for the selected account

⑤  Python backend ─·─·─► AWS Cost Explorer
    Detects active billed services for the selected account

⑥  Python backend ─·─·─► AWS CLI / Service APIs
    Queries only the active services in the selected region

⑦  Python backend ─·─·─► FastAPI WebSocket ─·─·─► React
    Streams live analysis progress

⑧  Python backend ─·─·─► OpenAI API
    Generates cost findings, savings estimates, and fix commands

⑨  Python backend ─·─·─► PostgreSQL
    Stores full analysis history and results

⑩  React ◄·─·─·─ Final report with issues, savings, and actions
```
