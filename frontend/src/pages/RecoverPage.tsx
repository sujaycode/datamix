import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function RecoverPage() {
  const { applySession } = useAuth();
  const navigate = useNavigate();

  const [handle, setHandle] = useState("");
  const [code, setCode] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onReset = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (newPassword.length < 12) {
      setError("New password must be at least 12 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setBusy(true);
    try {
      const next = await api.recoveryReset({
        handle: handle.trim(),
        recovery_code: code.trim(),
        new_password: newPassword,
      });
      applySession(next);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Password reset failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto mt-10 max-w-sm rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
      <h1 className="text-xl font-semibold text-white">Reset password</h1>
      <p className="mt-1 text-sm text-slate-400">
        Redeem one single-use recovery code to set a new password and revoke all old sessions.
      </p>

      <form onSubmit={onReset} className="mt-4 space-y-3.5">
        <div>
          <label htmlFor="recover-handle" className="block text-xs font-medium text-slate-300">
            Username (handle)
          </label>
          <input
            id="recover-handle"
            required
            autoComplete="username"
            value={handle}
            onChange={(e) => setHandle(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
        </div>
        <div>
          <label htmlFor="recover-code" className="block text-xs font-medium text-slate-300">
            Recovery code
          </label>
          <input
            id="recover-code"
            required
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder="XXXX-XXXX-XXXX-XXXX"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-white"
          />
        </div>
        <div>
          <label htmlFor="recover-new-pw" className="block text-xs font-medium text-slate-300">
            New password (min 12 characters)
          </label>
          <input
            id="recover-new-pw"
            type="password"
            required
            minLength={12}
            autoComplete="new-password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
        </div>
        <div>
          <label htmlFor="recover-confirm-pw" className="block text-xs font-medium text-slate-300">
            Confirm new password
          </label>
          <input
            id="recover-confirm-pw"
            type="password"
            required
            minLength={12}
            autoComplete="new-password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
        </div>

        {error && (
          <p className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={busy}
          className="w-full rounded-lg bg-amber-400 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-amber-300 disabled:opacity-50"
        >
          {busy ? "Resetting..." : "Reset password & sign in"}
        </button>
      </form>

      <div className="mt-5 text-center text-xs text-slate-400">
        <Link to="/login" className="hover:text-sky-300">
          Back to sign in
        </Link>
      </div>
    </div>
  );
}
