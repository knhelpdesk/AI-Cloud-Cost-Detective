export type AuthUser = {
  id: string;
  email: string;
  created_at: string;
};

export type AuthResponse = {
  token: string;
  user: AuthUser;
};

export type ResourceGroup = {
  id: string;
  name: string;
  location: string;
  tags: Record<string, string>;
};

export type AzureResource = {
  type: string | null;
  name: string | null;
  location: string | null;
  sku: Record<string, unknown> | null;
  tags: Record<string, string>;
};

export type AnalysisIssue = {
  title: string;
  issue_type:
    | "over-provisioned"
    | "unused"
    | "misconfigured"
    | "wrong-pricing-tier"
    | "optimization-opportunity";
  severity: "high" | "medium" | "low";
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
  resource_group: string;
  resource_count: number;
  resources: AzureResource[];
  analysis: AnalysisDetails;
};

export type HistoryItem = {
  id: string;
  user_id: string;
  resource_group: string;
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
