import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { SourceKind, VantageKind } from "../api/types";

type Tab = "companies" | "themes" | "sources";

export function EntitiesPage() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<Tab>("companies");
  const [name, setName] = useState("");
  const [extra, setExtra] = useState("");
  const [sourceKind, setSourceKind] = useState<SourceKind>("person");
  const [vantage, setVantage] = useState<VantageKind>("other");
  const [error, setError] = useState<string | null>(null);

  const companiesQuery = useQuery({ queryKey: ["companies"], queryFn: api.listCompanies });
  const themesQuery = useQuery({ queryKey: ["themes"], queryFn: api.listThemes });
  const sourcesQuery = useQuery({ queryKey: ["sources"], queryFn: api.listSources });

  const createMutation = useMutation({
    mutationFn: async () => {
      if (tab === "companies") {
        await api.createCompany({ name: name.trim(), stage: extra.trim() || null });
      } else if (tab === "themes") {
        await api.createTheme({ name: name.trim(), description: extra.trim() || null });
      } else {
        await api.createSource({
          name: name.trim(),
          kind: sourceKind,
          default_vantage: vantage,
          bio: extra.trim() || null,
        });
      }
    },
    onSuccess: async () => {
      setName("");
      setExtra("");
      setError(null);
      await queryClient.invalidateQueries({ queryKey: [tab] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not create"),
  });

  const deleteMutation = useMutation({
    mutationFn: async (id: string) => {
      if (tab === "companies") await api.deleteCompany(id);
      else if (tab === "themes") await api.deleteTheme(id);
      else await api.deleteSource(id);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [tab] }),
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    createMutation.mutate();
  };

  return (
    <div className="space-y-5 max-w-4xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-white">Entities & Timelines</h1>
        <div className="flex gap-1 rounded-xl border border-slate-800 bg-slate-900 p-1 text-xs">
          {(["companies", "themes", "sources"] as Tab[]).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => {
                setTab(t);
                setError(null);
              }}
              className={`rounded-lg px-3 py-1.5 capitalize font-medium ${
                tab === t ? "bg-sky-500 text-slate-950" : "text-slate-300 hover:bg-slate-800"
              }`}
            >
              {t}
            </button>
          ))}
        </div>
      </div>

      <form
        onSubmit={onSubmit}
        className="flex flex-col gap-2 rounded-2xl border border-slate-800 bg-slate-900/60 p-4 sm:flex-row"
      >
        <input
          type="text"
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={
            tab === "companies"
              ? "Company name (e.g. Acme AI)"
              : tab === "themes"
                ? "Theme (e.g. Inference Economics)"
                : "Source name (e.g. Alex Chen)"
          }
          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        />

        {tab === "sources" && (
          <>
            <select
              value={sourceKind}
              onChange={(e) => setSourceKind(e.target.value as SourceKind)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-200"
            >
              <option value="person">person</option>
              <option value="publication">publication</option>
              <option value="podcast">podcast</option>
              <option value="community">community</option>
              <option value="self">self</option>
              <option value="other">other</option>
            </select>
            <select
              value={vantage}
              onChange={(e) => setVantage(e.target.value as VantageKind)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-200"
            >
              <option value="other">vantage: other</option>
              <option value="insider">insider</option>
              <option value="customer">customer</option>
              <option value="investor">investor</option>
              <option value="competitor">competitor</option>
              <option value="hearsay">hearsay</option>
              <option value="self">self</option>
            </select>
          </>
        )}

        <input
          type="text"
          value={extra}
          onChange={(e) => setExtra(e.target.value)}
          placeholder={
            tab === "companies" ? "Stage (optional)" : tab === "themes" ? "Description" : "Bio"
          }
          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        />

        <button
          type="submit"
          className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400"
        >
          Add
        </button>
      </form>

      {error && <p className="text-xs text-rose-300">{error}</p>}

      <div className="grid gap-3 sm:grid-cols-2">
        {tab === "companies" &&
          companiesQuery.data?.map((c) => (
            <div
              key={c.id}
              className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 flex items-center justify-between gap-3"
            >
              <div>
                <p className="font-semibold text-white">{c.name}</p>
                <p className="text-xs text-slate-400">
                  {c.stage ? `${c.stage} · ` : ""}
                  {c.signal_count} signals
                </p>
              </div>
              <div className="flex items-center gap-3 text-xs">
                <Link
                  to={`/timelines/companies/${c.id}`}
                  className="text-sky-300 hover:underline font-medium"
                >
                  Timeline →
                </Link>
                <button
                  type="button"
                  onClick={() => deleteMutation.mutate(c.id)}
                  className="text-slate-500 hover:text-rose-400"
                >
                  Delete
                </button>
              </div>
            </div>
          ))}

        {tab === "themes" &&
          themesQuery.data?.map((t) => (
            <div
              key={t.id}
              className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 flex items-center justify-between gap-3"
            >
              <div>
                <p className="font-semibold text-white">#{t.name}</p>
                <p className="text-xs text-slate-400">
                  {t.description ? `${t.description} · ` : ""}
                  {t.signal_count} signals
                </p>
              </div>
              <div className="flex items-center gap-3 text-xs">
                <Link
                  to={`/timelines/themes/${t.id}`}
                  className="text-sky-300 hover:underline font-medium"
                >
                  Timeline →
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
          ))}

        {tab === "sources" &&
          sourcesQuery.data?.map((s) => (
            <div
              key={s.id}
              className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 flex items-center justify-between gap-3"
            >
              <div>
                <p className="font-semibold text-white">@{s.name}</p>
                <p className="text-xs text-slate-400">
                  {s.kind} · {s.default_vantage} · {s.signal_count} signals
                </p>
              </div>
              <div className="flex items-center gap-3 text-xs">
                <Link
                  to={`/timelines/sources/${s.id}`}
                  className="text-sky-300 hover:underline font-medium"
                >
                  Timeline →
                </Link>
                <button
                  type="button"
                  onClick={() => deleteMutation.mutate(s.id)}
                  className="text-slate-500 hover:text-rose-400"
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
      </div>
    </div>
  );
}
