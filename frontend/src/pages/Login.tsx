import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";
import { ApiError } from "../lib/api";

export default function Login() {
  const navigate = useNavigate();
  const { loginWithCredentials } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);

    try {
      await loginWithCredentials(email, password);
      navigate("/accounts");
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Unable to log in right now.";
      setError(message);
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="grid w-full max-w-6xl gap-8 lg:grid-cols-[1.1fr_0.9fr]">
        <section className="panel overflow-hidden p-8 sm:p-10">
          <p className="eyebrow">Operational Intelligence</p>
          <h1 className="mt-4 max-w-xl font-display text-4xl font-semibold leading-tight text-white sm:text-5xl">
            Spot AWS cost leaks before they harden into monthly drift.
          </h1>
          <p className="mt-5 max-w-xl text-base leading-7 text-slate-300">
            Sign in to connect AWS accounts, scan active billed services, stream live progress, and keep
            an audit trail of every savings recommendation your team uncovers.
          </p>

          <div className="mt-10 grid gap-4 sm:grid-cols-3">
            <div className="stat-tile">
              <p className="stat-kicker">Multi-Account</p>
              <p className="stat-value">Cross-account role support</p>
            </div>
            <div className="stat-tile">
              <p className="stat-kicker">AI</p>
              <p className="stat-value">Actionable AWS CLI fixes</p>
            </div>
            <div className="stat-tile">
              <p className="stat-kicker">History</p>
              <p className="stat-value">Saved analysis trail</p>
            </div>
          </div>
        </section>

        <section className="panel p-8 sm:p-10">
          <p className="eyebrow">Welcome Back</p>
          <h2 className="mt-3 font-display text-3xl font-semibold text-white">Log in</h2>
          <p className="mt-2 text-sm text-slate-400">
            Use your account to access connected AWS accounts, the dashboard, and saved analyses.
          </p>

          <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
            <label className="field-group">
              <span className="field-label">Email</span>
              <input
                className="field-input"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@company.com"
                autoComplete="email"
                required
              />
            </label>

            <label className="field-group">
              <span className="field-label">Password</span>
              <input
                className="field-input"
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="At least 8 characters"
                autoComplete="current-password"
                required
              />
            </label>

            {error ? <div className="rounded-2xl border border-signal-red/30 bg-signal-red/10 px-4 py-3 text-sm text-rose-200">{error}</div> : null}

            <button type="submit" className="btn-primary w-full justify-center" disabled={isSubmitting}>
              {isSubmitting ? "Signing in..." : "Log In"}
            </button>
          </form>

          <p className="mt-6 text-sm text-slate-400">
            Need an account?{" "}
            <Link to="/signup" className="font-medium text-aurora-400 transition hover:text-aurora-300">
              Create one
            </Link>
          </p>
        </section>
      </div>
    </div>
  );
}
