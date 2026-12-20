import { startRegistration } from "@simplewebauthn/browser";
import type { PublicKeyCredentialCreationOptionsJSON } from "@simplewebauthn/browser";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function RecoverPage() {
  const { session, applySession } = useAuth();
  const navigate = useNavigate();

  const [handle, setHandle] = useState("");
  const [code, setCode] = useState("");
  const [nickname, setNickname] = useState("Replacement Device");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const inRebindMode = session?.scope === "recovery_rebind";

  const onRedeem = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const next = await api.redeemRecovery({
        handle: handle.trim(),
        recovery_code: code.trim(),
      });
      applySession(next);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Recovery failed");
    } finally {
      setBusy(false);
    }
  };

  const onEnrollReplacement = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const { challenge_id, options } = await api.addPasskeyOptions();
      const attestation = await startRegistration({
        optionsJSON: options as unknown as PublicKeyCredentialCreationOptionsJSON,
      });
      const upgraded = await api.addPasskeyVerify({
        challenge_id,
        credential: attestation,
        nickname: nickname.trim() || "Replacement Device",
      });
      applySession(upgraded);
      navigate("/settings", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Passkey enrollment failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto mt-10 max-w-sm rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
      <h1 className="text-xl font-semibold text-white">Account recovery</h1>

      {!inRebindMode ? (
        <form onSubmit={onRedeem} className="mt-4 space-y-3.5">
          <p className="text-sm text-slate-400">
            Redeem one single-use recovery code to enroll a replacement passkey.
          </p>
          <div>
            <label htmlFor="recover-handle" className="block text-xs font-medium text-slate-300">
              Handle
            </label>
            <input
              id="recover-handle"
              required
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
            {busy ? "Verifying..." : "Verify recovery code"}
          </button>
        </form>
      ) : (
        <form onSubmit={onEnrollReplacement} className="mt-4 space-y-4">
          <p className="text-sm text-amber-300">
            Recovery code accepted for @{session.user.handle}. Enroll a new passkey now to restore
            full access (expires in 10 minutes).
          </p>
          <div>
            <label htmlFor="new-nick" className="block text-xs font-medium text-slate-300">
              New passkey label
            </label>
            <input
              id="new-nick"
              value={nickname}
              onChange={(e) => setNickname(e.target.value)}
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
            className="w-full rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
          >
            {busy ? "Enrolling passkey..." : "Enroll replacement passkey"}
          </button>
        </form>
      )}

      <div className="mt-5 text-center text-xs text-slate-400">
        <Link to="/login" className="hover:text-sky-300">
          Back to sign in
        </Link>
      </div>
    </div>
  );
}
