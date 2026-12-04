import type { EvalSummary } from "@/lib/api";
import { formatMs } from "@/lib/format";

const ORDER = ["bm25", "vector", "hybrid", "rerank"];
const LABEL: Record<string, string> = {
  bm25: "Keyword (BM25)",
  vector: "Meaning (vector)",
  hybrid: "Hybrid (RRF)",
  rerank: "Hybrid + AI rerank",
};

export function EvalTable({
  latest,
  baseline,
}: {
  latest: Record<string, EvalSummary>;
  baseline?: Record<string, EvalSummary>;
}) {
  const modes = ORDER.filter((m) => latest[m] || baseline?.[m]);
  if (modes.length === 0) {
    return <p className="text-sm text-stone-500">No eval results yet. Run evals/run.py --save.</p>;
  }
  return (
    <div className="overflow-x-auto rounded-xl border border-stone-200 bg-white">
      <table className="w-full min-w-[36rem] text-sm">
        <caption className="sr-only">Offline eval results per retrieval mode</caption>
        <thead className="bg-stone-50 text-left text-xs uppercase tracking-wide text-stone-500">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">Mode</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">nDCG@10</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">MRR</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Recall@20</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">p95</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">$ / 1k</th>
            <th scope="col" className="px-3 py-2 font-medium">Run</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-stone-100 tabular-nums">
          {modes.map((mode) => {
            const row = latest[mode] ?? baseline?.[mode];
            if (!row) return null;
            return (
              <tr key={mode}>
                <th scope="row" className="px-3 py-2 text-left font-medium text-stone-800">
                  {LABEL[mode] ?? mode}
                </th>
                <td className="px-3 py-2 text-right">{row["ndcg@10"].toFixed(3)}</td>
                <td className="px-3 py-2 text-right">{row.mrr.toFixed(3)}</td>
                <td className="px-3 py-2 text-right">{row["recall@20"].toFixed(3)}</td>
                <td className="px-3 py-2 text-right">{formatMs(row.p95_ms)}</td>
                <td className="px-3 py-2 text-right">
                  {row.cost_per_1k_usd != null ? `$${row.cost_per_1k_usd.toFixed(3)}` : "–"}
                </td>
                <td className="px-3 py-2 text-xs text-stone-500">
                  {row.git_sha ?? ""}
                  {row.model_id ? ` · ${row.model_id}` : ""}
                  {row.prompt_version ? ` · ${row.prompt_version}` : ""}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
