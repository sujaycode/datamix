import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { SynthesizeResponse } from "../api/types";

interface Props {
  companyId?: string;
  themeId?: string;
  sourceId?: string;
  thesisId?: string;
  title?: string;
}

export function SynthesisPanel({
  companyId,
  themeId,
  sourceId,
  thesisId,
  title = "Cited Synthesis (DeepSeek)",
}: Props) {
  const [question, setQuestion] = useState("");
  const [days, setDays] = useState<string>("");
  const [result, setResult] = useState<SynthesizeResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const llmQuery = useQuery({ queryKey: ["llm-settings"], queryFn: api.getLLMSettings });

  const synthMutation = useMutation({
    mutationFn: () =>
      api.synthesize({
        question: question.trim() || null,
        company_id: companyId ?? null,
        theme_id: themeId ?? null,
        source_id: sourceId ?? null,
        thesis_id: thesisId ?? null,
        days: days ? Number(days) : null,
      }),
    onSuccess: (res) => {
      setResult(res);
      setError(null);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Synthesis failed"),
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    synthMutation.mutate();
  };

  if (llmQuery.data && (!llmQuery.data.configured || !llmQuery.data.llm_enabled)) {
    return (
      <section className="rounded-2xl border border-slate-800 bg-slate-900/40 p-4 text-xs text-slate-400">
        Optional: enable your DeepSeek API key in{" "}
        <Link to="/settings" className="text-sky-300 hover:underline">
          Settings
        </Link>{" "}
        to run cited synthesis (signals marked Local only are always excluded).
      </section>
    );
  }

  return (
    <section className="rounded-2xl border border-indigo-500/30 bg-indigo-950/20 p-5 space-y-4">
      <div>
        <h2 className="text-sm font-semibold text-indigo-200">{title}</h2>
        <p className="text-xs text-slate-400">
          Strictly cites your non-local-only signals. Credibility scores remain computed locally.
        </p>
      </div>

      <form onSubmit={onSubmit} className="flex flex-col gap-2 sm:flex-row">
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Optional focus (e.g. What shifted in enterprise retention?)"
          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
        />
        <select
          value={days}
          onChange={(e) => setDays(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-200"
        >
          <option value="">All time</option>
          <option value="30">Last 30 days</option>
          <option value="90">Last 90 days</option>
          <option value="365">Last 365 days</option>
        </select>
        <button
          type="submit"
          disabled={synthMutation.isPending}
          className="rounded-lg bg-indigo-500 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-400 disabled:opacity-50"
        >
          {synthMutation.isPending ? "Synthesizing..." : "Synthesize"}
        </button>
      </form>

      {error && <p className="text-xs text-rose-300">{error}</p>}

      {result && (
        <div className="space-y-4 border-t border-slate-800 pt-4 text-xs">
          <div className="flex flex-wrap gap-3 text-[11px] text-slate-400">
            <span>Analyzed: {result.analyzed_signal_count} signals</span>
            {result.excluded_local_only_count > 0 && (
              <span className="text-emerald-300">
                Excluded {result.excluded_local_only_count} local-only signals
              </span>
            )}
            <span className="font-mono">{result.model_used}</span>
          </div>

          <p className="text-sm text-slate-100 leading-relaxed">{result.overview}</p>

          {result.key_points.length > 0 && (
            <div className="space-y-1.5">
              <h3 className="font-semibold text-slate-200">Key points</h3>
              <ul className="space-y-1.5">
                {result.key_points.map((pt, i) => (
                  <li key={i} className="text-slate-200">
                    • {pt.statement}{" "}
                    {pt.citation_refs.map((ref) => (
                      <span
                        key={ref}
                        className="ml-1 inline-block rounded bg-sky-500/20 px-1.5 py-0.5 font-mono text-[10px] text-sky-300"
                      >
                        [{ref}]
                      </span>
                    ))}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {result.potential_contradictions.length > 0 && (
            <div className="space-y-1.5 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3">
              <h3 className="font-semibold text-amber-200">Potential contradictions</h3>
              <ul className="space-y-1.5">
                {result.potential_contradictions.map((pt, i) => (
                  <li key={i} className="text-amber-100">
                    • {pt.statement}{" "}
                    {pt.citation_refs.map((ref) => (
                      <span
                        key={ref}
                        className="ml-1 inline-block rounded bg-amber-500/20 px-1.5 py-0.5 font-mono text-[10px] text-amber-200"
                      >
                        [{ref}]
                      </span>
                    ))}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {result.open_questions.length > 0 && (
            <div className="space-y-1">
              <h3 className="font-semibold text-slate-200">Open diligence questions</h3>
              <ul className="space-y-1 text-slate-300">
                {result.open_questions.map((q, i) => (
                  <li key={i}>• {q}</li>
                ))}
              </ul>
            </div>
          )}

          {result.cited_signals.length > 0 && (
            <div className="space-y-1.5 border-t border-slate-800 pt-3">
              <h3 className="font-semibold text-slate-300">Citations</h3>
              {result.cited_signals.map((sig) => (
                <div
                  key={sig.ref}
                  className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 space-y-0.5"
                >
                  <div className="flex flex-wrap gap-2 text-[11px] text-slate-400">
                    <span className="font-mono font-semibold text-sky-300">[{sig.ref}]</span>
                    {sig.source_name && <span>@{sig.source_name}</span>}
                    <span>{sig.vantage}</span>
                    <time>{new Date(sig.occurred_at).toLocaleDateString()}</time>
                  </div>
                  <p className="text-slate-200">{sig.body}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
