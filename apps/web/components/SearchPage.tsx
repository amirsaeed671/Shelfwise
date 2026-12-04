"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, search, type Mode, type SearchResponse } from "@/lib/api";
import { ResultCard } from "./ResultCard";
import { StatusBar } from "./StatusBar";

const EXAMPLES = [
  "vegan protein bar",
  "sleep supplement without melatonin",
  "something sweet but healthy",
  "caffeine free herbal tea",
  "choclate chip cookies",
];

const MODES: { value: Mode; label: string }[] = [
  { value: "rerank", label: "AI rerank" },
  { value: "hybrid", label: "Hybrid" },
  { value: "bm25", label: "Keyword" },
  { value: "vector", label: "Meaning" },
];

type State =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "done"; data: SearchResponse }
  | { status: "error"; message: string };

export function SearchPage({
  initialQuery = "",
  initialMode = "rerank",
}: {
  initialQuery?: string;
  initialMode?: Mode;
}) {
  const [query, setQuery] = useState(initialQuery);
  const [mode, setMode] = useState<Mode>(initialMode);
  const [state, setState] = useState<State>(
    initialQuery ? { status: "loading" } : { status: "idle" },
  );
  const controller = useRef<AbortController | null>(null);

  /** Fetch and store results. Only sets state after the request settles. */
  const fetchResults = useCallback(async (text: string, m: Mode) => {
    controller.current?.abort();
    const ctrl = new AbortController();
    controller.current = ctrl;
    try {
      const data = await search(text, m, ctrl.signal);
      setState({ status: "done", data });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setState({
        status: "error",
        message: err instanceof ApiError ? err.message : "Something went wrong. Try again.",
      });
    }
  }, []);

  const run = useCallback(
    (q: string, m: Mode) => {
      const text = q.trim();
      if (text.length < 2) {
        setState({ status: "error", message: "Type at least 2 characters." });
        return;
      }
      setState({ status: "loading" });
      const url = new URL(window.location.href);
      url.searchParams.set("q", text);
      if (m === "rerank") url.searchParams.delete("mode");
      else url.searchParams.set("mode", m);
      window.history.replaceState(null, "", url);
      void fetchResults(text, m);
    },
    [fetchResults],
  );

  // A shared link (?q=...&mode=...) runs its search once on load.
  useEffect(() => {
    if (initialQuery.trim().length >= 2) {
      // Fetching is the external sync this effect exists for; state is only set once it settles.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      void fetchResults(initialQuery.trim(), initialMode);
    }
    return () => controller.current?.abort();
  }, [fetchResults, initialQuery, initialMode]);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    run(query, mode);
  }

  return (
    <div className="space-y-6">
      <section className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight text-stone-900 sm:text-3xl">
          Find snacks, drinks and supplements in plain English
        </h1>
        <p className="max-w-2xl text-sm text-stone-600">
          Ask the way you would ask a shop assistant: constraints, goals, even typos. Results come
          from 22,812 Open Food Facts products, ranked by keyword and meaning search, then
          reordered by an AI model that explains each match.
        </p>
      </section>

      <form role="search" onSubmit={onSubmit} className="space-y-3">
        <div className="flex flex-col gap-2 sm:flex-row">
          <label htmlFor="q" className="sr-only">
            Search products
          </label>
          <input
            id="q"
            name="q"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            maxLength={200}
            autoComplete="off"
            placeholder="e.g. energy drink with no sugar"
            className="min-h-11 flex-1 rounded-lg border border-stone-300 bg-white px-3 text-base shadow-sm placeholder:text-stone-400 focus:border-brand-600 focus:outline-none"
          />
          <button
            type="submit"
            disabled={state.status === "loading"}
            className="min-h-11 rounded-lg bg-brand-600 px-5 font-medium text-white shadow-sm hover:bg-brand-700 disabled:opacity-60"
          >
            {state.status === "loading" ? "Searching…" : "Search"}
          </button>
        </div>
        <fieldset className="flex flex-wrap items-center gap-2 text-sm">
          <legend className="sr-only">Ranking</legend>
          <span className="text-stone-500">Ranking:</span>
          {MODES.map((m) => (
            <label
              key={m.value}
              className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-full border border-stone-300 bg-white px-3 has-checked:border-brand-600 has-checked:bg-brand-50 has-checked:text-brand-900"
            >
              <input
                type="radio"
                name="mode"
                value={m.value}
                checked={mode === m.value}
                onChange={() => setMode(m.value)}
                className="sr-only"
              />
              {m.label}
            </label>
          ))}
        </fieldset>
      </form>

      <section aria-live="polite" aria-busy={state.status === "loading"} className="space-y-4">
        {state.status === "idle" ? (
          <div className="space-y-2">
            <p className="text-sm text-stone-500">Try one of these:</p>
            <div className="flex flex-wrap gap-2">
              {EXAMPLES.map((example) => (
                <button
                  key={example}
                  type="button"
                  onClick={() => {
                    setQuery(example);
                    run(example, mode);
                  }}
                  className="min-h-9 rounded-full bg-white px-3 text-sm text-stone-700 ring-1 ring-stone-200 hover:ring-brand-600"
                >
                  {example}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        {state.status === "loading" ? (
          <ul className="space-y-3" aria-label="Loading results">
            {[0, 1, 2].map((i) => (
              <li key={i} className="h-28 animate-pulse rounded-xl bg-stone-200/70" />
            ))}
          </ul>
        ) : null}

        {state.status === "error" ? (
          <div role="alert" data-testid="search-error" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
            {state.message}
          </div>
        ) : null}

        {state.status === "done" ? (
          <>
            <StatusBar data={state.data} />
            {state.data.results.length === 0 ? (
              <div className="rounded-xl border border-dashed border-stone-300 bg-white p-6 text-center">
                <p className="font-medium text-stone-800">No products matched “{state.data.query}”.</p>
                <p className="mt-1 text-sm text-stone-500">
                  Try fewer words, or describe what it is for (“snack for after the gym”).
                </p>
              </div>
            ) : (
              <ol className="space-y-3" data-testid="results">
                {state.data.results.map((item) => (
                  <ResultCard key={item.id} item={item} />
                ))}
              </ol>
            )}
          </>
        ) : null}
      </section>
    </div>
  );
}
