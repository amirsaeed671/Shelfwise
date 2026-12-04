import type { SearchResponse } from "@/lib/api";
import { FALLBACK_COPY, formatMs, isFallback } from "@/lib/format";

const MODE_LABEL: Record<string, string> = {
  rerank: "AI-ranked",
  hybrid: "Hybrid (keyword + meaning)",
  bm25: "Keyword only (BM25)",
  vector: "Meaning only (vector)",
};

export function StatusBar({ data }: { data: SearchResponse }) {
  const fallback = isFallback(data.path) ? FALLBACK_COPY[data.path] : undefined;
  return (
    <div className="space-y-2">
      {fallback ? (
        <div
          role="status"
          data-testid="fallback-badge"
          className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900"
        >
          <span className="rounded bg-amber-200 px-1.5 py-0.5 text-xs font-semibold uppercase tracking-wide">
            {fallback.label}
          </span>
          <span>{fallback.detail}</span>
        </div>
      ) : null}
      <p className="text-xs text-stone-500" data-testid="search-meta">
        {data.results.length} results · {fallback ? "Hybrid (fallback)" : MODE_LABEL[data.path] ?? data.path} ·{" "}
        {formatMs(data.latency_ms)}
        {data.rerank_ms != null && !fallback ? ` (AI ${formatMs(data.rerank_ms)})` : ""}
        {data.model_id && !fallback ? ` · ${data.model_id}, prompt ${data.prompt_version}` : ""}
      </p>
    </div>
  );
}
