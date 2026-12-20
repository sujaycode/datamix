import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { api, ApiError } from "../api/client";
import { RecoveryCodesModal } from "../components/RecoveryCodesModal";
import { useAuth } from "../context/AuthContext";

export function RegisterPage() {
  const [params] = useSearchParams();
  const { applySession } = useAuth();
  const navigate = useNavigate();

  const [referralCode, setReferralCode] = useState(params.get("code") ?? "");
  const [handle, setHandle] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password.length < 12) {
      setError("Password must be at least 12 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setBusy(true);
    try {
      const result = await api.register({
        referral_code: referralCode.trim(),
        handle: handle.trim(),
        display_name: displayName.trim(),
        password,
      });
      applySession(result);
      setRecoveryCodes(result.recovery_codes);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto mt-8 max-w-sm rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
      <h1 className="text-xl font-semibold text-white">Create your profile</h1>
      <p className="mt-1 text-sm text-slate-400">Invite-only registration.</p>

      <form onSubmit={onSubmit} className="mt-5 space-y-3.5">
        <div>
          <label htmlFor="referral" className="block text-xs font-medium text-slate-300">
            Referral code
          </label>
          <input
            id="referral"
            required
            value={referralCode}
            onChange={(e) => setReferralCode(e.target.value)}
            placeholder="XXXXX-XXXXX-XXXXX-XXXXX"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-white focus:border-sky-500 focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="handle" className="block text-xs font-medium text-slate-300">
            Username (handle)
          </label>
          <input
            id="handle"
            required
            autoComplete="username"
            value={handle}
            onChange={(e) => setHandle(e.target.value)}
            placeholder="alice"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-sky-500 focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="displayName" className="block text-xs font-medium text-slate-300">
            Display name
          </label>
          <input
            id="displayName"
            required
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder="Alice"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-sky-500 focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="reg-password" className="block text-xs font-medium text-slate-300">
            Password (min 12 characters)
          </label>
          <input
            id="reg-password"
            type="password"
            required
            minLength={12}
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-sky-500 focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="reg-confirm" className="block text-xs font-medium text-slate-300">
            Confirm password
          </label>
          <input
            id="reg-confirm"
            type="password"
            required
            minLength={12}
            autoComplete="new-password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-sky-500 focus:outline-none"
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
          className="w-full rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
        >
          {busy ? "Creating profile..." : "Create profile"}
        </button>
      </form>

      <div className="mt-5 text-center text-xs text-slate-400">
        Already registered?{" "}
        <Link to="/login" className="text-sky-300 hover:underline">
          Sign in
        </Link>
      </div>

      {recoveryCodes && (
        <RecoveryCodesModal
          codes={recoveryCodes}
          onDone={() => {
            setRecoveryCodes(null);
            navigate("/", { replace: true });
          }}
        />
      )}
    </div>
  );
}
