export type AuthUser = {
  id: string;
  email: string;
  created_at: string;
};

export type AuthResponse = {
  token: string;
  user: AuthUser;
};

export type AwsAccount = {
  id: string;
  user_id: string;
  account_id: string;
  account_name: string;
  role_arn: string;
  external_id: string | null;
  created_at: string;
};

export type AwsRegion = {
  name: string;
  opt_in_status: string;
};

export type AwsActiveService = {
  service_name: string;
  unblended_cost: number;
  unit: string;
};

export type AwsResource = {
  account_id: string;
  account_name: string;
  service: string;
  resource_type: string;
  resource_id: string | null;
  name: string | null;
  region: string;
  configuration: Record<string, unknown>;
  tags: Record<string, string>;
};

export type AnalysisIssue = {
  title: string;
  issue_type:
    | "over-provisioned"
    | "unused"
    | "misconfigured"
    | "orphaned"
    | "storage-inefficiency"
    | "optimization-opportunity";
  severity: "high" | "medium" | "low";
  account_id: string;
  region: string;
  service: string;
  resource_name: string;
  resource_type: string;
  finding: string;
  recommendation: string;
  estimated_monthly_savings_usd: number | null;
  fix_command: string | null;
};

export type EstimatedSavings = {
  currency: string;
  estimated_monthly_savings_range_usd: string;
  confidence: "high" | "medium" | "low";
  basis: string;
};

export type ActionableFixCommand = {
  title: string;
  command: string;
  reason: string;
  risk_level: "low" | "medium" | "high";
};

export type AnalysisDetails = {
  model: string;
  summary: string;
  issues: AnalysisIssue[];
  estimated_savings: EstimatedSavings;
  actionable_fix_commands: ActionableFixCommand[];
};

export type AnalysisResponse = {
  analysis_id: string;
  account_id: string;
  account_name: string;
  region: string;
  active_services: AwsActiveService[];
  scanned_services: string[];
  warnings: string[];
  resource_count: number;
  resources: AwsResource[];
  analysis: AnalysisDetails;
};

export type HistoryItem = {
  id: string;
  user_id: string;
  aws_account_id: string | null;
  account_name: string | null;
  region: string | null;
  resources_scanned: number;
  issues_found: number;
  estimated_savings: string | null;
  analysis_result: AnalysisResponse | { error: string } | null;
  status: string;
  created_at: string;
};

export type ProgressEvent = {
  analysis_id: string;
  message: string;
  status: "running" | "complete" | "failed" | string;
};

export type ApiErrorDetail = {
  error?: string;
  message?: string;
};
