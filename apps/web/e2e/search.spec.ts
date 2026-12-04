import { expect, test, type Page, type Route } from "@playwright/test";

const API = "http://api.test";

function result(rank: number, name: string, reason: string | null) {
  return {
    rank,
    id: `500000000000${rank}`,
    name,
    brand: "Shelf Co",
    shelf: "snacks",
    quantity: "45 g",
    image_url: null,
    labels: ["Vegan", "No gluten"],
    allergens: rank === 2 ? ["soybeans"] : [],
    nutriscore: "b",
    nutrition: { kcal: 380, sugars_g: 6, protein_g: 30 },
    reason,
  };
}

const RERANKED = {
  query: "vegan protein bar",
  mode: "rerank",
  path: "rerank",
  fallback: false,
  results: [
    result(1, "Vegan Protein Bar Peanut", "Plant-based and 30 g protein per 100 g."),
    result(2, "Soy Crisp Protein Bar", "Vegan label; soy protein."),
    result(3, "Oat Bar", null),
  ],
  latency_ms: 1420,
  retrieve_ms: 35,
  rerank_ms: 1370,
  model_id: "claude-haiku-5-5",
  prompt_version: "rerank.v1",
  cost_usd: 0.0005,
};

async function mockSearch(page: Page, handler: (route: Route) => Promise<void>) {
  await page.route(`${API}/search`, handler);
}

test("search shows AI-ranked results with reasons", async ({ page }) => {
  await mockSearch(page, (route) => route.fulfill({ json: RERANKED }));
  await page.goto("/");
  await page.getByRole("searchbox", { name: "Search products" }).fill("vegan protein bar");
  await page.getByRole("button", { name: "Search" }).click();

  const results = page.getByTestId("results");
  await expect(results.getByRole("listitem")).toHaveCount(3);
  await expect(results.getByRole("listitem").first()).toContainText("Vegan Protein Bar Peanut");
  await expect(page.getByTestId("reason")).toHaveCount(2);
  await expect(page.getByTestId("fallback-badge")).toHaveCount(0);
  await expect(page.getByTestId("search-meta")).toContainText("claude-haiku-5-5");
  await expect(page).toHaveURL(/\?q=vegan\+protein\+bar$/);
});

test("fallback state is labelled when the model times out", async ({ page }) => {
  await mockSearch(page, (route) =>
    route.fulfill({
      json: {
        ...RERANKED,
        path: "fallback-timeout",
        fallback: true,
        results: RERANKED.results.map((r) => ({ ...r, reason: null })),
      },
    }),
  );
  await page.goto("/?q=vegan+protein+bar");
  const badge = page.getByTestId("fallback-badge");
  await expect(badge).toBeVisible();
  await expect(badge).toContainText("Basic ranking");
  await expect(badge).toContainText("took too long");
  await expect(page.getByTestId("reason")).toHaveCount(0);
  await expect(page.getByTestId("results").getByRole("listitem")).toHaveCount(3);
});

test("rate limiting shows a clear message", async ({ page }) => {
  await mockSearch(page, (route) =>
    route.fulfill({ status: 429, json: { detail: "Too many searches. Try again in a minute." } }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "vegan protein bar" }).click();
  await expect(page.getByTestId("search-error")).toContainText("Too many searches");
});

test("an unreachable API shows an error, not a blank page", async ({ page }) => {
  await mockSearch(page, (route) => route.abort("connectionrefused"));
  await page.goto("/?q=green+tea");
  await expect(page.getByTestId("search-error")).toContainText("Can't reach the search service");
});

test("the layout fits the viewport", async ({ page }) => {
  await mockSearch(page, (route) => route.fulfill({ json: RERANKED }));
  await page.goto("/?q=vegan+protein+bar");
  await expect(page.getByTestId("results")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  await expect(page.getByRole("contentinfo")).toContainText("Open Database License");
});

test("metrics page shows live numbers and eval results", async ({ page }) => {
  await page.route(`${API}/metrics?days=7`, (route) =>
    route.fulfill({
      json: {
        window_days: 7, queries: 1200, queries_per_day: 171.4, fallback_rate: 0.021,
        rerank_rate: 0.95, p50_ms: 900, p95_ms: 1900, p95_rerank_ms: 1950, p95_baseline_ms: 60,
        cost_usd: 0.42, cost_per_1k_usd: 0.35, tokens: { input: 3_400_000, output: 160_000 },
        daily: [{ day: "2026-12-03", queries: 200, fallbacks: 4, cost_usd: 0.07, p95_ms: 1900 }],
        paths: { rerank: 1140, "fallback-timeout": 25, hybrid: 35 },
        daily_budget_usd: 1, spent_today_usd: 0.07,
        evals: {
          latest: {
            hybrid: { "ndcg@10": 0.69, mrr: 0.847, "recall@20": 0.634, p95_ms: 42, cost_per_1k_usd: 0, git_sha: "abc1234", file: "x", mode: "hybrid" },
          },
        },
      },
    }),
  );
  await page.goto("/metrics");
  await expect(page.getByText("1,200")).toBeVisible();
  await expect(page.getByText("target < 2.50 s")).toBeVisible();
  await expect(page.getByRole("cell", { name: "0.690" })).toBeVisible();
});
