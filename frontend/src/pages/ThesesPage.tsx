import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { ThesisAction } from "../api/types";

export function ThesesPage() {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [action, setAction] = useState<ThesisAction>("watch");
  const [confidencePct, setConfidencePct] = useState(65);
  const [companyId, setCompanyId] = useState("");
  const [themeId, setThemeId] = useState("");
  const [error, setError] = useState<string | null>(null);

  const thesesQuery = useQuery({ queryKey: ["theses"], queryFn: api.listTheses });
  const companiesQuery = useQuery({ queryKey: ["companies"], queryFn: api.listCompanies });
  const themesQuery = useQuery({ queryKey: ["themes"], queryFn: api.listThemes });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createThesis({
        title: title.trim(),
        summary: summary.trim() || null,
        action,
        company_id: companyId || null,
        theme_id: themeId || null,
        initial_confidence: confidencePct / 100,
      }),
    onSuccess: async () => {
      setTitle("");
      setSummary("");
      setCompanyId("");
      setThemeId("");
      setError(null);
      await queryClient.invalidateQueries({ queryKey: ["theses"] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not create thesis"),
  });

  const deleteMutation = useMutation({
    mutationFn: api.deleteThesis,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["theses"] }),
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    createMutation.mutate();
  };

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <h1 className="text-xl font-semibold text-white">Theses & Decision Ledger</h1>
        <p className="text-xs text-slate-400">
          Attach supporting and contradicting signals weighted by Bayesian source×domain
          credibility, recency, vantage, and echo discounting.
        </p>
      </div>

      <form
        onSubmit={onSubmit}
        className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-3"
      >
        <div className="grid gap-3 sm:grid-cols-3">
          <input
            type="text"
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Thesis title (e.g. Long Acme AI Series B)"
            className="sm:col-span-2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <select
            value={action}
            onChange={(e) => setAction(e.target.value as ThesisAction)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200"
          >
            <option value="watch">Action: watch</option>
            <option value="invest">Action: invest</option>
            <option value="pass">Action: pass</option>
            <option value="reduce">Action: reduce</option>
            <option value="exit">Action: exit</option>
            <option value="other">Action: other</option>
          </select>
        </div>

        <textarea
          rows={2}
          value={summary}
          onChange={(e) => setSummary(e.target.value)}
          placeholder="Key hypothesis, invalidation criteria, or time horizon..."
          className="w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-sm text-white"
        />

        <div className="grid gap-3 sm:grid-cols-3 items-center">
          <select
            value={companyId}
            onChange={(e) => setCompanyId(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200"
          >
            <option value="">Link company (optional)</option>
            {companiesQuery.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          <select
            value={themeId}
            onChange={(e) => setThemeId(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200"
          >
            <option value="">Link theme (optional)</option>
            {themesQuery.data?.map((t) => (
              <option key={t.id} value={t.id}>
                #{t.name}
              </option>
            ))}
          </select>

          <label className="text-xs text-slate-300 space-y-1">
            <div className="flex justify-between">
              <span>Initial confidence</span>
              <span className="font-mono text-sky-300">{confidencePct}%</span>
            </div>
            <input
              type="range"
              min={5}
              max={95}
              step={5}
              value={confidencePct}
              onChange={(e) => setConfidencePct(Number(e.target.value))}
              className="w-full accent-sky-500"
            />
          </label>
        </div>

        {error && <p className="text-xs text-rose-300">{error}</p>}

        <button
          type="submit"
          disabled={createMutation.isPending}
          className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400"
        >
          Create thesis
        </button>
      </form>

      <div className="space-y-3">
        {thesesQuery.data?.length === 0 && (
          <p className="text-sm text-slate-400">No theses yet. Create one above to track evidence.</p>
        )}
        {thesesQuery.data?.map((t) => {
          const bal = t.evidence_summary.evidence_balance;
          return (
            <div
              key={t.id}
              className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      to={`/theses/${t.id}`}
                      className="text-base font-semibold text-white hover:text-sky-300"
                    >
                      {t.title}
                    </Link>
                    <span className="rounded-full bg-sky-500/15 px-2.5 py-0.5 text-xs uppercase text-sky-300">
                      {t.action}
                    </span>
                    <span className="rounded-full bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
                      {t.status}
                    </span>
                    <span className="font-mono text-xs text-slate-400">
                      {Math.round(t.initial_confidence * 100)}% conf
                    </span>
                    {t.outcome && (
                      <span className="rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-xs text-emerald-300">
                        Outcome: {t.outcome.verdict.replace("_", " ")}
                      </span>
                    )}
                  </div>
                  {t.summary && <p className="text-xs text-slate-400">{t.summary}</p>}
                </div>

                <div className="flex items-center gap-3 text-xs">
                  <Link to={`/theses/${t.id}`} className="text-sky-300 hover:underline font-medium">
                    Evidence ledger →
                  </Link>
                  <button
                    type="button"
                    onClick={() => deleteMutation.mutate(t.id)}
                    className="text-slate-500 hover:text-rose-400"
                  >
                    Delete
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
                <span>{t.evidence_summary.total_signals} signals</span>
                <span>{t.evidence_summary.unique_sources_count} independent sources</span>
                {bal !== null && (
                  <div className="flex items-center gap-2 min-w-[180px]">
                    <div className="h-2 flex-1 overflow-hidden rounded-full bg-rose-500/40">
                      <div
                        className="h-full bg-emerald-400"
                        style={{ width: `${Math.round(bal * 100)}%` }}
                      />
                    </div>
                    <span className="font-mono text-slate-200">{Math.round(bal * 100)}% pro</span>
                  </div>
                )}
              </div>

              {t.evidence_summary.warnings.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {t.evidence_summary.warnings.map((w) => (
                    <span
                      key={w}
                      className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 text-[11px] text-amber-200"
                    >
                      {w}
                    </span>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
