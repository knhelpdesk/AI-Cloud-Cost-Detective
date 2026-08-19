import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import { useAuth } from "../context/AuthContext";
import { ApiError, apiFetch } from "../lib/api";
import type { AnalysisIssue, AnalysisResponse, HistoryItem } from "../types";

function isAnalysisResponse(value: unknown): value is AnalysisResponse {
  return Boolean(
    value &&
      typeof value === "object" &&
      "analysis_id" in value &&
      "account_id" in value &&
      "region" in value &&
      "analysis" in value
  );
}

function severityBadgeClass(severity: AnalysisIssue["severity"]) {
  if (severity === "high") {
    return "badge badge-high";
  }

  if (severity === "medium") {
    return "badge badge-medium";
  }

  return "badge badge-low";
}

function issueTypeLabel(issueType: AnalysisIssue["issue_type"]) {
  return issueType.split("-").join(" ");
}

export default function Report() {
  const location = useLocation();
  const navigate = useNavigate();
  const { analysisId } = useParams();
  const { logout, token } = useAuth();

  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedCommand, setCopiedCommand] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const stateAnalysis = (location.state as { analysis?: AnalysisResponse } | null)?.analysis;

    async function loadAnalysis() {
      if (!analysisId) {
        setError("No analysis id was provided.");
        setIsLoading(false);
        return;
      }

      if (stateAnalysis) {
        window.sessionStorage.setItem(`analysis:${analysisId}`, JSON.stringify(stateAnalysis));
        setAnalysis(stateAnalysis);
        setIsLoading(false);
        return;
      }

      const cached = window.sessionStorage.getItem(`analysis:${analysisId}`);
      if (cached) {
        try {
          const parsed = JSON.parse(cached) as unknown;
          if (isAnalysisResponse(parsed)) {
            setAnalysis(parsed);
            setIsLoading(false);
            return;
          }
        } catch {
          window.sessionStorage.removeItem(`analysis:${analysisId}`);
        }
      }

      if (!token) {
        setError("You need to log in to view this report.");
        setIsLoading(false);
        return;
      }

      try {
        const response = await apiFetch<{ history: HistoryItem[] }>("/api/history", { token });
        const matchingRecord = response.history.find((item) => item.id === analysisId);

        if (cancelled) {
          return;
        }

        if (!matchingRecord || !isAnalysisResponse(matchingRecord.analysis_result)) {
          setError("This report could not be found in your saved history.");
          setIsLoading(false);
          return;
        }

        window.sessionStorage.setItem(`analysis:${analysisId}`, JSON.stringify(matchingRecord.analysis_result));
        setAnalysis(matchingRecord.analysis_result);
      } catch (err) {
        if (cancelled) {
          return;
        }

        if (err instanceof ApiError && err.status === 401) {
          logout();
          navigate("/login");
          return;
        }

        const message = err instanceof ApiError ? err.message : "Unable to load the analysis report.";
        setError(message);
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    }

    loadAnalysis();

    return () => {
      cancelled = true;
    };
  }, [analysisId, location.state, logout, navigate, token]);

  async function copyCommand(command: string) {
    await navigator.clipboard.writeText(command);
    setCopiedCommand(command);
    window.setTimeout(() => setCopiedCommand(null), 1500);
  }

  if (isLoading) {
    return <section className="panel p-8 text-sm text-slate-400">Loading analysis report...</section>;
  }

  if (error || !analysis) {
    return (
      <section className="panel p-8">
        <p className="eyebrow">Report Unavailable</p>
        <h1 className="mt-3 font-display text-3xl font-semibold text-white">We could not load this report.</h1>
        <p className="mt-4 text-sm leading-7 text-slate-300">{error ?? "The requested analysis is missing."}</p>
        <Link to="/history" className="btn-secondary mt-6 inline-flex">
          Back to History
        </Link>
      </section>
    );
  }

  return (
    <div className="space-y-8">
      <section className="panel p-8 sm:p-10">
        <div className="flex flex-col gap-8 xl:flex-row xl:items-start xl:justify-between">
          <div className="max-w-3xl">
            <p className="eyebrow">Analysis Report</p>
            <h1 className="mt-4 font-display text-4xl font-semibold text-white">
              {analysis.account_name}
            </h1>
            <p className="mt-3 text-sm uppercase tracking-[0.18em] text-slate-400">
              {analysis.account_id} · {analysis.region}
            </p>
            <p className="mt-5 text-base leading-7 text-slate-300">{analysis.analysis.summary}</p>
          </div>

          <div className="grid gap-4 sm:grid-cols-3 xl:w-[30rem] xl:grid-cols-1">
            <div className="stat-tile">
              <p className="stat-kicker">Resources Scanned</p>
              <p className="stat-value">{analysis.resource_count}</p>
            </div>
            <div className="stat-tile">
              <p className="stat-kicker">Issues Found</p>
              <p className="stat-value">{analysis.analysis.issues.length}</p>
            </div>
            <div className="stat-tile">
              <p className="stat-kicker">Estimated Savings</p>
              <p className="stat-value">{analysis.analysis.estimated_savings.estimated_monthly_savings_range_usd}</p>
            </div>
          </div>
        </div>
      </section>

      <div className="grid gap-8 xl:grid-cols-[1.1fr_0.9fr]">
        <section className="space-y-5">
          <div className="panel p-6">
            <p className="eyebrow">Issues</p>
            <h2 className="mt-2 font-display text-2xl font-semibold text-white">What needs attention</h2>
          </div>

          {analysis.analysis.issues.length === 0 ? (
            <div className="panel p-6 text-sm text-slate-400">No issues were flagged in this analysis.</div>
          ) : (
            analysis.analysis.issues.map((issue) => (
              <article key={`${issue.account_id}-${issue.resource_name}-${issue.title}`} className="panel p-6">
                <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <div className="flex flex-wrap items-center gap-3">
                      <h3 className="font-display text-2xl font-semibold text-white">{issue.title}</h3>
                      <span className={severityBadgeClass(issue.severity)}>{issue.severity}</span>
                      <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs font-semibold uppercase tracking-[0.18em] text-slate-300">
                        {issueTypeLabel(issue.issue_type)}
                      </span>
                    </div>
                    <p className="mt-2 text-sm text-slate-400">
                      {issue.service} · {issue.resource_name} · {issue.resource_type}
                    </p>
                    <p className="mt-1 text-xs uppercase tracking-[0.18em] text-slate-500">
                      {issue.account_id} · {issue.region}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-sm text-slate-200">
                    Savings: {issue.estimated_monthly_savings_usd ? `$${issue.estimated_monthly_savings_usd}/mo` : "Review needed"}
                  </div>
                </div>

                <p className="mt-5 text-sm leading-7 text-slate-300">{issue.finding}</p>
                <p className="mt-4 text-sm leading-7 text-slate-200">{issue.recommendation}</p>

                {issue.fix_command ? (
                  <div className="mt-5 rounded-3xl border border-white/10 bg-ink-950/80 p-4">
                    <div className="flex items-center justify-between gap-4">
                      <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Suggested AWS CLI</p>
                      <button type="button" className="btn-secondary px-3 py-2 text-xs" onClick={() => copyCommand(issue.fix_command!)}>
                        {copiedCommand === issue.fix_command ? "Copied" : "Copy"}
                      </button>
                    </div>
                    <pre className="mt-3 overflow-x-auto text-sm text-aurora-300">
                      <code>{issue.fix_command}</code>
                    </pre>
                  </div>
                ) : null}
              </article>
            ))
          )}
        </section>

        <section className="space-y-5">
          <div className="panel p-6">
            <p className="eyebrow">Savings Outlook</p>
            <h2 className="mt-2 font-display text-2xl font-semibold text-white">
              {analysis.analysis.estimated_savings.estimated_monthly_savings_range_usd}
            </h2>
            <p className="mt-4 text-sm leading-7 text-slate-300">{analysis.analysis.estimated_savings.basis}</p>
            <div className="mt-4 flex flex-wrap gap-3 text-sm text-slate-200">
              <span className="rounded-2xl border border-white/10 bg-white/5 px-3 py-2">
                Confidence: {analysis.analysis.estimated_savings.confidence}
              </span>
              <span className="rounded-2xl border border-white/10 bg-white/5 px-3 py-2">
                Currency: {analysis.analysis.estimated_savings.currency}
              </span>
            </div>
          </div>

          <div className="panel p-6">
            <p className="eyebrow">Active Services</p>
            <h2 className="mt-2 font-display text-2xl font-semibold text-white">What the scan targeted</h2>
            <div className="mt-6 space-y-3">
              {analysis.active_services.length === 0 ? (
                <div className="rounded-3xl border border-white/10 bg-white/5 p-4 text-sm text-slate-400">
                  Cost Explorer did not report any active billed services for this account and time window.
                </div>
              ) : (
                analysis.active_services.map((service) => (
                  <div key={service.service_name} className="rounded-3xl border border-white/10 bg-white/5 p-4">
                    <div className="flex items-center justify-between gap-4">
                      <p className="text-sm font-semibold text-white">{service.service_name}</p>
                      <span className="rounded-full border border-white/10 bg-ink-900 px-3 py-1 text-xs uppercase tracking-[0.18em] text-slate-300">
                        {service.unit} {service.unblended_cost.toFixed(2)}
                      </span>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="panel p-6">
            <p className="eyebrow">Actionable Commands</p>
            <h2 className="mt-2 font-display text-2xl font-semibold text-white">Ready-to-run follow-ups</h2>
            <div className="mt-6 space-y-4">
              {analysis.analysis.actionable_fix_commands.map((command) => (
                <div key={`${command.title}-${command.command}`} className="rounded-3xl border border-white/10 bg-white/5 p-4">
                  <div className="flex items-start justify-between gap-4">
                    <div>
                      <p className="text-sm font-semibold text-white">{command.title}</p>
                      <p className="mt-2 text-sm leading-7 text-slate-300">{command.reason}</p>
                    </div>
                    <span className="rounded-full border border-white/10 bg-ink-900 px-3 py-1 text-xs uppercase tracking-[0.18em] text-slate-300">
                      {command.risk_level} risk
                    </span>
                  </div>
                  <div className="mt-4 flex justify-end">
                    <button type="button" className="btn-secondary px-3 py-2 text-xs" onClick={() => copyCommand(command.command)}>
                      {copiedCommand === command.command ? "Copied" : "Copy"}
                    </button>
                  </div>
                  <pre className="mt-4 overflow-x-auto rounded-2xl border border-white/10 bg-ink-950/80 p-4 text-sm text-aurora-300">
                    <code>{command.command}</code>
                  </pre>
                </div>
              ))}
            </div>
          </div>

          {analysis.warnings.length > 0 ? (
            <div className="panel p-6">
              <p className="eyebrow">Scan Warnings</p>
              <h2 className="mt-2 font-display text-2xl font-semibold text-white">Partial coverage notes</h2>
              <div className="mt-6 space-y-3">
                {analysis.warnings.map((warning) => (
                  <div key={warning} className="rounded-3xl border border-white/10 bg-white/5 p-4 text-sm leading-7 text-slate-300">
                    {warning}
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}
