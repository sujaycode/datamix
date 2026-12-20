import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";

import { api, ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";

const DRAFT_KEY = "datamix_signal_draft";

export function CapturePage() {
  const { refresh } = useAuth();
  const queryClient = useQueryClient();

  const [body, setBody] = useState(() => sessionStorage.getItem(DRAFT_KEY) ?? "");
  const [sourceLabel, setSourceLabel] = useState("");
  const [localOnly, setLocalOnly] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (body) {
      sessionStorage.setItem(DRAFT_KEY, body);
    } else {
      sessionStorage.removeItem(DRAFT_KEY);
    }
  }, [body]);

  const signalsQuery = useQuery({
    queryKey: ["signals"],
    queryFn: api.listSignals,
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      const created = await api.createSignal({
        body: body.trim(),
        source_label: sourceLabel.trim() || null,
        local_only: localOnly,
      });
      for (const file of files) {
        await api.uploadAttachment(created.id, file);
      }
      return created;
    },
    onSuccess: async () => {
      setBody("");
      setSourceLabel("");
      setLocalOnly(false);
      setFiles([]);
      setError(null);
      sessionStorage.removeItem(DRAFT_KEY);
      await queryClient.invalidateQueries({ queryKey: ["signals"] });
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
      <section className="lg:col-span-5">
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

          <div className="grid gap-3 sm:grid-cols-2">
            <input
              type="text"
              value={sourceLabel}
              onChange={(e) => setSourceLabel(e.target.value)}
              placeholder="@source (e.g. Alex / podcast)"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
            />
            <label className="flex cursor-pointer items-center justify-center rounded-lg border border-dashed border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-300 hover:border-sky-500">
              <span>+ Add screenshot / photo</span>
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                multiple
                onChange={onFileChange}
                className="hidden"
              />
            </label>
          </div>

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

          <button
            type="submit"
            disabled={createMutation.isPending || !body.trim()}
            className="w-full rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
          >
            {createMutation.isPending ? "Saving..." : "Save signal"}
          </button>
        </form>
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
          <article
            key={signal.id}
            className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 space-y-2.5"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                {signal.source_label && (
                  <span className="rounded-full bg-sky-500/15 px-2.5 py-0.5 font-medium text-sky-300">
                    {signal.source_label}
                  </span>
                )}
                {signal.local_only && (
                  <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 font-medium text-emerald-300">
                    Local only
                  </span>
                )}
                <time className="text-slate-500">
                  {new Date(signal.occurred_at).toLocaleString()}
                </time>
              </div>
              <button
                type="button"
                onClick={() => deleteMutation.mutate(signal.id)}
                className="text-xs text-slate-500 hover:text-rose-400"
              >
                Delete
              </button>
            </div>

            <p className="whitespace-pre-wrap text-sm text-slate-100">{signal.body}</p>

            {signal.attachments.length > 0 && (
              <div className="grid grid-cols-2 gap-2 pt-1 sm:grid-cols-3">
                {signal.attachments.map((att) => (
                  <a
                    key={att.id}
                    href={`/api/v1/attachments/${att.id}`}
                    target="_blank"
                    rel="noreferrer"
                    className="block overflow-hidden rounded-lg border border-slate-800 bg-slate-950"
                  >
                    <img
                      src={`/api/v1/attachments/${att.id}`}
                      alt="Signal attachment"
                      loading="lazy"
                      className="h-32 w-full object-cover"
                    />
                  </a>
                ))}
              </div>
            )}
          </article>
        ))}
      </section>
    </div>
  );
}
