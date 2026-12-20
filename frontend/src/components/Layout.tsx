import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";

export function Layout() {
  const { session, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `px-3 py-1.5 rounded-lg text-sm font-medium transition ${
      isActive ? "bg-sky-500/20 text-sky-300" : "text-slate-300 hover:bg-slate-800"
    }`;

  return (
    <div className="min-h-screen flex flex-col bg-slate-950 text-slate-100">
      <header className="sticky top-0 z-20 border-b border-slate-800 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-4">
            <Link to="/" className="text-lg font-semibold tracking-tight text-white">
              datamix
            </Link>
            {session?.scope === "full" && (
              <nav className="flex items-center gap-1">
                <NavLink to="/" end className={navClass}>
                  Capture
                </NavLink>
                <NavLink to="/search" className={navClass}>
                  Search
                </NavLink>
                <NavLink to="/entities" className={navClass}>
                  Entities
                </NavLink>
                <NavLink to="/theses" className={navClass}>
                  Theses
                </NavLink>
                <NavLink to="/analytics" className={navClass}>
                  Analytics
                </NavLink>
                <NavLink to="/settings" className={navClass}>
                  Settings
                </NavLink>
                {session.user.role === "admin" && (
                  <NavLink to="/admin" className={navClass}>
                    Admin
                  </NavLink>
                )}
              </nav>
            )}
          </div>
          {session && (
            <div className="flex items-center gap-3">
              <span className="hidden sm:inline text-xs text-slate-400">
                @{session.user.handle}
              </span>
              <button
                type="button"
                onClick={handleLogout}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
              >
                Sign out
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
