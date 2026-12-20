import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api } from "../api/client";
import { SignalCard } from "../components/SignalCard";

export function SearchPage() {
  const [input, setInput] = useState("");
  const [submitted, setSubmitted] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [themeId, setThemeId] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [claimType, setClaimType] = useState("");
  const [vantage, setVantage] = useState("");

  const companiesQuery = useQuery({ queryKey: ["companies"], queryFn: api.listCompanies });
  const themesQuery = useQuery({ queryKey: ["themes"], queryFn: api.listThemes });
  const sourcesQuery = useQuery({ queryKey: ["sources"], queryFn: api.listSources });

  const searchQuery = useQuery({
    queryKey: ["search", submitted, companyId, themeId, sourceId, claimType, vantage],
    queryFn: () =>
      api.searchSignals({
        q: submitted,
        company_id: companyId || undefined,
        theme_id: themeId || undefined,
        source_id: sourceId || undefined,
        claim_type: claimType || undefined,
        vantage: vantage || undefined,
      }),
    enabled: submitted.trim().length > 0,
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(input.trim());
  };

  return (
    <div className="space-y-5 max-w-4xl">
      <div>
        <h1 className="text-xl font-semibold text-white">Hybrid Search</h1>
        <p className="text-xs text-slate-400">
          Combines local semantic embeddings (pgvector) and full-text search (tsvector + screenshot
          OCR) via Reciprocal Rank Fusion.
        </p>
      </div>

      <form
        onSubmit={onSubmit}
        className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 space-y-3"
      >
        <div className="flex gap-2">
          <input
            type="search"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Search claims, concepts, companies, or text inside screenshots..."
            className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
          />
          <button
            type="submit"
            className="rounded-xl bg-sky-500 px-5 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400"
          >
            Search
          </button>
        </div>

        <div className="grid gap-2 sm:grid-cols-5">
          <select
            value={companyId}
            onChange={(e) => setCompanyId(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All companies</option>
            {companiesQuery.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          <select
            value={themeId}
            onChange={(e) => setThemeId(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All themes</option>
            {themesQuery.data?.map((t) => (
              <option key={t.id} value={t.id}>
                #{t.name}
              </option>
            ))}
          </select>

          <select
            value={sourceId}
            onChange={(e) => setSourceId(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All sources</option>
            {sourcesQuery.data?.map((s) => (
              <option key={s.id} value={s.id}>
                @{s.name}
              </option>
            ))}
          </select>

          <select
            value={claimType}
            onChange={(e) => setClaimType(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All types</option>
            <option value="fact">fact</option>
            <option value="opinion">opinion</option>
            <option value="prediction">prediction</option>
            <option value="rumor">rumor</option>
            <option value="observation">observation</option>
          </select>

          <select
            value={vantage}
            onChange={(e) => setVantage(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All vantages</option>
            <option value="insider">insider</option>
            <option value="customer">customer</option>
            <option value="investor">investor</option>
            <option value="competitor">competitor</option>
            <option value="hearsay">hearsay</option>
            <option value="self">self</option>
          </select>
        </div>
      </form>

      {searchQuery.isFetching && <p className="text-sm text-slate-400">Searching...</p>}

      {searchQuery.data && searchQuery.data.results.length === 0 && (
        <p className="text-sm text-slate-400">No matching signals found.</p>
      )}

      <div className="space-y-3">
        {searchQuery.data?.results.map((hit) => (
          <SignalCard
            key={hit.signal.id}
            signal={hit.signal}
            extraBadges={
              <>
                {hit.cosine_similarity !== null && (
                  <span className="rounded-full bg-sky-500/20 px-2 py-0.5 text-sky-200">
                    {Math.round(hit.cosine_similarity * 100)}% semantic
                  </span>
                )}
                {hit.lexical_rank !== null && (
                  <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-emerald-200">
                    keyword #{hit.lexical_rank}
                  </span>
                )}
              </>
            }
          />
        ))}
      </div>
    </div>
  );
}
