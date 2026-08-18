import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import ProgressTracker from "../components/ProgressTracker";
import { useAuth } from "../context/AuthContext";
import { ApiError, apiFetch, buildWebSocketUrl } from "../lib/api";
import type { AnalysisResponse, ProgressEvent, ResourceGroup } from "../types";

export default function Dashboard() {
  const navigate = useNavigate();
  const { logout, token, user } = useAuth();

  const [resourceGroups, setResourceGroups] = useState<ResourceGroup[]>([]);
  const [selectedGroup, setSelectedGroup] = useState("");
  const [progressEvents, setProgressEvents] = useState<ProgressEvent[]>([]);
  const [connectionState, setConnectionState] = useState("idle");
  const [analysisResult, setAnalysisResult] = useState<AnalysisResponse | null>(null);
  const [isLoadingGroups, setIsLoadingGroups] = useState(true);
  const [isRunningAnalysis, setIsRunningAnalysis] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function loadResourceGroups() {
      if (!token) {
        return;
      }

      setIsLoadingGroups(true);
      setError(null);

      try {
        const response = await apiFetch<{ resource_groups: ResourceGroup[] }>("/api/resource-groups", {
          token,
        });

        if (cancelled) {
          return;
        }

        setResourceGroups(response.resource_groups);
        if (response.resource_groups.length > 0) {
          setSelectedGroup(response.resource_groups[0].name);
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

        const message = err instanceof ApiError ? err.message : "Unable to load Azure resource groups.";
        setError(message);
      } finally {
        if (!cancelled) {
          setIsLoadingGroups(false);
        }
      }
    }

    loadResourceGroups();

    return () => {
      cancelled = true;
    };
  }, [logout, navigate, token]);

  async function handleRunAnalysis() {
    if (!token || !selectedGroup || isRunningAnalysis) {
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
      setConnectionState((current) =>
        current === "complete" || current === "failed" ? current : "closed"
      );
    };

    try {
      const result = await apiFetch<AnalysisResponse>("/api/analyze", {
        method: "POST",
        token,
        body: {
          resource_group: selectedGroup,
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
              Run a focused cost investigation on any Azure resource group in your subscription.
            </h1>
            <p className="mt-5 max-w-2xl text-base leading-7 text-slate-300">
              Authenticated as {user?.email}. Select a group, stream every backend stage in real time,
              and jump straight into an AI-generated optimization report.
            </p>
          </div>

          <div className="rounded-[2rem] border border-white/10 bg-white/5 p-6 shadow-glow">
            <p className="eyebrow">Run Analysis</p>
            <div className="mt-6 space-y-5">
              <label className="field-group">
                <span className="field-label">Azure Resource Group</span>
                <select
                  className="field-input"
                  value={selectedGroup}
                  onChange={(event) => setSelectedGroup(event.target.value)}
                  disabled={isLoadingGroups || resourceGroups.length === 0 || isRunningAnalysis}
                >
                  {resourceGroups.length === 0 ? (
                    <option value="">{isLoadingGroups ? "Loading resource groups..." : "No resource groups found"}</option>
                  ) : null}
                  {resourceGroups.map((group) => (
                    <option key={group.id} value={group.name}>
                      {group.name} · {group.location}
                    </option>
                  ))}
                </select>
              </label>

              <button
                type="button"
                className="btn-primary w-full justify-center"
                onClick={handleRunAnalysis}
                disabled={isLoadingGroups || !selectedGroup || isRunningAnalysis}
              >
                {isRunningAnalysis ? "Analysis Running..." : "Run Analysis"}
              </button>

              {error ? <div className="rounded-2xl border border-signal-red/30 bg-signal-red/10 px-4 py-3 text-sm text-rose-200">{error}</div> : null}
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
              <p className="stat-kicker">Over-provisioning</p>
              <p className="stat-value">VM sizes, premium tiers, and idle capacity signals</p>
            </div>
            <div className="stat-tile">
              <p className="stat-kicker">Misconfigurations</p>
              <p className="stat-value">Pricing tier mismatch, missing lifecycle controls, and waste multipliers</p>
            </div>
            <div className="stat-tile">
              <p className="stat-kicker">Fixes</p>
              <p className="stat-value">Actionable Azure CLI commands with risk context and savings estimates</p>
            </div>
          </div>

          {analysisResult ? (
            <div className="mt-8 rounded-[2rem] border border-aurora-500/20 bg-aurora-500/10 p-5">
              <p className="text-sm uppercase tracking-[0.18em] text-aurora-300">Last Completed Run</p>
              <p className="mt-2 font-display text-2xl font-semibold text-white">{analysisResult.resource_group}</p>
              <p className="mt-3 text-sm leading-7 text-slate-200">{analysisResult.analysis.summary}</p>
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}
