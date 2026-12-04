export type Mode = "rerank" | "hybrid" | "bm25" | "vector";

export const MODE_VALUES: readonly Mode[] = ["rerank", "hybrid", "bm25", "vector"];

export function isMode(value: unknown): value is Mode {
  return MODE_VALUES.includes(value as Mode);
}

export type Path =
  | "rerank"
  | "hybrid"
  | "bm25"
  | "vector"
  | "fallback-timeout"
  | "fallback-error"
  | "fallback-budget"
  | "fallback-disabled";

export interface ResultItem {
  rank: number;
  id: string;
  name: string;
  brand: string | null;
  shelf: string;
  quantity: string | null;
  image_url: string | null;
  labels: string[];
  allergens: string[];
  nutriscore: string | null;
  nutrition: Record<string, number>;
  reason: string | null;
}

export interface SearchResponse {
  query: string;
  mode: Mode;
  path: Path;
  fallback: boolean;
  results: ResultItem[];
  latency_ms: number;
  retrieve_ms: number;
  rerank_ms: number | null;
  model_id: string | null;
  prompt_version: string | null;
  cost_usd: number;
}

export interface EvalSummary {
  "ndcg@10": number;
  mrr: number;
  "recall@20": number;
  "unjudged@10"?: number;
  p50_ms?: number;
  p95_ms?: number;
  cost_per_1k_usd?: number;
  run_at?: string;
  git_sha?: string;
  model_id?: string | null;
  prompt_version?: string | null;
  by_type?: Record<string, { n: number; "ndcg@10": number; mrr: number; "recall@20": number }>;
}

export interface MetricsResponse {
  window_days: number;
  queries: number;
  queries_per_day: number;
  fallback_rate: number;
  rerank_rate: number;
  p50_ms: number;
  p95_ms: number;
  p95_rerank_ms: number;
  p95_baseline_ms: number;
  cost_usd: number;
  cost_per_1k_usd: number;
  tokens: { input: number; output: number };
  daily: { day: string; queries: number; fallbacks: number; cost_usd: number; p95_ms: number }[];
  paths: Record<string, number>;
  daily_budget_usd: number;
  spent_today_usd: number;
  evals: {
    baseline?: { modes: Record<string, EvalSummary>; tolerance: number };
    latest: Record<string, EvalSummary & { file: string; mode: string }>;
  };
}

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(
  /\/$/,
  "",
);

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError("Can't reach the search service. Check your connection and try again.", 0);
  }
  if (!res.ok) {
    let detail = "";
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // not JSON: use the generic message below
    }
    if (res.status === 429) detail ||= "Too many searches. Try again in a minute.";
    throw new ApiError(detail || `Search failed (${res.status}). Try again.`, res.status);
  }
  return (await res.json()) as T;
}

export function search(query: string, mode: Mode, signal?: AbortSignal): Promise<SearchResponse> {
  return request<SearchResponse>(
    "/search",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, mode }),
    },
    signal,
  );
}

export function getMetrics(days = 7): Promise<MetricsResponse> {
  return request<MetricsResponse>(`/metrics?days=${days}`);
}
