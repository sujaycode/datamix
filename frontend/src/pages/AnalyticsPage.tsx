import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { useMemo } from "react";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { CredibilityTier } from "../api/types";
import { EChart } from "../components/EChart";

const TIER_STYLES: Record<CredibilityTier, string> = {
  high: "bg-emerald-500/20 text-emerald-300",
  medium: "bg-amber-500/20 text-amber-300",
  low: "bg-rose-500/20 text-rose-300",
  unverified: "bg-slate-800 text-slate-400",
};

const GRAPH_CATEGORIES = [
  { name: "source", itemStyle: { color: "#38bdf8" } },
  { name: "company", itemStyle: { color: "#22d3ee" } },
  { name: "theme", itemStyle: { color: "#a78bfa" } },
  { name: "thesis", itemStyle: { color: "#34d399" } },
];

export function AnalyticsPage() {
  const matrixQuery = useQuery({
    queryKey: ["credibility-matrix"],
    queryFn: api.getCredibilityMatrix,
  });
  const calibrationQuery = useQuery({
    queryKey: ["calibration"],
    queryFn: api.getCalibrationAnalytics,
  });
  const graphQuery = useQuery({ queryKey: ["entity-graph"], queryFn: api.getEntityGraph });

  const heatmapOption = useMemo<EChartsOption>(() => {
    const matrix = matrixQuery.data;
    if (!matrix || matrix.cells.length === 0) return {};
    const sourceNames = Array.from(new Set(matrix.cells.map((c) => c.source_name)));
    const domains = matrix.domains;
    const data = matrix.cells.map((c) => [
      domains.indexOf(c.domain_name),
      sourceNames.indexOf(c.source_name),
      Math.round(c.mean * 100),
      Math.round(c.ci_low * 100),
      Math.round(c.ci_high * 100),
      c.tier,
      c.resolved_count,
    ]);
    return {
      backgroundColor: "transparent",
      tooltip: {
        formatter: (params: unknown) => {
          const p = params as { value: [number, number, number, number, number, string, number] };
          const [dIdx, sIdx, mean, lo, hi, tier, n] = p.value;
          return `${sourceNames[sIdx]} × ${domains[dIdx]}<br/>Mean: <b>${mean}%</b> (90% CI: ${lo}%–${hi}%)<br/>Tier: ${tier} (n=${n})`;
        },
      },
      grid: { top: 20, bottom: 60, left: 120, right: 30 },
      xAxis: {
        type: "category",
        data: domains,
        axisLabel: { color: "#94a3b8", rotate: 20 },
      },
      yAxis: {
        type: "category",
        data: sourceNames,
        axisLabel: { color: "#e2e8f0" },
      },
      visualMap: {
        min: 0,
        max: 100,
        orient: "horizontal",
        left: "center",
        bottom: 4,
        textStyle: { color: "#94a3b8" },
        inRange: { color: ["#f43f5e", "#f59e0b", "#10b981"] },
      },
      series: [
        {
          type: "heatmap",
          data,
          label: { show: true, color: "#0f172a", formatter: "{@[2]}%" },
        },
      ],
    };
  }, [matrixQuery.data]);

  const calibrationOption = useMemo<EChartsOption>(() => {
    const cal = calibrationQuery.data;
    if (!cal) return {};
    return {
      backgroundColor: "transparent",
      tooltip: { trigger: "axis" },
      legend: { data: ["Stated confidence", "Realized hit rate"], textStyle: { color: "#cbd5e1" } },
      grid: { top: 36, bottom: 36, left: 48, right: 20 },
      xAxis: {
        type: "category",
        data: cal.buckets.map((b) => `${b.label} (${b.count})`),
        axisLabel: { color: "#94a3b8" },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 100,
        axisLabel: { color: "#94a3b8", formatter: "{value}%" },
        splitLine: { lineStyle: { color: "#1e293b" } },
      },
      series: [
        {
          name: "Stated confidence",
          type: "bar",
          data: cal.buckets.map((b) =>
            b.avg_confidence !== null ? Math.round(b.avg_confidence * 100) : null,
          ),
          itemStyle: { color: "#38bdf8" },
        },
        {
          name: "Realized hit rate",
          type: "bar",
          data: cal.buckets.map((b) =>
            b.actual_rate !== null ? Math.round(b.actual_rate * 100) : null,
          ),
          itemStyle: { color: "#34d399" },
        },
      ],
    };
  }, [calibrationQuery.data]);

  const velocityOption = useMemo<EChartsOption>(() => {
    const vel = calibrationQuery.data?.monthly_velocity ?? [];
    return {
      backgroundColor: "transparent",
      tooltip: { trigger: "axis" },
      legend: { data: ["Total", "Confirmed", "Refuted"], textStyle: { color: "#cbd5e1" } },
      grid: { top: 36, bottom: 36, left: 42, right: 20 },
      xAxis: { type: "category", data: vel.map((v) => v.month), axisLabel: { color: "#94a3b8" } },
      yAxis: {
        type: "value",
        axisLabel: { color: "#94a3b8" },
        splitLine: { lineStyle: { color: "#1e293b" } },
      },
      series: [
        { name: "Total", type: "bar", data: vel.map((v) => v.total), itemStyle: { color: "#475569" } },
        {
          name: "Confirmed",
          type: "line",
          data: vel.map((v) => v.confirmed),
          itemStyle: { color: "#34d399" },
        },
        {
          name: "Refuted",
          type: "line",
          data: vel.map((v) => v.refuted),
          itemStyle: { color: "#f43f5e" },
        },
      ],
    };
  }, [calibrationQuery.data]);

  const graphOption = useMemo<EChartsOption>(() => {
    const g = graphQuery.data;
    if (!g || g.nodes.length === 0) return {};
    return {
      backgroundColor: "transparent",
      tooltip: {},
      legend: { data: GRAPH_CATEGORIES.map((c) => c.name), textStyle: { color: "#cbd5e1" } },
      series: [
        {
          type: "graph",
          layout: "force",
          roam: true,
          draggable: true,
          categories: GRAPH_CATEGORIES,
          label: { show: true, position: "right", color: "#e2e8f0", fontSize: 11 },
          force: { repulsion: 160, edgeLength: [50, 120] },
          data: g.nodes.map((n) => ({
            id: n.id,
            name: n.label,
            category: GRAPH_CATEGORIES.findIndex((c) => c.name === n.category),
            symbolSize: Math.min(34, 12 + n.weight * 3),
            value: n.weight,
          })),
          links: g.edges.map((e) => ({
            source: e.source,
            target: e.target,
            value: e.weight,
            lineStyle: { width: Math.min(5, 1 + e.weight * 0.7), color: "#475569", opacity: 0.75 },
          })),
        },
      ],
    };
  }, [graphQuery.data]);

  const cal = calibrationQuery.data;
  const matrix = matrixQuery.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-white">Credibility & Calibration Analytics</h1>
        <p className="text-xs text-slate-400">
          Bayesian Beta-Binomial source×domain estimates (90% credible intervals + 365-day recency
          half-life + vantage weights) and decision Brier calibration.
        </p>
      </div>

      <section className="grid gap-3 sm:grid-cols-4">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
          <p className="text-xs text-slate-400">Brier Score (lower is better)</p>
          <p className="mt-1 text-2xl font-mono font-semibold text-sky-300">
            {cal?.brier_score !== null && cal?.brier_score !== undefined
              ? cal.brier_score.toFixed(3)
              : "—"}
          </p>
          <p className="text-[11px] text-slate-500">0.00 perfect · 0.25 coin flip</p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
          <p className="text-xs text-slate-400">Scored Theses</p>
          <p className="mt-1 text-2xl font-mono font-semibold text-white">
            {cal?.scored_theses ?? 0}
          </p>
          <p className="text-[11px] text-slate-500">Resolved non-inconclusive</p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
          <p className="text-xs text-slate-400">Avg Confidence vs Realized</p>
          <p className="mt-1 text-2xl font-mono font-semibold text-emerald-300">
            {cal?.avg_confidence !== null && cal?.avg_confidence !== undefined
              ? `${Math.round(cal.avg_confidence * 100)}% / ${Math.round((cal.realized_accuracy ?? 0) * 100)}%`
              : "—"}
          </p>
          <p className="text-[11px] text-slate-500">Stated / actual accuracy</p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
          <p className="text-xs text-slate-400">Tracked Sources</p>
          <p className="mt-1 text-2xl font-mono font-semibold text-white">
            {matrix?.sources.length ?? 0}
          </p>
          <p className="text-[11px] text-slate-500">{matrix?.domains.length ?? 0} active domains</p>
        </div>
      </section>

      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
        <h2 className="text-base font-semibold text-white">Source × Domain Credibility Matrix</h2>
        {matrix && matrix.cells.length > 0 ? (
          <EChart option={heatmapOption} height={320} />
        ) : (
          <p className="text-xs text-slate-400">
            Mark outcomes on signals (Confirmed / Partially true / Refuted) to populate the
            credibility matrix.
          </p>
        )}

        {matrix && matrix.sources.length > 0 && (
          <div className="overflow-x-auto pt-2">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-3">Source</th>
                  <th className="py-2 pr-3">Tier</th>
                  <th className="py-2 pr-3">Posterior Mean</th>
                  <th className="py-2 pr-3">90% Credible Interval</th>
                  <th className="py-2 pr-3">Record (C / P / R)</th>
                  <th className="py-2">Eff. N</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {matrix.sources.map((s) => (
                  <tr key={s.source_id}>
                    <td className="py-2 pr-3 font-medium">
                      <Link
                        to={`/timelines/sources/${s.source_id}`}
                        className="text-sky-300 hover:underline"
                      >
                        @{s.source_name}
                      </Link>
                    </td>
                    <td className="py-2 pr-3">
                      <span className={`rounded-full px-2 py-0.5 ${TIER_STYLES[s.tier]}`}>
                        {s.tier}
                      </span>
                    </td>
                    <td className="py-2 pr-3 font-mono text-white">{Math.round(s.mean * 100)}%</td>
                    <td className="py-2 pr-3 font-mono text-slate-300">
                      [{Math.round(s.ci_low * 100)}% – {Math.round(s.ci_high * 100)}%]
                    </td>
                    <td className="py-2 pr-3 font-mono text-slate-400">
                      {s.confirmed_count} / {s.partially_true_count} / {s.refuted_count}
                    </td>
                    <td className="py-2 font-mono text-slate-400">{s.effective_n.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-2">
          <h2 className="text-base font-semibold text-white">Decision Calibration</h2>
          <EChart option={calibrationOption} height={280} />
        </div>
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-2">
          <h2 className="text-base font-semibold text-white">Monthly Signal Velocity</h2>
          <EChart option={velocityOption} height={280} />
        </div>
      </section>

      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-2">
        <h2 className="text-base font-semibold text-white">Entity & Influence Graph</h2>
        <p className="text-xs text-slate-400">
          Drag nodes or zoom to spot clusters and single-source bottlenecks across companies,
          themes, and theses.
        </p>
        {graphQuery.data && graphQuery.data.nodes.length > 0 ? (
          <EChart option={graphOption} height={420} />
        ) : (
          <p className="text-xs text-slate-400">Capture signals with linked entities to see the graph.</p>
        )}
      </section>
    </div>
  );
}
