import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SearchPage } from "@/components/SearchPage";
import { response } from "./fixtures";

function mockSearch(body: unknown, status = 200) {
  const fn = vi.fn(async () => Response.json(body, { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

beforeEach(() => window.history.replaceState(null, "", "/"));
afterEach(() => vi.unstubAllGlobals());

async function searchFor(text: string) {
  const user = userEvent.setup();
  await user.type(screen.getByRole("searchbox", { name: /search products/i }), text);
  await user.click(screen.getByRole("button", { name: "Search" }));
}

describe("SearchPage", () => {
  it("shows ranked results with reasons", async () => {
    mockSearch(response());
    render(<SearchPage />);
    await searchFor("vegan protein bar");
    expect(await screen.findByText("Vegan Protein Bar")).toBeInTheDocument();
    expect(screen.getAllByTestId("reason")).toHaveLength(2);
    expect(screen.getByText(/Plant protein, 20 g per bar/)).toBeInTheDocument();
    expect(screen.queryByTestId("fallback-badge")).not.toBeInTheDocument();
    expect(screen.getByTestId("search-meta")).toHaveTextContent("claude-haiku-5-5");
    expect(window.location.search).toBe("?q=vegan+protein+bar");
  });

  it("shows a fallback badge and no reasons when the model timed out", async () => {
    const results = response().results.map((r) => ({ ...r, reason: null }));
    mockSearch(response({ path: "fallback-timeout", fallback: true, results, rerank_ms: 2001 }));
    render(<SearchPage />);
    await searchFor("vegan protein bar");
    const badge = await screen.findByTestId("fallback-badge");
    expect(badge).toHaveTextContent(/took too long/);
    expect(screen.queryByTestId("reason")).not.toBeInTheDocument();
    expect(screen.getByTestId("search-meta")).toHaveTextContent("Hybrid (fallback)");
  });

  it("explains a spent budget", async () => {
    mockSearch(response({ path: "fallback-budget", fallback: true }));
    render(<SearchPage />);
    await searchFor("tea");
    expect(await screen.findByTestId("fallback-badge")).toHaveTextContent(/budget/);
  });

  it("shows an empty state", async () => {
    mockSearch(response({ query: "qwxzv", results: [] }));
    render(<SearchPage />);
    await searchFor("qwxzv");
    expect(await screen.findByText(/No products matched/)).toBeInTheDocument();
  });

  it("shows the API's error message", async () => {
    mockSearch({ detail: "Use letters, numbers and basic punctuation only." }, 422);
    render(<SearchPage />);
    await searchFor("tea `x`");
    expect(await screen.findByRole("alert")).toHaveTextContent(/basic punctuation/);
  });

  it("validates short queries without calling the API", async () => {
    const fetchMock = mockSearch(response());
    render(<SearchPage />);
    await searchFor("a");
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 2/);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sends the chosen ranking mode", async () => {
    const fetchMock = mockSearch(response({ mode: "bm25", path: "bm25" }));
    render(<SearchPage />);
    await userEvent.setup().click(screen.getByLabelText("Keyword"));
    await searchFor("tea");
    await screen.findByText("Vegan Protein Bar");
    const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect(JSON.parse(init.body as string).mode).toBe("bm25");
    expect(window.location.search).toContain("mode=bm25");
  });

  it("runs a shared link on load", async () => {
    const fetchMock = mockSearch(response({ mode: "hybrid", path: "hybrid" }));
    render(<SearchPage initialQuery="green tea" initialMode="hybrid" />);
    await screen.findByText("Vegan Protein Bar");
    const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect(JSON.parse(init.body as string)).toEqual({ query: "green tea", mode: "hybrid" });
    expect(screen.getByRole("searchbox")).toHaveValue("green tea");
  });
});
