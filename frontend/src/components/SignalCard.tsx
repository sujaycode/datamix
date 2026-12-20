import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { SignalItem, SignalVerdict } from "../api/types";

interface Props {
  signal: SignalItem;
  onDelete?: (id: string) => void;
  extraBadges?: React.ReactNode;
  allowOutcomeEdit?: boolean;
}

const OUTCOME_STYLES: Record<SignalVerdict, string> = {
  confirmed: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
  partially_true: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  refuted: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  inconclusive: "bg-slate-700/60 text-slate-300 border-slate-600",
};

export function SignalCard({ signal, onDelete, extraBadges, allowOutcomeEdit = true }: Props) {
  const queryClient = useQueryClient();

  const outcomeMutation = useMutation({
    mutationFn: async (verdict: string) => {
      if (!verdict) {
        await api.deleteSignalOutcome(signal.id);
      } else {
        await api.upsertSignalOutcome(signal.id, { verdict: verdict as SignalVerdict });
      }
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["signals"] }),
        queryClient.invalidateQueries({ queryKey: ["search"] }),
        queryClient.invalidateQueries({ queryKey: ["timeline"] }),
        queryClient.invalidateQueries({ queryKey: ["credibility-matrix"] }),
        queryClient.invalidateQueries({ queryKey: ["calibration"] }),
      ]);
    },
  });

  return (
    <article className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 space-y-2.5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {signal.source ? (
            <Link
              to={`/timelines/sources/${signal.source.id}`}
              className="rounded-full bg-sky-500/15 px-2.5 py-0.5 font-medium text-sky-300 hover:bg-sky-500/25"
            >
              @{signal.source.name}
            </Link>
          ) : (
            signal.source_label && (
              <span className="rounded-full bg-sky-500/15 px-2.5 py-0.5 font-medium text-sky-300">
                {signal.source_label}
              </span>
            )
          )}

          {signal.vantage !== "other" && (
            <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-amber-300">
              {signal.vantage}
            </span>
          )}

          <span className="rounded-full bg-slate-800 px-2 py-0.5 text-slate-300">
            {signal.claim_type}
          </span>

          {signal.reference_period && (
            <span className="rounded-full bg-indigo-500/15 px-2 py-0.5 text-indigo-300">
              {signal.reference_period}
            </span>
          )}

          {signal.outcome && (
            <span
              className={`rounded-full border px-2 py-0.5 font-medium ${OUTCOME_STYLES[signal.outcome.verdict]}`}
            >
              {signal.outcome.verdict.replace("_", " ")}
            </span>
          )}

          {signal.local_only && (
            <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 font-medium text-emerald-300">
              Local only
            </span>
          )}

          {extraBadges}

          <time className="text-slate-500">{new Date(signal.occurred_at).toLocaleString()}</time>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {allowOutcomeEdit && (
            <select
              aria-label="Signal outcome"
              value={signal.outcome?.verdict ?? ""}
              disabled={outcomeMutation.isPending}
              onChange={(e) => outcomeMutation.mutate(e.target.value)}
              className="rounded-md border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-[11px] text-slate-300"
            >
              <option value="">Outcome…</option>
              <option value="confirmed">Confirmed</option>
              <option value="partially_true">Partially true</option>
              <option value="refuted">Refuted</option>
              <option value="inconclusive">Inconclusive</option>
            </select>
          )}
          {onDelete && (
            <button
              type="button"
              onClick={() => onDelete(signal.id)}
              className="text-xs text-slate-500 hover:text-rose-400"
            >
              Delete
            </button>
          )}
        </div>
      </div>

      <p className="whitespace-pre-wrap text-sm text-slate-100">{signal.body}</p>

      {(signal.companies.length > 0 || signal.themes.length > 0) && (
        <div className="flex flex-wrap gap-1.5 text-xs">
          {signal.companies.map((c) => (
            <Link
              key={c.id}
              to={`/timelines/companies/${c.id}`}
              className="rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-cyan-200 hover:bg-cyan-500/20"
            >
              {c.name}
            </Link>
          ))}
          {signal.themes.map((t) => (
            <Link
              key={t.id}
              to={`/timelines/themes/${t.id}`}
              className="rounded-md border border-violet-500/30 bg-violet-500/10 px-2 py-0.5 text-violet-200 hover:bg-violet-500/20"
            >
              #{t.name}
            </Link>
          ))}
        </div>
      )}

      {signal.attachments.length > 0 && (
        <div className="space-y-2 pt-1">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {signal.attachments.map((att) => (
              <div
                key={att.id}
                className="overflow-hidden rounded-lg border border-slate-800 bg-slate-950"
              >
                <a href={`/api/v1/attachments/${att.id}`} target="_blank" rel="noreferrer">
                  <img
                    src={`/api/v1/attachments/${att.id}`}
                    alt="Signal attachment"
                    loading="lazy"
                    className="h-32 w-full object-cover"
                  />
                </a>
                <div className="px-2 py-1 text-[10px] text-slate-400 flex items-center justify-between">
                  <span>OCR: {att.ocr_status}</span>
                  <span>
                    {att.width}×{att.height}
                  </span>
                </div>
              </div>
            ))}
          </div>
          {signal.attachments.some((a) => a.ocr_text) && (
            <details className="rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs text-slate-300">
              <summary className="cursor-pointer font-medium text-slate-400">
                Extracted screenshot text
              </summary>
              <div className="mt-2 space-y-1.5 whitespace-pre-wrap font-mono text-[11px]">
                {signal.attachments
                  .filter((a) => a.ocr_text)
                  .map((a) => (
                    <p key={a.id}>{a.ocr_text}</p>
                  ))}
              </div>
            </details>
          )}
        </div>
      )}
    </article>
  );
}
