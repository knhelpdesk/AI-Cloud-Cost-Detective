import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import ProgressTracker from "../components/ProgressTracker";
import { useAuth } from "../context/AuthContext";
import { ApiError, apiFetch, buildWebSocketUrl } from "../lib/api";
import type { AnalysisResponse, AwsAccount, AwsRegion, ProgressEvent } from "../types";

export default function Dashboard() {
  const navigate = useNavigate();
  const { logout, token, user } = useAuth();

  const [accounts, setAccounts] = useState<AwsAccount[]>([]);
  const [regions, setRegions] = useState<AwsRegion[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState("");
  const [selectedRegion, setSelectedRegion] = useState("");
  const [progressEvents, setProgressEvents] = useState<ProgressEvent[]>([]);
  const [connectionState, setConnectionState] = useState("idle");
  const [analysisResult, setAnalysisResult] = useState<AnalysisResponse | null>(null);
  const [isLoadingAccounts, setIsLoadingAccounts] = useState(true);
  const [isLoadingRegions, setIsLoadingRegions] = useState(false);
  const [isRunningAnalysis, setIsRunningAnalysis] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function loadAccounts() {
      if (!token) {
        return;
      }

      setIsLoadingAccounts(true);
      setError(null);

      try {
        const response = await apiFetch<{ accounts: AwsAccount[] }>("/api/accounts", {
          token,
        });

        if (cancelled) {
          return;
        }

        setAccounts(response.accounts);
        if (response.accounts.length > 0) {
          setSelectedAccountId((currentAccountId) => currentAccountId || response.accounts[0].account_id);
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

        const message = err instanceof ApiError ? err.message : "Unable to load connected AWS accounts.";
        setError(message);
      } finally {
        if (!cancelled) {
          setIsLoadingAccounts(false);
        }
      }
    }

    loadAccounts();

    return () => {
      cancelled = true;
    };
  }, [logout, navigate, token]);

  useEffect(() => {
    let cancelled = false;

    async function loadRegions() {
      if (!token || !selectedAccountId) {
        setRegions([]);
        setSelectedRegion("");
        return;
      }

      setIsLoadingRegions(true);
      setError(null);

      try {
        const response = await apiFetch<{ regions: AwsRegion[] }>(
          `/api/regions?account_id=${encodeURIComponent(selectedAccountId)}`,
          { token }
        );

        if (cancelled) {
          return;
        }

        setRegions(response.regions);
        if (response.regions.length > 0) {
          setSelectedRegion((currentRegion) =>
            response.regions.some((region) => region.name === currentRegion)
              ? currentRegion
              : response.regions[0].name
          );
        } else {
          setSelectedRegion("");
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

        const message = err instanceof ApiError ? err.message : "Unable to load AWS regions.";
        setError(message);
        setRegions([]);
        setSelectedRegion("");
      } finally {
        if (!cancelled) {
          setIsLoadingRegions(false);
        }
      }
    }

    loadRegions();

    return () => {
      cancelled = true;
    };
  }, [logout, navigate, selectedAccountId, token]);

  const selectedAccount = accounts.find((account) => account.account_id === selectedAccountId) ?? null;

  async function handleRunAnalysis() {
    if (!token || !selectedAccountId || !selectedRegion || isRunningAnalysis) {
      return;
    }

    const analysisId = window.crypto.randomUUID();
    const socket = new WebSocket(buildWebSocketUrl(analysisId, token));

    setError(null);
    setAnalysisResult(null);
    setProgressEvents([]);
    setConnectionState("connecting");
    setIsRunningAnalysis(true);

    socket.onopen = () => {
      setConnectionState("live");
      socket.send("subscribe");
    };

    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data) as ProgressEvent;
      setProgressEvents((currentEvents) => [...currentEvents, payload]);

      if (payload.status === "complete") {
        setConnectionState("complete");
      }

      if (payload.status === "failed") {
        setConnectionState("failed");
      }
    };

    socket.onerror = () => {
      setConnectionState("error");
    };

    socket.onclose = () => {
      setConnectionState((currentState) =>
        currentState === "complete" || currentState === "failed" ? currentState : "closed"
      );
    };

    try {
      const result = await apiFetch<AnalysisResponse>("/api/analyze", {
        method: "POST",
        token,
        body: {
          account_id: selectedAccountId,
          region: selectedRegion,
          analysis_id: analysisId,
        },
      });

      window.sessionStorage.setItem(`analysis:${result.analysis_id}`, JSON.stringify(result));
      setAnalysisResult(result);
      navigate(`/report/${result.analysis_id}`, {
        state: {
          analysis: result,
        },
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        logout();
        navigate("/login");
        return;
      }

      const message = err instanceof ApiError ? err.message : "Unable to complete the analysis.";
      setError(message);
    } finally {
      setIsRunningAnalysis(false);
      window.setTimeout(() => socket.close(), 300);
    }
  }

  return (
    <div className="space-y-8">
      <section className="panel overflow-hidden p-8 sm:p-10">
        <div className="grid gap-8 lg:grid-cols-[1.15fr_0.85fr]">
          <div>
            <p className="eyebrow">Mission Control</p>
            <h1 className="mt-4 max-w-2xl font-display text-4xl font-semibold leading-tight text-white sm:text-5xl">
              Run focused AWS cost investigations across every connected account.
            </h1>
            <p className="mt-5 max-w-2xl text-base leading-7 text-slate-300">
              Authenticated as {user?.email}. Choose an AWS account, lock in the target region, stream
              live backend progress, and jump into an AI-generated optimization report.
            </p>
          </div>

          <div className="rounded-[2rem] border border-white/10 bg-white/5 p-6 shadow-glow">
            <p className="eyebrow">Run Analysis</p>
            <div className="mt-6 space-y-5">
              <label className="field-group">
                <span className="field-label">AWS Account</span>
                <select
                  className="field-input"
                  value={selectedAccountId}
                  onChange={(event) => setSelectedAccountId(event.target.value)}
                  disabled={isLoadingAccounts || accounts.length === 0 || isRunningAnalysis}
                >
                  {accounts.length === 0 ? (
                    <option value="">
                      {isLoadingAccounts ? "Loading connected accounts..." : "No AWS accounts connected"}
                    </option>
                  ) : null}
                  {accounts.map((account) => (
                    <option key={account.id} value={account.account_id}>
                      {account.account_name} · {account.account_id}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field-group">
                <span className="field-label">AWS Region</span>
                <select
                  className="field-input"
                  value={selectedRegion}
                  onChange={(event) => setSelectedRegion(event.target.value)}
                  disabled={
                    !selectedAccountId || isLoadingRegions || regions.length === 0 || isRunningAnalysis
                  }
                >
                  {regions.length === 0 ? (
                    <option value="">
                      {selectedAccountId
                        ? isLoadingRegions
                          ? "Loading account regions..."
                          : "No enabled regions found"
                        : "Select an AWS account first"}
                    </option>
                  ) : null}
                  {regions.map((region) => (
                    <option key={region.name} value={region.name}>
                      {region.name}
                    </option>
                  ))}
                </select>
              </label>

              {accounts.length === 0 ? (
                <button type="button" className="btn-secondary w-full justify-center" onClick={() => navigate("/accounts")}>
                  Connect AWS Account
                </button>
              ) : (
                <button
                  type="button"
                  className="btn-primary w-full justify-center"
                  onClick={handleRunAnalysis}
                  disabled={isLoadingAccounts || isLoadingRegions || !selectedAccountId || !selectedRegion || isRunningAnalysis}
                >
                  {isRunningAnalysis ? "Analysis Running..." : "Run Analysis"}
                </button>
              )}

              {error ? (
                <div className="rounded-2xl border border-signal-red/30 bg-signal-red/10 px-4 py-3 text-sm text-rose-200">
                  {error}
                </div>
              ) : null}
            </div>
          </div>
        </div>
      </section>

      <div className="grid gap-8 xl:grid-cols-[1.1fr_0.9fr]">
        <ProgressTracker events={progressEvents} connectionState={connectionState} />

        <section className="panel p-6">
          <p className="eyebrow">Recent Snapshot</p>
          <h2 className="mt-2 font-display text-2xl font-semibold text-white">What this run will surface</h2>
          <div className="mt-8 grid gap-4">
            <div className="stat-tile">
              <p className="stat-kicker">Cross-Account</p>
              <p className="stat-value">Role-based access into the selected AWS environment</p>
            </div>
            <div className="stat-tile">
              <p className="stat-kicker">Cost-Driven Discovery</p>
              <p className="stat-value">Only the active billed AWS services are queried in the chosen region</p>
            </div>
            <div className="stat-tile">
              <p className="stat-kicker">Fixes</p>
              <p className="stat-value">Actionable AWS CLI commands with risk context and savings estimates</p>
            </div>
          </div>

          {analysisResult ? (
            <div className="mt-8 rounded-[2rem] border border-aurora-500/20 bg-aurora-500/10 p-5">
              <p className="text-sm uppercase tracking-[0.18em] text-aurora-300">Last Completed Run</p>
              <p className="mt-2 font-display text-2xl font-semibold text-white">
                {analysisResult.account_name} · {analysisResult.region}
              </p>
              <p className="mt-3 text-sm leading-7 text-slate-200">{analysisResult.analysis.summary}</p>
            </div>
          ) : selectedAccount ? (
            <div className="mt-8 rounded-[2rem] border border-white/10 bg-white/5 p-5">
              <p className="text-sm uppercase tracking-[0.18em] text-slate-400">Current Target</p>
              <p className="mt-2 font-display text-2xl font-semibold text-white">
                {selectedAccount.account_name}
              </p>
              <p className="mt-3 text-sm leading-7 text-slate-300">
                Account {selectedAccount.account_id}
                {selectedRegion ? ` · Region ${selectedRegion}` : ""}
              </p>
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}
