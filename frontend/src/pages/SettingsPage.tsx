import { startRegistration } from "@simplewebauthn/browser";
import type { PublicKeyCredentialCreationOptionsJSON } from "@simplewebauthn/browser";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, ApiError } from "../api/client";
import { RecoveryCodesModal } from "../components/RecoveryCodesModal";
import { useAuth } from "../context/AuthContext";

function formatMB(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function SettingsPage() {
  const { session, applySession } = useAuth();
  const queryClient = useQueryClient();

  const [apiKeyInput, setApiKeyInput] = useState("");
  const [llmMessage, setLlmMessage] = useState<string | null>(null);
  const [passkeyName, setPasskeyName] = useState("");
  const [passkeyError, setPasskeyError] = useState<string | null>(null);
  const [newRecoveryCodes, setNewRecoveryCodes] = useState<string[] | null>(null);

  const llmQuery = useQuery({ queryKey: ["llm-settings"], queryFn: api.getLLMSettings });
  const passkeysQuery = useQuery({ queryKey: ["passkeys"], queryFn: api.listPasskeys });
  const sessionsQuery = useQuery({ queryKey: ["sessions"], queryFn: api.listSessions });

  const saveLlm = useMutation({
    mutationFn: (payload: { api_key?: string | null; llm_enabled: boolean }) =>
      api.updateLLMSettings(payload),
    onSuccess: async () => {
      setApiKeyInput("");
      setLlmMessage("DeepSeek settings saved.");
      await queryClient.invalidateQueries({ queryKey: ["llm-settings"] });
    },
    onError: (err) => setLlmMessage(err instanceof ApiError ? err.message : "Save failed"),
  });

  const deleteLlm = useMutation({
    mutationFn: api.deleteLLMSettings,
    onSuccess: async () => {
      setLlmMessage("DeepSeek key removed.");
      await queryClient.invalidateQueries({ queryKey: ["llm-settings"] });
    },
  });

  const testLlm = useMutation({
    mutationFn: api.testLLMKey,
    onSuccess: (res) => setLlmMessage(res.detail),
    onError: (err) => setLlmMessage(err instanceof ApiError ? err.message : "Test failed"),
  });

  const onSaveKey = (e: FormEvent) => {
    e.preventDefault();
    const configured = llmQuery.data?.configured ?? false;
    const enabled = llmQuery.data?.llm_enabled ?? false;
    saveLlm.mutate({
      api_key: apiKeyInput.trim() || null,
      llm_enabled: configured ? enabled : false,
    });
  };

  const onAddPasskey = async () => {
    setPasskeyError(null);
    try {
      const { challenge_id, options } = await api.addPasskeyOptions();
      const attestation = await startRegistration({
        optionsJSON: options as unknown as PublicKeyCredentialCreationOptionsJSON,
      });
      const updated = await api.addPasskeyVerify({
        challenge_id,
        credential: attestation,
        nickname: passkeyName.trim() || "Additional Device",
      });
      applySession(updated);
      setPasskeyName("");
      await queryClient.invalidateQueries({ queryKey: ["passkeys"] });
    } catch (err) {
      setPasskeyError(err instanceof ApiError ? err.message : "Could not add passkey");
    }
  };

  const deletePasskey = useMutation({
    mutationFn: api.deletePasskey,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["passkeys"] }),
    onError: (err) => setPasskeyError(err instanceof ApiError ? err.message : "Delete failed"),
  });

  const revokeSession = useMutation({
    mutationFn: api.revokeSession,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["sessions"] }),
  });

  const regenerateCodes = useMutation({
    mutationFn: api.regenerateRecoveryCodes,
    onSuccess: (res) => setNewRecoveryCodes(res.recovery_codes),
  });

  const used = session?.user.storage_used_bytes ?? 0;
  const quota = session?.user.storage_quota_bytes ?? 1;
  const pct = Math.min(100, Math.round((used / quota) * 100));

  return (
    <div className="space-y-6 max-w-3xl">
      <h1 className="text-xl font-semibold text-white">Settings</h1>

      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
        <h2 className="text-base font-semibold text-white">Storage quota</h2>
        <div className="flex justify-between text-xs text-slate-400">
          <span>{formatMB(used)} used</span>
          <span>{formatMB(quota)} limit</span>
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-slate-800">
          <div className="h-full bg-sky-500" style={{ width: `${pct}%` }} />
        </div>
      </section>

      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-white">DeepSeek API Key (optional)</h2>
          <p className="text-xs text-slate-400">
            Stored encrypted per user (AES-256-GCM). Opt-in only; signals marked Local only are
            never sent.
          </p>
        </div>

        {llmQuery.data?.configured && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs">
            <div>
              <span className="text-slate-400">Saved key: </span>
              <span className="font-mono text-emerald-300">{llmQuery.data.key_hint}</span>
            </div>
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={llmQuery.data.llm_enabled}
                onChange={(e) => saveLlm.mutate({ llm_enabled: e.target.checked })}
              />
              Enable DeepSeek analysis
            </label>
          </div>
        )}

        <form onSubmit={onSaveKey} className="flex flex-col gap-2 sm:flex-row">
          <input
            type="password"
            value={apiKeyInput}
            onChange={(e) => setApiKeyInput(e.target.value)}
            placeholder={llmQuery.data?.configured ? "Replace DeepSeek API key..." : "sk-..."}
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-white"
          />
          <button
            type="submit"
            disabled={!apiKeyInput.trim() || saveLlm.isPending}
            className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
          >
            Save key
          </button>
        </form>

        {llmQuery.data?.configured && (
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => testLlm.mutate()}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
            >
              Test key
            </button>
            <button
              type="button"
              onClick={() => deleteLlm.mutate()}
              className="rounded-lg border border-rose-500/40 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10"
            >
              Remove key
            </button>
          </div>
        )}

        {llmMessage && <p className="text-xs text-sky-300">{llmMessage}</p>}
      </section>

      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-white">Passkeys & recovery</h2>
          <button
            type="button"
            onClick={() => regenerateCodes.mutate()}
            className="rounded-lg border border-amber-500/40 px-3 py-1.5 text-xs text-amber-300 hover:bg-amber-500/10"
          >
            Regenerate recovery codes
          </button>
        </div>

        <div className="space-y-2">
          {passkeysQuery.data?.map((pk) => (
            <div
              key={pk.id}
              className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950 px-3 py-2.5 text-sm"
            >
              <div>
                <p className="font-medium text-white">{pk.nickname}</p>
                <p className="text-xs text-slate-500">
                  Added {new Date(pk.created_at).toLocaleDateString()}
                </p>
              </div>
              <button
                type="button"
                disabled={(passkeysQuery.data?.length ?? 0) <= 1}
                onClick={() => deletePasskey.mutate(pk.id)}
                className="text-xs text-rose-400 hover:underline disabled:opacity-30"
              >
                Remove
              </button>
            </div>
          ))}
        </div>

        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={passkeyName}
            onChange={(e) => setPasskeyName(e.target.value)}
            placeholder="Label (e.g. Phone, Laptop)"
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <button
            type="button"
            onClick={onAddPasskey}
            className="rounded-lg border border-sky-500/50 bg-sky-500/10 px-4 py-2 text-sm font-medium text-sky-300 hover:bg-sky-500/20"
          >
            + Add passkey
          </button>
        </div>
        {passkeyError && <p className="text-xs text-rose-300">{passkeyError}</p>}
      </section>

      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
        <h2 className="text-base font-semibold text-white">Active sessions</h2>
        <div className="space-y-2">
          {sessionsQuery.data?.map((s) => (
            <div
              key={s.id}
              className="flex items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950 px-3 py-2 text-xs"
            >
              <div className="min-w-0">
                <p className="truncate text-slate-200">
                  {s.user_agent || "Browser session"}{" "}
                  {s.is_current && <span className="text-emerald-400">(current)</span>}
                </p>
                <p className="text-slate-500">
                  Last active {new Date(s.last_seen_at).toLocaleString()}
                </p>
              </div>
              {!s.is_current && (
                <button
                  type="button"
                  onClick={() => revokeSession.mutate(s.id)}
                  className="text-rose-400 hover:underline"
                >
                  Revoke
                </button>
              )}
            </div>
          ))}
        </div>
      </section>

      {newRecoveryCodes && (
        <RecoveryCodesModal codes={newRecoveryCodes} onDone={() => setNewRecoveryCodes(null)} />
      )}
    </div>
  );
}
