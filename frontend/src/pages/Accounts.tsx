import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";
import { ApiError, apiFetch } from "../lib/api";
import type { AwsAccount } from "../types";

const emptyForm = {
  accountId: "",
  accountName: "",
  roleArn: "",
  externalId: "",
};

export default function Accounts() {
  const navigate = useNavigate();
  const { logout, token } = useAuth();

  const [accounts, setAccounts] = useState<AwsAccount[]>([]);
  const [form, setForm] = useState(emptyForm);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function loadAccounts() {
      if (!token) {
        return;
      }

      setIsLoading(true);
      setError(null);

      try {
        const response = await apiFetch<{ accounts: AwsAccount[] }>("/api/accounts", { token });
        if (!cancelled) {
          setAccounts(response.accounts);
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
          setIsLoading(false);
        }
      }
    }

    loadAccounts();

    return () => {
      cancelled = true;
    };
  }, [logout, navigate, token]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || isSaving) {
      return;
    }

    setIsSaving(true);
    setError(null);
    setSuccessMessage(null);

    try {
      const response = await apiFetch<{ account: AwsAccount }>("/api/accounts/connect", {
        method: "POST",
        token,
        body: {
          account_id: form.accountId,
          account_name: form.accountName,
          role_arn: form.roleArn,
          external_id: form.externalId || null,
        },
      });

      setAccounts((currentAccounts) => {
        const withoutCurrent = currentAccounts.filter(
          (account) => account.account_id !== response.account.account_id
        );
        return [...withoutCurrent, response.account].sort((left, right) =>
          left.account_name.localeCompare(right.account_name)
        );
      });
      setForm(emptyForm);
      setSuccessMessage(`Connected ${response.account.account_name}.`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        logout();
        navigate("/login");
        return;
      }

      const message = err instanceof ApiError ? err.message : "Unable to connect this AWS account.";
      setError(message);
    } finally {
      setIsSaving(false);
    }
  }

  function updateForm(field: keyof typeof emptyForm, value: string) {
    setForm((currentForm) => ({
      ...currentForm,
      [field]: value,
    }));
  }

  return (
    <div className="space-y-8">
      <section className="panel overflow-hidden p-8 sm:p-10">
        <div className="grid gap-8 lg:grid-cols-[1.05fr_0.95fr]">
          <div>
            <p className="eyebrow">AWS Multi-Account</p>
            <h1 className="mt-4 max-w-2xl font-display text-4xl font-semibold leading-tight text-white sm:text-5xl">
              Connect the AWS accounts you want the detective to inspect.
            </h1>
            <p className="mt-5 max-w-2xl text-base leading-7 text-slate-300">
              Store a role ARN for each account, then run targeted cost analysis per account and
              region without re-entering credentials every time.
            </p>
          </div>

          <div className="rounded-[2rem] border border-white/10 bg-white/5 p-6 shadow-glow">
            <p className="eyebrow">Trust Setup</p>
            <div className="mt-6 space-y-4 text-sm leading-7 text-slate-300">
              <p>
                Each target AWS account should expose an IAM role that your operator credentials can
                assume with `sts:AssumeRole`.
              </p>
              <p>
                Give that role read access to Cost Explorer and the resource services you want
                scanned. Add an external ID if your trust policy requires one.
              </p>
              <button type="button" className="btn-secondary" onClick={() => navigate("/dashboard")}>
                Go to Dashboard
              </button>
            </div>
          </div>
        </div>
      </section>

      <section className="grid gap-8 xl:grid-cols-[0.95fr_1.05fr]">
        <div className="panel p-8">
          <p className="eyebrow">Connect Account</p>
          <h2 className="mt-3 font-display text-3xl font-semibold text-white">Add or update an AWS account</h2>
          <p className="mt-3 text-sm leading-7 text-slate-400">
            Reusing an existing account ID updates its display name, role ARN, and external ID for your workspace.
          </p>

          <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
            <label className="field-group">
              <span className="field-label">AWS Account ID</span>
              <input
                className="field-input"
                type="text"
                value={form.accountId}
                onChange={(event) => updateForm("accountId", event.target.value)}
                placeholder="123456789012"
                required
              />
            </label>

            <label className="field-group">
              <span className="field-label">Account Name</span>
              <input
                className="field-input"
                type="text"
                value={form.accountName}
                onChange={(event) => updateForm("accountName", event.target.value)}
                placeholder="Production"
                required
              />
            </label>

            <label className="field-group">
              <span className="field-label">Role ARN</span>
              <input
                className="field-input"
                type="text"
                value={form.roleArn}
                onChange={(event) => updateForm("roleArn", event.target.value)}
                placeholder="arn:aws:iam::123456789012:role/CostDetectiveReadOnly"
                required
              />
            </label>

            <label className="field-group">
              <span className="field-label">External ID (optional)</span>
              <input
                className="field-input"
                type="text"
                value={form.externalId}
                onChange={(event) => updateForm("externalId", event.target.value)}
                placeholder="Optional trust constraint"
              />
            </label>

            {error ? (
              <div className="rounded-2xl border border-signal-red/30 bg-signal-red/10 px-4 py-3 text-sm text-rose-200">
                {error}
              </div>
            ) : null}

            {successMessage ? (
              <div className="rounded-2xl border border-signal-green/30 bg-signal-green/10 px-4 py-3 text-sm text-emerald-200">
                {successMessage}
              </div>
            ) : null}

            <button type="submit" className="btn-primary w-full justify-center" disabled={isSaving}>
              {isSaving ? "Saving account..." : "Save AWS Account"}
            </button>
          </form>
        </div>

        <div className="space-y-5">
          <div className="panel p-6">
            <p className="eyebrow">Connected Accounts</p>
            <h2 className="mt-2 font-display text-2xl font-semibold text-white">Ready for analysis</h2>
          </div>

          {isLoading ? (
            <div className="panel p-6 text-sm text-slate-400">Loading AWS accounts...</div>
          ) : accounts.length === 0 ? (
            <div className="panel p-6 text-sm leading-7 text-slate-400">
              No AWS accounts are connected yet. Add one with its cross-account read role to unlock region discovery and analysis runs.
            </div>
          ) : (
            accounts.map((account) => (
              <article key={account.id} className="panel p-6">
                <div className="flex flex-wrap items-center gap-3">
                  <h3 className="font-display text-2xl font-semibold text-white">{account.account_name}</h3>
                  <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs uppercase tracking-[0.18em] text-slate-300">
                    {account.account_id}
                  </span>
                </div>
                <p className="mt-4 break-all text-sm leading-7 text-slate-300">{account.role_arn}</p>
                <div className="mt-5 flex flex-wrap gap-3 text-sm text-slate-200">
                  <span className="rounded-2xl border border-white/10 bg-white/5 px-3 py-2">
                    External ID: {account.external_id ?? "Not required"}
                  </span>
                  <span className="rounded-2xl border border-white/10 bg-white/5 px-3 py-2">
                    Added {new Date(account.created_at).toLocaleDateString("en-US")}
                  </span>
                </div>
              </article>
            ))
          )}
        </div>
      </section>
    </div>
  );
}
