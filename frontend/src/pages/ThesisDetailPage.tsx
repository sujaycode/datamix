import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import { api } from "../api/client";
import type { EvidenceStance, ThesisVerdict } from "../api/types";
import { SynthesisPanel } from "../components/SynthesisPanel";

export function ThesisDetailPage() {
  const { thesisId } = useParams<{ thesisId: string }>();
  const queryClient = useQueryClient();

  const [selectedSignalId, setSelectedSignalId] = useState("");
  const [stance, setStance] = useState<EvidenceStance>("supports");
  const [linkNote, setLinkNote] = useState("");

  const [verdict, setVerdict] = useState<ThesisVerdict>("correct");
  const [returnPct, setReturnPct] = useState("");
  const [retrospective, setRetrospective] = useState("");

  const thesisQuery = useQuery({
    queryKey: ["thesis", thesisId],
    queryFn: () => api.getThesis(thesisId!),
    enabled: Boolean(thesisId),
  });
  const signalsQuery = useQuery({ queryKey: ["signals"], queryFn: api.listSignals });

  const attachMutation = useMutation({
    mutationFn: () =>
      api.attachThesisSignal(thesisId!, {
        signal_id: selectedSignalId,
        stance,
        note: linkNote.trim() || null,
      }),
    onSuccess: async () => {
      setSelectedSignalId("");
      setLinkNote("");
      await queryClient.invalidateQueries({ queryKey: ["thesis", thesisId] });
      await queryClient.invalidateQueries({ queryKey: ["theses"] });
    },
  });

  const detachMutation = useMutation({
    mutationFn: (signalId: string) => api.detachThesisSignal(thesisId!, signalId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["thesis", thesisId] });
      await queryClient.invalidateQueries({ queryKey: ["theses"] });
    },
  });

  const outcomeMutation = useMutation({
    mutationFn: () =>
      api.upsertThesisOutcome(thesisId!, {
        verdict,
        realized_return_pct: returnPct.trim() ? Number(returnPct) : null,
        retrospective: retrospective.trim() || null,
        close_thesis: true,
      }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["thesis", thesisId] }),
        queryClient.invalidateQueries({ queryKey: ["theses"] }),
        queryClient.invalidateQueries({ queryKey: ["calibration"] }),
      ]);
    },
  });

  const onAttach = (e: FormEvent) => {
    e.preventDefault();
    if (!selectedSignalId) return;
    attachMutation.mutate();
  };

  const onSaveOutcome = (e: FormEvent) => {
    e.preventDefault();
    outcomeMutation.mutate();
  };

  if (thesisQuery.isLoading) return <p className="text-sm text-slate-400">Loading thesis...</p>;
  const thesis = thesisQuery.data;
  if (!thesis) return <p className="text-sm text-rose-300">Thesis not found.</p>;

  const bal = thesis.evidence_summary.evidence_balance;

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <Link to="/theses" className="text-xs text-sky-400 hover:underline">
          ← Back to theses
        </Link>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold text-white">{thesis.title}</h1>
          <span className="rounded-full bg-sky-500/15 px-2.5 py-0.5 text-xs uppercase text-sky-300">
            {thesis.action}
          </span>
          <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs text-slate-300">
            {thesis.status}
          </span>
          <span className="font-mono text-xs text-slate-400">
            Initial confidence: {Math.round(thesis.initial_confidence * 100)}%
          </span>
        </div>
        {thesis.summary && <p className="mt-1 text-sm text-slate-300">{thesis.summary}</p>}
      </div>

      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-white">Weighted Evidence Balance</h2>
          <div className="flex gap-4 text-xs font-mono">
            <span className="text-emerald-300">
              Support: {thesis.evidence_summary.support_weight.toFixed(2)}
            </span>
            <span className="text-rose-300">
              Contradict: {thesis.evidence_summary.contradict_weight.toFixed(2)}
            </span>
            <span className="text-slate-400">
              Sources: {thesis.evidence_summary.unique_sources_count}
            </span>
          </div>
        </div>

        {bal !== null ? (
          <div className="h-3 overflow-hidden rounded-full bg-rose-500/40">
            <div className="h-full bg-emerald-400" style={{ width: `${Math.round(bal * 100)}%` }} />
          </div>
        ) : (
          <p className="text-xs text-slate-500">Attach supporting or contradicting signals below.</p>
        )}

        {thesis.evidence_summary.warnings.map((w) => (
          <p
            key={w}
            className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200"
          >
            {w}
          </p>
        ))}
      </section>

      <form
        onSubmit={onAttach}
        className="grid gap-2.5 rounded-2xl border border-slate-800 bg-slate-900/60 p-4 sm:grid-cols-12"
      >
        <select
          required
          value={selectedSignalId}
          onChange={(e) => setSelectedSignalId(e.target.value)}
          className="sm:col-span-5 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200"
        >
          <option value="">Select a signal to attach…</option>
          {signalsQuery.data?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.source ? `@${s.source.name}: ` : ""}
              {s.body.slice(0, 80)}
            </option>
          ))}
        </select>

        <select
          value={stance}
          onChange={(e) => setStance(e.target.value as EvidenceStance)}
          className="sm:col-span-2 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-200"
        >
          <option value="supports">supports</option>
          <option value="contradicts">contradicts</option>
          <option value="context">context</option>
        </select>

        <input
          type="text"
          value={linkNote}
          onChange={(e) => setLinkNote(e.target.value)}
          placeholder="Optional note on why it matters"
          className="sm:col-span-3 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
        />

        <button
          type="submit"
          disabled={!selectedSignalId || attachMutation.isPending}
          className="sm:col-span-2 rounded-lg bg-sky-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
        >
          Attach
        </button>
      </form>

      <section className="space-y-2.5">
        <h2 className="text-sm font-semibold text-white">
          Evidence Ledger ({thesis.evidence.length})
        </h2>
        {thesis.evidence.map((ev) => (
          <div
            key={ev.signal.id}
            className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 space-y-2"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full px-2.5 py-0.5 font-semibold uppercase ${
                    ev.stance === "supports"
                      ? "bg-emerald-500/20 text-emerald-300"
                      : ev.stance === "contradicts"
                        ? "bg-rose-500/20 text-rose-300"
                        : "bg-slate-700 text-slate-300"
                  }`}
                >
                  {ev.stance}
                </span>
                {ev.signal.source && (
                  <span className="text-sky-300">@{ev.signal.source.name}</span>
                )}
                <span className="font-mono text-slate-400">
                  wt={ev.effective_weight.toFixed(2)} (cred {Math.round(ev.source_credibility * 100)}
                  % · rec {Math.round(ev.recency_factor * 100)}% · vant{" "}
                  {Math.round(ev.vantage_factor * 100)}% · echo ×{ev.echo_discount.toFixed(2)})
                </span>
              </div>
              <button
                type="button"
                onClick={() => detachMutation.mutate(ev.signal.id)}
                className="text-slate-500 hover:text-rose-400"
              >
                Detach
              </button>
            </div>
            <p className="text-sm text-slate-100">{ev.signal.body}</p>
            {ev.note && <p className="text-xs italic text-slate-400">Note: {ev.note}</p>}
          </div>
        ))}
      </section>

      <SynthesisPanel thesisId={thesis.id} title="Synthesize Attached Evidence (DeepSeek)" />

      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
        <h2 className="text-sm font-semibold text-white">Record Decision Outcome (Calibration)</h2>
        {thesis.outcome && (
          <p className="text-xs text-emerald-300">
            Recorded: <strong>{thesis.outcome.verdict.replace("_", " ")}</strong>
            {thesis.outcome.realized_return_pct !== null
              ? ` (${thesis.outcome.realized_return_pct}%)`
              : ""}
            {thesis.outcome.retrospective ? ` — ${thesis.outcome.retrospective}` : ""}
          </p>
        )}
        <form onSubmit={onSaveOutcome} className="grid gap-3 sm:grid-cols-4">
          <select
            value={verdict}
            onChange={(e) => setVerdict(e.target.value as ThesisVerdict)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200"
          >
            <option value="correct">correct</option>
            <option value="partially_correct">partially correct</option>
            <option value="incorrect">incorrect</option>
            <option value="inconclusive">inconclusive</option>
          </select>
          <input
            type="number"
            step="0.1"
            value={returnPct}
            onChange={(e) => setReturnPct(e.target.value)}
            placeholder="Return % (optional)"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          />
          <input
            type="text"
            value={retrospective}
            onChange={(e) => setRetrospective(e.target.value)}
            placeholder="Retrospective notes..."
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          />
          <button
            type="submit"
            disabled={outcomeMutation.isPending}
            className="rounded-lg bg-emerald-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
          >
            Save outcome
          </button>
        </form>
      </section>
    </div>
  );
}
