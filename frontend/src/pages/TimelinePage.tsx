import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { api } from "../api/client";
import { SignalCard } from "../components/SignalCard";
import { SynthesisPanel } from "../components/SynthesisPanel";

export function TimelinePage() {
  const { entityType, entityId } = useParams<{
    entityType: "companies" | "themes" | "sources";
    entityId: string;
  }>();

  const validType =
    entityType === "companies" || entityType === "themes" || entityType === "sources"
      ? entityType
      : null;

  const timelineQuery = useQuery({
    queryKey: ["timeline", validType, entityId],
    queryFn: () => api.getTimeline(validType!, entityId!),
    enabled: Boolean(validType && entityId),
  });

  if (!validType || !entityId) {
    return <p className="text-sm text-rose-300">Invalid timeline path.</p>;
  }

  const entityName = String(timelineQuery.data?.entity?.name ?? "Timeline");

  return (
    <div className="space-y-5 max-w-4xl">
      <div className="flex items-center justify-between">
        <div>
          <Link to="/entities" className="text-xs text-sky-400 hover:underline">
            ← Back to entities
          </Link>
          <h1 className="mt-1 text-xl font-semibold text-white">
            {validType === "themes" ? `#${entityName}` : validType === "sources" ? `@${entityName}` : entityName}
          </h1>
          <p className="text-xs text-slate-400 capitalize">
            {timelineQuery.data?.entity_type} timeline · {timelineQuery.data?.signals.length ?? 0}{" "}
            signals
          </p>
        </div>
      </div>

      <SynthesisPanel
        companyId={validType === "companies" ? entityId : undefined}
        themeId={validType === "themes" ? entityId : undefined}
        sourceId={validType === "sources" ? entityId : undefined}
      />

      {timelineQuery.isLoading && <p className="text-sm text-slate-400">Loading timeline...</p>}

      {timelineQuery.data?.signals.length === 0 && (
        <p className="text-sm text-slate-400">No signals linked yet.</p>
      )}

      <div className="relative border-l border-slate-800 pl-5 space-y-4">
        {timelineQuery.data?.signals.map((sig) => (
          <div key={sig.id} className="relative">
            <span className="absolute -left-[25px] top-5 h-2.5 w-2.5 rounded-full bg-sky-400 ring-4 ring-slate-950" />
            <SignalCard signal={sig} />
          </div>
        ))}
      </div>
    </div>
  );
}
