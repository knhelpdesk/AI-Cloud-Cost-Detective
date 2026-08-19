import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";
import { ApiError, apiFetch } from "../lib/api";
import type { HistoryItem } from "../types";

function formatDate(dateValue: string) {
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(dateValue));
}

export default function History() {
  const navigate = useNavigate();
  const { logout, token } = useAuth();

  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function loadHistory() {
      if (!token) {
        return;
      }

      setIsLoading(true);
      setError(null);

      try {
        const response = await apiFetch<{ history: HistoryItem[] }>("/api/history", { token });
        if (!cancelled) {
          setHistory(response.history);
        }
      } catch (err) {
        if (cancelled) {
          return;
        }

        if (err instanceof ApiError && err.status === 401) {
          logout();
          navigate("/login");
          return;
        }

        const message = err instanceof ApiError ? err.message : "Unable to load analysis history.";
        setError(message);
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    }

    loadHistory();

    return () => {
      cancelled = true;
    };
  }, [logout, navigate, token]);

  function openReport(item: HistoryItem) {
    if (!item.analysis_result || item.status !== "complete" || !("analysis" in item.analysis_result)) {
      return;
    }

    window.sessionStorage.setItem(`analysis:${item.id}`, JSON.stringify(item.analysis_result));
    navigate(`/report/${item.id}`, {
      state: {
        analysis: item.analysis_result,
      },
    });
  }

  return (
    <div className="space-y-8">
      <section className="panel p-8 sm:p-10">
        <p className="eyebrow">Analysis History</p>
        <h1 className="mt-4 font-display text-4xl font-semibold text-white">Your saved AWS optimization runs</h1>
        <p className="mt-4 max-w-3xl text-base leading-7 text-slate-300">
          Every completed analysis is stored in PostgreSQL so you can revisit findings, compare
          savings opportunities across accounts, and keep a running log of AWS cost decisions.
        </p>
      </section>

      {error ? (
        <div className="rounded-3xl border border-signal-red/30 bg-signal-red/10 px-5 py-4 text-sm text-rose-200">
          {error}
        </div>
      ) : null}

      {isLoading ? (
        <section className="panel p-8 text-sm text-slate-400">Loading analysis history...</section>
      ) : history.length === 0 ? (
        <section className="panel p-8 text-sm text-slate-400">
          No analyses have been saved yet. Connect an AWS account and run your first scan from the dashboard.
        </section>
      ) : (
        <section className="grid gap-5">
          {history.map((item) => {
            const isComplete = item.status === "complete" && item.analysis_result && "analysis" in item.analysis_result;

            return (
              <article
                key={item.id}
                className="panel flex flex-col gap-5 p-6 lg:flex-row lg:items-center lg:justify-between"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-3">
                    <h2 className="font-display text-2xl font-semibold text-white">
                      {item.account_name ?? item.aws_account_id ?? "Unassigned account"}
                    </h2>
                    <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs uppercase tracking-[0.18em] text-slate-300">
                      {item.status}
                    </span>
                  </div>
                  <p className="mt-2 text-sm text-slate-400">{formatDate(item.created_at)}</p>
                  <div className="mt-5 flex flex-wrap gap-3 text-sm text-slate-200">
                    <span className="rounded-2xl border border-white/10 bg-white/5 px-3 py-2">
                      Account: {item.aws_account_id ?? "N/A"}
                    </span>
                    <span className="rounded-2xl border border-white/10 bg-white/5 px-3 py-2">
                      Region: {item.region ?? "N/A"}
                    </span>
                    <span className="rounded-2xl border border-white/10 bg-white/5 px-3 py-2">
                      {item.resources_scanned} resources scanned
                    </span>
                    <span className="rounded-2xl border border-white/10 bg-white/5 px-3 py-2">
                      {item.issues_found} issues found
                    </span>
                    <span className="rounded-2xl border border-white/10 bg-white/5 px-3 py-2">
                      Estimated savings: {item.estimated_savings ?? "Pending"}
                    </span>
                  </div>
                </div>

                <button
                  type="button"
                  className="btn-secondary self-start lg:self-center"
                  onClick={() => openReport(item)}
                  disabled={!isComplete}
                >
                  {isComplete ? "Open Report" : "Report Unavailable"}
                </button>
              </article>
            );
          })}
        </section>
      )}
    </div>
  );
}
