import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";

import { api, ApiError } from "../api/client";
import type { ClaimType, RelatedSignalItem, VantageKind } from "../api/types";
import { SignalCard } from "../components/SignalCard";
import { useAuth } from "../context/AuthContext";

const DRAFT_KEY = "datamix_signal_draft";

function splitCsv(raw: string): string[] {
  return raw
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function CapturePage() {
  const { refresh } = useAuth();
  const queryClient = useQueryClient();

  const [body, setBody] = useState(() => sessionStorage.getItem(DRAFT_KEY) ?? "");
  const [sourceLabel, setSourceLabel] = useState("");
  const [vantage, setVantage] = useState<VantageKind>("other");
  const [claimType, setClaimType] = useState<ClaimType>("observation");
  const [referencePeriod, setReferencePeriod] = useState("");
  const [companiesInput, setCompaniesInput] = useState("");
  const [themesInput, setThemesInput] = useState("");
  const [localOnly, setLocalOnly] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [resurfaced, setResurfaced] = useState<RelatedSignalItem[]>([]);

  useEffect(() => {
    if (body) {
      sessionStorage.setItem(DRAFT_KEY, body);
    } else {
      sessionStorage.removeItem(DRAFT_KEY);
    }
  }, [body]);

  const signalsQuery = useQuery({ queryKey: ["signals"], queryFn: api.listSignals });
  const sourcesQuery = useQuery({ queryKey: ["sources"], queryFn: api.listSources });
  const companiesQuery = useQuery({ queryKey: ["companies"], queryFn: api.listCompanies });
  const themesQuery = useQuery({ queryKey: ["themes"], queryFn: api.listThemes });
  const llmQuery = useQuery({ queryKey: ["llm-settings"], queryFn: api.getLLMSettings });

  const extractMutation = useMutation({
    mutationFn: () => api.extractDraft({ raw_text: body.trim(), local_only: localOnly }),
    onSuccess: (draft) => {
      if (draft.suggested_source && !sourceLabel.trim()) setSourceLabel(draft.suggested_source);
      if (draft.suggested_vantage !== "other") setVantage(draft.suggested_vantage);
      setClaimType(draft.suggested_claim_type);
      if (draft.suggested_reference_period && !referencePeriod.trim()) {
        setReferencePeriod(draft.suggested_reference_period);
      }
      if (draft.suggested_companies.length > 0 && !companiesInput.trim()) {
        setCompaniesInput(draft.suggested_companies.join(", "));
      }
      if (draft.suggested_themes.length > 0 && !themesInput.trim()) {
        setThemesInput(draft.suggested_themes.join(", "));
      }
      setError(null);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Draft extraction failed"),
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      const created = await api.createSignal({
        body: body.trim(),
        source_label: sourceLabel.trim() || null,
        vantage,
        claim_type: claimType,
        reference_period: referencePeriod.trim() || null,
        company_names: splitCsv(companiesInput),
        theme_names: splitCsv(themesInput),
        local_only: localOnly,
      });
      for (const file of files) {
        await api.uploadAttachment(created.id, file);
      }
      return created;
    },
    onSuccess: async (created) => {
      setResurfaced(created.related_signals);
      setBody("");
      setSourceLabel("");
      setVantage("other");
      setClaimType("observation");
      setReferencePeriod("");
      setCompaniesInput("");
      setThemesInput("");
      setLocalOnly(false);
      setFiles([]);
      setError(null);
      sessionStorage.removeItem(DRAFT_KEY);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["signals"] }),
        queryClient.invalidateQueries({ queryKey: ["sources"] }),
        queryClient.invalidateQueries({ queryKey: ["companies"] }),
        queryClient.invalidateQueries({ queryKey: ["themes"] }),
      ]);
      await refresh();
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : "Could not save note");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteSignal(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["signals"] });
      await refresh();
    },
  });

  const onFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files ? Array.from(e.target.files) : [];
    setFiles((prev) => [...prev, ...selected]);
    e.target.value = "";
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!body.trim()) return;
    createMutation.mutate();
  };

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <section className="lg:col-span-5 space-y-4">
        <form
          onSubmit={onSubmit}
          className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 sm:p-5 space-y-3"
        >
          <h1 className="text-base font-semibold text-white">Quick capture</h1>
          <textarea
            rows={4}
            required
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Key snippet from a conversation, founder update, or market observation..."
            className="w-full rounded-xl border border-slate-700 bg-slate-950 p-3 text-sm text-white placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
          />

          <div className="grid gap-2.5 sm:grid-cols-2">
            <div>
              <input
                type="text"
                list="sources-datalist"
                value={sourceLabel}
                onChange={(e) => setSourceLabel(e.target.value)}
                placeholder="@source (e.g. Alex)"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
              />
              <datalist id="sources-datalist">
                {sourcesQuery.data?.map((s) => (
                  <option key={s.id} value={s.name} />
                ))}
              </datalist>
            </div>

            <input
              type="text"
              value={referencePeriod}
              onChange={(e) => setReferencePeriod(e.target.value)}
              placeholder="Period (e.g. Q1 2026)"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>

          <div className="grid gap-2.5 sm:grid-cols-2">
            <select
              aria-label="Source vantage"
              value={vantage}
              onChange={(e) => setVantage(e.target.value as VantageKind)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200"
            >
              <option value="other">Vantage: other / unspecified</option>
              <option value="insider">Vantage: insider / employee</option>
              <option value="customer">Vantage: customer</option>
              <option value="investor">Vantage: investor (bias watch)</option>
              <option value="competitor">Vantage: competitor</option>
              <option value="hearsay">Vantage: secondhand hearsay</option>
              <option value="self">Vantage: direct observation</option>
            </select>

            <select
              aria-label="Claim type"
              value={claimType}
              onChange={(e) => setClaimType(e.target.value as ClaimType)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200"
            >
              <option value="observation">Type: observation</option>
              <option value="fact">Type: fact / metric</option>
              <option value="opinion">Type: opinion</option>
              <option value="prediction">Type: prediction</option>
              <option value="rumor">Type: rumor</option>
            </select>
          </div>

          <div className="grid gap-2.5 sm:grid-cols-2">
            <div>
              <input
                type="text"
                list="companies-datalist"
                value={companiesInput}
                onChange={(e) => setCompaniesInput(e.target.value)}
                placeholder="Companies (comma-separated)"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder:text-slate-500"
              />
              <datalist id="companies-datalist">
                {companiesQuery.data?.map((c) => (
                  <option key={c.id} value={c.name} />
                ))}
              </datalist>
            </div>

            <div>
              <input
                type="text"
                list="themes-datalist"
                value={themesInput}
                onChange={(e) => setThemesInput(e.target.value)}
                placeholder="Themes (comma-separated)"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder:text-slate-500"
              />
              <datalist id="themes-datalist">
                {themesQuery.data?.map((t) => (
                  <option key={t.id} value={t.name} />
                ))}
              </datalist>
            </div>
          </div>

          <label className="flex cursor-pointer items-center justify-center rounded-lg border border-dashed border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-300 hover:border-sky-500">
            <span>+ Add screenshot / photo (auto-OCR in background)</span>
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              multiple
              onChange={onFileChange}
              className="hidden"
            />
          </label>

          {files.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {files.map((file, idx) => (
                <span
                  key={`${file.name}-${idx}`}
                  className="inline-flex items-center gap-1.5 rounded-full bg-slate-800 px-2.5 py-1 text-xs text-slate-200"
                >
                  {file.name}
                  <button
                    type="button"
                    onClick={() => setFiles((prev) => prev.filter((_, i) => i !== idx))}
                    className="text-slate-400 hover:text-rose-300"
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          )}

          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={localOnly}
              onChange={(e) => setLocalOnly(e.target.checked)}
              className="rounded border-slate-600"
            />
            Local only (never send this signal to external LLM APIs)
          </label>

          {error && (
            <p className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </p>
          )}

          <div className="flex gap-2">
            <button
              type="submit"
              disabled={createMutation.isPending || !body.trim()}
              className="flex-1 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
            >
              {createMutation.isPending ? "Saving & resurfacing links..." : "Save signal"}
            </button>
            {llmQuery.data?.configured && llmQuery.data.llm_enabled && !localOnly && (
              <button
                type="button"
                disabled={extractMutation.isPending || body.trim().length < 5}
                onClick={() => extractMutation.mutate()}
                className="rounded-lg border border-indigo-500/50 bg-indigo-500/15 px-3 py-2 text-xs font-medium text-indigo-200 hover:bg-indigo-500/25 disabled:opacity-40"
              >
                {extractMutation.isPending ? "Extracting..." : "Draft extract"}
              </button>
            )}
          </div>
        </form>

        {resurfaced.length > 0 && (
          <div className="rounded-2xl border border-sky-500/40 bg-sky-950/30 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-sky-300">
                Resurfaced from your history
              </h2>
              <button
                type="button"
                onClick={() => setResurfaced([])}
                className="text-xs text-slate-400 hover:text-slate-200"
              >
                Dismiss
              </button>
            </div>
            <div className="space-y-2.5">
              {resurfaced.map((rel) => (
                <div
                  key={rel.id}
                  className="rounded-xl border border-slate-800 bg-slate-950/80 p-3 space-y-1.5 text-xs"
                >
                  <div className="flex flex-wrap items-center gap-2 text-slate-400">
                    {(rel.source_name || rel.source_label) && (
                      <span className="font-medium text-sky-300">
                        @{rel.source_name || rel.source_label}
                      </span>
                    )}
                    <time>{new Date(rel.occurred_at).toLocaleDateString()}</time>
                    {rel.cosine_similarity !== null && (
                      <span className="rounded bg-sky-500/20 px-1.5 py-0.5 text-sky-200">
                        {Math.round(rel.cosine_similarity * 100)}% semantic
                      </span>
                    )}
                    {rel.shared_companies.map((c) => (
                      <span key={c} className="rounded bg-cyan-500/15 px-1.5 py-0.5 text-cyan-200">
                        {c}
                      </span>
                    ))}
                    {rel.shared_themes.map((t) => (
                      <span
                        key={t}
                        className="rounded bg-violet-500/15 px-1.5 py-0.5 text-violet-200"
                      >
                        #{t}
                      </span>
                    ))}
                  </div>
                  <p className="text-slate-200 line-clamp-3">{rel.body}</p>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      <section className="lg:col-span-7 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold text-white">Recent signals</h2>
          <span className="text-xs text-slate-400">
            {signalsQuery.data ? `${signalsQuery.data.length} captured` : ""}
          </span>
        </div>

        {signalsQuery.isLoading && <p className="text-sm text-slate-400">Loading signals...</p>}
        {signalsQuery.data?.length === 0 && (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/40 p-6 text-sm text-slate-400">
            No signals yet. Capture your first note or screenshot on the left.
          </div>
        )}

        {signalsQuery.data?.map((signal) => (
          <SignalCard
            key={signal.id}
            signal={signal}
            onDelete={(id) => deleteMutation.mutate(id)}
          />
        ))}
      </section>
    </div>
  );
}
