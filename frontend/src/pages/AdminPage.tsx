import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api } from "../api/client";
import type { CreateReferralResponse } from "../api/types";

export function AdminPage() {
  const queryClient = useQueryClient();
  const [maxUses, setMaxUses] = useState(1);
  const [ttlHours, setTtlHours] = useState(168);
  const [grantsRole, setGrantsRole] = useState<"member" | "admin">("member");
  const [note, setNote] = useState("");
  const [created, setCreated] = useState<CreateReferralResponse | null>(null);

  const referralsQuery = useQuery({ queryKey: ["referrals"], queryFn: api.listReferrals });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createReferral({
        max_uses: maxUses,
        ttl_hours: ttlHours || null,
        grants_role: grantsRole,
        note: note.trim() || null,
      }),
    onSuccess: async (res) => {
      setCreated(res);
      setNote("");
      await queryClient.invalidateQueries({ queryKey: ["referrals"] });
    },
  });

  const revokeMutation = useMutation({
    mutationFn: api.revokeReferral,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["referrals"] }),
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    createMutation.mutate();
  };

  const inviteUrl = created
    ? `${window.location.origin}/register?code=${encodeURIComponent(created.raw_code)}`
    : null;

  return (
    <div className="space-y-6 max-w-4xl">
      <h1 className="text-xl font-semibold text-white">Referral Invites</h1>

      <form
        onSubmit={onSubmit}
        className="grid gap-3 rounded-2xl border border-slate-800 bg-slate-900/60 p-5 sm:grid-cols-4"
      >
        <div>
          <label className="block text-xs text-slate-400">Max uses</label>
          <input
            type="number"
            min={1}
            max={100}
            value={maxUses}
            onChange={(e) => setMaxUses(Number(e.target.value))}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-400">Expires (hours)</label>
          <input
            type="number"
            min={1}
            max={8760}
            value={ttlHours}
            onChange={(e) => setTtlHours(Number(e.target.value))}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-400">Role</label>
          <select
            value={grantsRole}
            onChange={(e) => setGrantsRole(e.target.value as "member" | "admin")}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          >
            <option value="member">member</option>
            <option value="admin">admin</option>
          </select>
        </div>
        <div>
          <label className="block text-xs text-slate-400">Note</label>
          <input
            type="text"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="For Alex"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
        </div>
        <button
          type="submit"
          disabled={createMutation.isPending}
          className="sm:col-span-4 rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400"
        >
          Generate referral code
        </button>
      </form>

      {created && inviteUrl && (
        <div className="rounded-2xl border border-emerald-500/40 bg-emerald-500/10 p-4 space-y-2 text-xs">
          <p className="font-semibold text-emerald-300">
            Referral code created (shown once — copy now):
          </p>
          <p className="font-mono text-sm text-white select-all">{created.raw_code}</p>
          <p className="truncate font-mono text-slate-300 select-all">{inviteUrl}</p>
          <button
            type="button"
            onClick={() => navigator.clipboard.writeText(inviteUrl)}
            className="rounded-lg border border-emerald-400/50 px-3 py-1 text-emerald-200 hover:bg-emerald-500/20"
          >
            Copy invite link
          </button>
        </div>
      )}

      <div className="overflow-x-auto rounded-2xl border border-slate-800 bg-slate-900/50">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 text-slate-400">
            <tr>
              <th className="px-4 py-3">Prefix</th>
              <th className="px-4 py-3">Role</th>
              <th className="px-4 py-3">Uses</th>
              <th className="px-4 py-3">Note</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3" />
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {referralsQuery.data?.map((r) => {
              const revoked = r.revoked_at !== null;
              const exhausted = r.uses_count >= r.max_uses;
              const expired = r.expires_at !== null && new Date(r.expires_at) <= new Date();
              const statusLabel = revoked
                ? "Revoked"
                : exhausted
                  ? "Used"
                  : expired
                    ? "Expired"
                    : "Active";
              return (
                <tr key={r.id}>
                  <td className="px-4 py-2.5 font-mono text-slate-200">{r.code_prefix}••••</td>
                  <td className="px-4 py-2.5">{r.grants_role}</td>
                  <td className="px-4 py-2.5">
                    {r.uses_count} / {r.max_uses}
                  </td>
                  <td className="px-4 py-2.5 text-slate-400">{r.note ?? "—"}</td>
                  <td className="px-4 py-2.5">{statusLabel}</td>
                  <td className="px-4 py-2.5 text-right">
                    {!revoked && !exhausted && (
                      <button
                        type="button"
                        onClick={() => revokeMutation.mutate(r.id)}
                        className="text-rose-400 hover:underline"
                      >
                        Revoke
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
