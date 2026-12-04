import { describe, expect, it } from "vitest";
import { formatMs, formatPct, isFallback, nutritionLine, offProductUrl } from "@/lib/format";

describe("format", () => {
  it("formats milliseconds and seconds", () => {
    expect(formatMs(12.4)).toBe("12 ms");
    expect(formatMs(2345)).toBe("2.35 s");
    expect(formatMs(null)).toBe("–");
  });

  it("formats percentages", () => {
    expect(formatPct(0.034)).toBe("3.4%");
  });

  it("recognises fallback paths", () => {
    expect(isFallback("fallback-timeout")).toBe(true);
    expect(isFallback("rerank")).toBe(false);
    expect(isFallback("hybrid")).toBe(false);
  });

  it("builds a short nutrition line", () => {
    expect(nutritionLine({ kcal: 210.4, sugars_g: 4.25, protein_g: 20, salt_g: 1 })).toBe(
      "210 kcal · sugar 4.3g · protein 20g",
    );
    expect(nutritionLine({})).toBe("");
  });

  it("encodes product URLs", () => {
    expect(offProductUrl("123/../x")).toBe("https://world.openfoodfacts.org/product/123%2F..%2Fx");
  });
});
