import type { ResultItem, SearchResponse } from "@/lib/api";

export function item(rank: number, name: string, reason: string | null = null): ResultItem {
  return {
    rank,
    id: `000000000000${rank}`,
    name,
    brand: "Brand",
    shelf: "snacks",
    quantity: "40 g",
    image_url: null,
    labels: ["Vegan"],
    allergens: [],
    nutriscore: "b",
    nutrition: { kcal: 210, sugars_g: 4.2, protein_g: 20 },
    reason,
  };
}

export function response(overrides: Partial<SearchResponse> = {}): SearchResponse {
  return {
    query: "vegan protein bar",
    mode: "rerank",
    path: "rerank",
    fallback: false,
    results: [
      item(1, "Vegan Protein Bar", "Plant protein, 20 g per bar."),
      item(2, "Pea Protein Crisp Bar", "Vegan and high in protein."),
    ],
    latency_ms: 1234,
    retrieve_ms: 40,
    rerank_ms: 1180,
    model_id: "claude-haiku-5-5",
    prompt_version: "rerank.v1",
    cost_usd: 0.0004,
    ...overrides,
  };
}
