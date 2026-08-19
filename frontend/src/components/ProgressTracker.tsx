import type { ProgressEvent } from "../types";

const stages = [
  "Assuming role into ",
  "Fetching active billed services...",
  "Scanning active resources in ",
  "Analyzing costs with AI...",
  "Storing results...",
  "Analysis complete",
];

type ProgressTrackerProps = {
  events: ProgressEvent[];
  connectionState: string;
};

function matchesStage(stage: string, message: string) {
  return stage.endsWith(" ") ? message.startsWith(stage) : message === stage;
}

function getStageState(stage: string, events: ProgressEvent[]) {
  const stageMatched = events.some((event) => matchesStage(stage, event.message));
  const latestEvent = events[events.length - 1];

  if (stageMatched) {
    const failedEvent = events.find(
      (event) => event.status === "failed" && matchesStage(stage, event.message)
    );
    if (failedEvent) {
      return "failed";
    }
    return "complete";
  }

  const firstUnfinished = stages.find(
    (candidate) => !events.some((event) => matchesStage(candidate, event.message))
  );

  if (firstUnfinished === stage && events.length > 0) {
    if (latestEvent?.status === "failed") {
      return "failed";
    }
    return "active";
  }

  return "pending";
}

export default function ProgressTracker({ events, connectionState }: ProgressTrackerProps) {
  return (
    <section className="panel p-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="eyebrow">Live Progress</p>
          <h2 className="mt-2 font-display text-2xl font-semibold text-white">Analysis pipeline</h2>
          <p className="mt-2 max-w-2xl text-sm text-slate-400">
            The dashboard keeps a live pulse on role assumption, cost discovery, AWS scanning, AI review,
            and result storage.
          </p>
        </div>
        <span className="rounded-full border border-aurora-500/20 bg-aurora-500/10 px-3 py-1 text-xs font-medium uppercase tracking-[0.18em] text-aurora-400">
          {connectionState}
        </span>
      </div>

      <div className="mt-8 grid gap-4 lg:grid-cols-6">
        {stages.map((stage, index) => {
          const stageState = getStageState(stage, events);
          const stageLabel =
            stage === "Assuming role into "
              ? "Assume role..."
              : stage === "Scanning active resources in "
                ? "Scan resources..."
                : stage;

          return (
            <div
              key={stage}
              className={`rounded-3xl border px-4 py-5 transition ${
                stageState === "complete"
                  ? "border-aurora-500/30 bg-aurora-500/10"
                  : stageState === "active"
                    ? "progress-active border-ember-500/40 bg-ember-500/10"
                    : stageState === "failed"
                      ? "border-signal-red/40 bg-signal-red/10"
                      : "border-white/10 bg-white/5"
              }`}
            >
              <div className="flex items-center justify-between gap-3">
                <span className="font-display text-xl font-semibold text-white">{index + 1}</span>
                <span className="text-xs uppercase tracking-[0.18em] text-slate-400">{stageState}</span>
              </div>
              <p className="mt-4 text-sm text-slate-200">{stageLabel}</p>
            </div>
          );
        })}
      </div>

      <div className="mt-8 space-y-3">
        {events.length === 0 ? (
          <div className="rounded-3xl border border-dashed border-white/10 bg-white/5 px-4 py-5 text-sm text-slate-400">
            Progress updates will appear here as soon as the analysis starts.
          </div>
        ) : (
          events.map((event, index) => (
            <div key={`${event.message}-${index}`} className="progress-event flex items-start gap-4 rounded-3xl border border-white/10 bg-white/5 px-4 py-4">
              <span className="mt-1 h-2.5 w-2.5 rounded-full bg-aurora-400 shadow-[0_0_18px_rgba(74,242,200,0.7)]" />
              <div>
                <p className="text-sm font-medium text-white">{event.message}</p>
                <p className="mt-1 text-xs uppercase tracking-[0.18em] text-slate-500">{event.status}</p>
              </div>
            </div>
          ))
        )}
      </div>
    </section>
  );
}
