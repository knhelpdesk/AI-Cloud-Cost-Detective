import { NavLink, useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  isActive ? "nav-link nav-link-active" : "nav-link";

export default function Navbar() {
  const navigate = useNavigate();
  const { logout, user } = useAuth();

  function handleLogout() {
    logout();
    navigate("/login");
  }

  return (
    <header className="border-b border-white/10 bg-ink-950/80 backdrop-blur-xl">
      <div className="mx-auto flex w-full max-w-7xl items-center justify-between gap-4 px-4 py-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-4">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl border border-aurora-500/30 bg-aurora-500/10 font-display text-lg font-semibold text-aurora-400">
            AI
          </div>
          <div>
            <p className="font-display text-lg font-semibold text-white">Cloud Cost Detective</p>
            <p className="text-sm text-slate-400">Trace waste, surface fixes, move faster.</p>
          </div>
        </div>

        <nav className="flex items-center gap-2">
          <NavLink to="/accounts" className={navLinkClass}>
            Accounts
          </NavLink>
          <NavLink to="/dashboard" className={navLinkClass}>
            Dashboard
          </NavLink>
          <NavLink to="/history" className={navLinkClass}>
            History
          </NavLink>
        </nav>

        <div className="flex items-center gap-3">
          <div className="hidden rounded-2xl border border-white/10 bg-white/5 px-4 py-2 text-right sm:block">
            <p className="text-xs uppercase tracking-[0.22em] text-slate-500">Signed In</p>
            <p className="text-sm font-medium text-slate-200">{user?.email}</p>
          </div>
          <button type="button" className="btn-secondary" onClick={handleLogout}>
            Log Out
          </button>
        </div>
      </div>
    </header>
  );
}
