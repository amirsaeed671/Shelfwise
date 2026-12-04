import type { Path } from "./api";

export const FALLBACK_COPY: Record<string, { label: string; detail: string }> = {
  "fallback-timeout": {
    label: "Basic ranking",
    detail: "The AI ranking took too long, so these results use keyword + meaning search only.",
  },
  "fallback-error": {
    label: "Basic ranking",
    detail: "The AI ranking failed, so these results use keyword + meaning search only.",
  },
  "fallback-budget": {
    label: "Basic ranking",
    detail: "Today's AI budget is used up, so these results use keyword + meaning search only.",
  },
  "fallback-disabled": {
    label: "Basic ranking",
    detail: "AI ranking is switched off on this server, so these results use keyword + meaning search only.",
  },
};

export function isFallback(path: Path): boolean {
  return path.startsWith("fallback-");
}

export function formatMs(ms: number | null | undefined): string {
  if (ms == null) return "–";
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

export function formatUsd(usd: number, digits = 4): string {
  return `$${usd.toFixed(digits)}`;
}

export function formatPct(rate: number): string {
  return `${(rate * 100).toFixed(1)}%`;
}

const NUTRIENTS: [key: string, label: string, unit: string][] = [
  ["kcal", "kcal", ""],
  ["sugars_g", "sugar", "g"],
  ["protein_g", "protein", "g"],
];

/** A short per-100g nutrition line, e.g. "210 kcal · sugar 4g · protein 20g". */
export function nutritionLine(n: Record<string, number>): string {
  return NUTRIENTS.filter(([key]) => typeof n[key] === "number")
    .map(([key, label, unit]) => {
      const v = n[key] as number;
      const value = v >= 10 ? Math.round(v) : Math.round(v * 10) / 10;
      return label === "kcal" ? `${value} kcal` : `${label} ${value}${unit}`;
    })
    .join(" · ");
}

export function offProductUrl(id: string): string {
  return `https://world.openfoodfacts.org/product/${encodeURIComponent(id)}`;
}
