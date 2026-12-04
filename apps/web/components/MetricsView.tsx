"use client";

import { useEffect, useState } from "react";
import { ApiError, getMetrics, type MetricsResponse } from "@/lib/api";
import { formatMs, formatPct, formatUsd } from "@/lib/format";
import { EvalTable } from "./EvalTable";
import { StatTile } from "./StatTile";

const TARGET_RERANK_P95 = 2500;
const TARGET_BASELINE_P95 = 400;

export function MetricsView() {
  const [days, setDays] = useState(7);
  const [data, setData] = useState<MetricsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getMetrics(days)
      .then((m) => {
        if (!live) return;
        setData(m);
        setError(null);
      })
      .catch((err: unknown) => {
        if (live) setError(err instanceof ApiError ? err.message : "Couldn't load metrics.");
      });
    return () => {
      live = false;
    };
  }, [days]);

  if (error) {
    return (
      <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
        {error}
      </div>
    );
  }
  if (!data) return <p className="text-sm text-stone-500">Loading metrics…</p>;

  const budgetLeft = Math.max(0, data.daily_budget_usd - data.spent_today_usd);
  return (
    <div className="space-y-8">
      <section className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <h2 className="text-lg font-semibold">Live traffic</h2>
          <label className="text-sm text-stone-600">
            Window{" "}
            <select
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
              className="ml-1 rounded-md border border-stone-300 bg-white px-2 py-1"
            >
              <option value={1}>24 hours</option>
              <option value={7}>7 days</option>
              <option value={30}>30 days</option>
            </select>
          </label>
        </div>
        {data.queries === 0 ? (
          <p className="text-sm text-stone-500">No searches in this window yet.</p>
        ) : null}
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatTile label="Searches" value={data.queries.toLocaleString()} hint={`${data.queries_per_day.toFixed(1)} per day`} />
          <StatTile
            label="p95 with AI rerank"
            value={formatMs(data.p95_rerank_ms)}
            status={
              data.p95_rerank_ms
                ? { ok: data.p95_rerank_ms < TARGET_RERANK_P95, text: `target < ${formatMs(TARGET_RERANK_P95)}` }
                : undefined
            }
          />
          <StatTile
            label="p95 baseline"
            value={formatMs(data.p95_baseline_ms)}
            status={
              data.p95_baseline_ms
                ? { ok: data.p95_baseline_ms < TARGET_BASELINE_P95, text: `target < ${formatMs(TARGET_BASELINE_P95)}` }
                : undefined
            }
            hint="Searches served without the model"
          />
          <StatTile label="Fallback rate" value={formatPct(data.fallback_rate)} hint="Rerank requests served by hybrid instead" />
          <StatTile label="Cost per 1k searches" value={formatUsd(data.cost_per_1k_usd, 3)} hint={`${formatUsd(data.cost_usd, 4)} in this window`} />
          <StatTile
            label="Budget left today"
            value={formatUsd(budgetLeft, 3)}
            hint={`of ${formatUsd(data.daily_budget_usd, 2)} daily cap (UTC)`}
          />
          <StatTile label="Tokens in / out" value={`${(data.tokens.input / 1000).toFixed(1)}k / ${(data.tokens.output / 1000).toFixed(1)}k`} />
          <StatTile label="Reranked" value={formatPct(data.rerank_rate)} hint="Share of searches the model ranked" />
        </div>
      </section>

      {Object.keys(data.paths).length > 0 ? (
        <section className="space-y-3">
          <h2 className="text-lg font-semibold">How searches were served</h2>
          <div className="overflow-x-auto rounded-xl border border-stone-200 bg-white">
            <table className="w-full text-sm">
              <thead className="bg-stone-50 text-left text-xs uppercase tracking-wide text-stone-500">
                <tr>
                  <th scope="col" className="px-3 py-2 font-medium">Path</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Searches</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Share</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100 tabular-nums">
                {Object.entries(data.paths)
                  .sort((a, b) => b[1] - a[1])
                  .map(([path, n]) => (
                    <tr key={path}>
                      <th scope="row" className="px-3 py-2 text-left font-mono text-xs font-normal">{path}</th>
                      <td className="px-3 py-2 text-right">{n.toLocaleString()}</td>
                      <td className="px-3 py-2 text-right">{formatPct(n / data.queries)}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {data.daily.length > 0 ? (
        <section className="space-y-3">
          <h2 className="text-lg font-semibold">By day</h2>
          <div className="overflow-x-auto rounded-xl border border-stone-200 bg-white">
            <table className="w-full text-sm">
              <thead className="bg-stone-50 text-left text-xs uppercase tracking-wide text-stone-500">
                <tr>
                  <th scope="col" className="px-3 py-2 font-medium">Day (UTC)</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Searches</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Fallbacks</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">p95</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100 tabular-nums">
                {data.daily.map((d) => (
                  <tr key={d.day}>
                    <th scope="row" className="px-3 py-2 text-left font-normal">{d.day}</th>
                    <td className="px-3 py-2 text-right">{d.queries}</td>
                    <td className="px-3 py-2 text-right">{d.fallbacks}</td>
                    <td className="px-3 py-2 text-right">{formatMs(d.p95_ms)}</td>
                    <td className="px-3 py-2 text-right">{formatUsd(d.cost_usd, 4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Offline evals</h2>
        <p className="text-sm text-stone-600">
          60 labelled queries, re-run in CI on every change. A drop of more than 0.02 nDCG@10
          against the committed baseline fails the build.
        </p>
        <EvalTable latest={data.evals.latest} baseline={data.evals.baseline?.modes} />
      </section>
    </div>
  );
}
