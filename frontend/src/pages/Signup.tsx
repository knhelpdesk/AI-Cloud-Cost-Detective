import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";
import { ApiError } from "../lib/api";

export default function Signup() {
  const navigate = useNavigate();
  const { signupWithCredentials } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);

    try {
      await signupWithCredentials(email, password);
      navigate("/accounts");
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Unable to create your account right now.";
      setError(message);
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="grid w-full max-w-6xl gap-8 lg:grid-cols-[0.95fr_1.05fr]">
        <section className="panel p-8 sm:p-10">
          <p className="eyebrow">Create Your Workspace</p>
          <h1 className="mt-4 font-display text-4xl font-semibold leading-tight text-white sm:text-5xl">
            Turn AWS inventory into a focused, account-by-account cost-reduction backlog.
          </h1>
          <p className="mt-5 max-w-xl text-base leading-7 text-slate-300">
            Your account stores analysis history, lets you revisit recommendations, and keeps each AWS
            account connection scoped to your workspace.
          </p>

          <div className="mt-10 space-y-4">
            <div className="rounded-3xl border border-white/10 bg-white/5 p-5">
              <p className="text-sm font-semibold uppercase tracking-[0.2em] text-aurora-400">What you get</p>
              <p className="mt-3 text-sm leading-7 text-slate-300">
                Protected API access, connected AWS accounts, saved reports, and a single view of scanning,
                AI analysis, and recommended AWS CLI fixes.
              </p>
            </div>
            <div className="rounded-3xl border border-white/10 bg-white/5 p-5">
              <p className="text-sm font-semibold uppercase tracking-[0.2em] text-ember-400">Best when paired with</p>
              <p className="mt-3 text-sm leading-7 text-slate-300">
                Configured AWS CLI credentials, cross-account read roles, a PostgreSQL database, and an OpenAI API key.
              </p>
            </div>
          </div>
        </section>

        <section className="panel p-8 sm:p-10">
          <p className="eyebrow">New Account</p>
          <h2 className="mt-3 font-display text-3xl font-semibold text-white">Sign up</h2>
          <p className="mt-2 text-sm text-slate-400">
            Create your login and start tracking AWS spend across connected accounts.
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
                placeholder="Choose a strong password"
                autoComplete="new-password"
                required
              />
            </label>

            {error ? <div className="rounded-2xl border border-signal-red/30 bg-signal-red/10 px-4 py-3 text-sm text-rose-200">{error}</div> : null}

            <button type="submit" className="btn-primary w-full justify-center" disabled={isSubmitting}>
              {isSubmitting ? "Creating account..." : "Create Account"}
            </button>
          </form>

          <p className="mt-6 text-sm text-slate-400">
            Already have an account?{" "}
            <Link to="/login" className="font-medium text-aurora-400 transition hover:text-aurora-300">
              Log in
            </Link>
          </p>
        </section>
      </div>
    </div>
  );
}
