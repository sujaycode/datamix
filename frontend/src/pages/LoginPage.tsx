import { startAuthentication } from "@simplewebauthn/browser";
import type { PublicKeyCredentialRequestOptionsJSON } from "@simplewebauthn/browser";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function LoginPage() {
  const { applySession } = useAuth();
  const navigate = useNavigate();
  const [handle, setHandle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const { challenge_id, options } = await api.loginOptions(handle.trim() || null);
      const assertion = await startAuthentication({
        optionsJSON: options as unknown as PublicKeyCredentialRequestOptionsJSON,
      });
      const session = await api.loginVerify({ challenge_id, credential: assertion });
      applySession(session);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Passkey sign-in failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto mt-10 max-w-sm rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
      <h1 className="text-xl font-semibold text-white">Sign in to datamix</h1>
      <p className="mt-1 text-sm text-slate-400">Passkey-only authentication.</p>

      <form onSubmit={onSubmit} className="mt-5 space-y-4">
        <div>
          <label htmlFor="handle" className="block text-xs font-medium text-slate-300">
            Handle (optional for discoverable passkeys)
          </label>
          <input
            id="handle"
            type="text"
            autoComplete="username webauthn"
            value={handle}
            onChange={(e) => setHandle(e.target.value)}
            placeholder="alice"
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
          {busy ? "Waiting for passkey..." : "Sign in with Passkey"}
        </button>
      </form>

      <div className="mt-5 flex justify-between text-xs text-slate-400">
        <Link to="/register" className="hover:text-sky-300">
          Have a referral code?
        </Link>
        <Link to="/recover" className="hover:text-sky-300">
          Use recovery code
        </Link>
      </div>
    </div>
  );
}
