import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, search } from "@/lib/api";

afterEach(() => vi.unstubAllGlobals());

function stubFetch(impl: () => Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(impl));
}

describe("search()", () => {
  it("posts the query and mode as JSON", async () => {
    const fetchMock = vi.fn(async () => Response.json({ results: [] }));
    vi.stubGlobal("fetch", fetchMock);
    await search("tea", "hybrid");
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toMatch(/\/search$/);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ query: "tea", mode: "hybrid" });
  });

  it("surfaces the API's validation message", async () => {
    stubFetch(async () => Response.json({ detail: "Type at least 2 characters." }, { status: 422 }));
    await expect(search("a", "rerank")).rejects.toThrow("Type at least 2 characters.");
  });

  it("explains rate limiting", async () => {
    stubFetch(async () => new Response("nope", { status: 429 }));
    await expect(search("tea", "rerank")).rejects.toMatchObject({ status: 429 });
  });

  it("turns network failures into a friendly ApiError", async () => {
    stubFetch(async () => {
      throw new TypeError("Failed to fetch");
    });
    const err = await search("tea", "rerank").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).message).toMatch(/can't reach/i);
  });
});
