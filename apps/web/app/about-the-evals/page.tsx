import type { Metadata } from "next";
import { LatestEvals } from "@/components/LatestEvals";

export const metadata: Metadata = { title: "About the evals" };

const REPO = "https://github.com/amirsaeed671/Shelfwise";

const TYPES = [
  ["Plain", "vegan protein bar", "Names a product. Keyword search is already good at these."],
  ["Constraint", "sleep supplement without melatonin", "Has a rule a result must meet, often a negation."],
  ["Intent", "something to boost my energy without coffee", "Describes a goal, not a product."],
  ["Misspelled", "protien powder chocolate", "Typos keyword search can't match."],
];

export default function AboutEvals() {
  return (
    <article className="max-w-3xl space-y-8 text-stone-700 [&_h2]:text-lg [&_h2]:font-semibold [&_h2]:text-stone-900">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-stone-900">About the evals</h1>
        <p className="mt-2">
          Every claim on this site about search quality comes from a fixed, labelled query set
          that anyone can re-run. This page explains what is measured, how, and where the numbers
          can mislead.
        </p>
      </header>

      <section className="space-y-3">
        <h2>Latest results</h2>
        <LatestEvals />
      </section>

      <section className="space-y-3">
        <h2>The query set</h2>
        <p>60 queries, 15 of each kind:</p>
        <div className="overflow-x-auto rounded-xl border border-stone-200 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-stone-50 text-left text-xs uppercase tracking-wide text-stone-500">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">Type</th>
                <th scope="col" className="px-3 py-2 font-medium">Example</th>
                <th scope="col" className="px-3 py-2 font-medium">Why it is in the set</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {TYPES.map(([type, example, why]) => (
                <tr key={type}>
                  <th scope="row" className="px-3 py-2 text-left font-medium">{type}</th>
                  <td className="px-3 py-2 italic">{example}</td>
                  <td className="px-3 py-2">{why}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="space-y-2">
        <h2>Labels</h2>
        <p>
          For each query we pooled the top 20 from keyword search, the top 20 from vector search
          and the top 20 from the hybrid, and graded every pooled product from 0 to 3: 3 is exactly
          what was asked, 2 a good answer, 1 related, 0 irrelevant or breaking an explicit
          exclusion. That is 2,245 judgements, about 37 per query.
        </p>
        <p>
          A product outside the pool counts as 0. The runner reports the share of top-10 results
          that were never judged, so a change that surfaces new products shows up as a warning
          rather than a silent penalty.
        </p>
      </section>

      <section className="space-y-2">
        <h2>Metrics</h2>
        <ul className="list-disc space-y-1 pl-5">
          <li>
            <strong>nDCG@10</strong>: how close the top 10 is to the best possible order, with
            higher grades worth much more (gain 2<sup>grade</sup> − 1). This is the headline number
            and the one the CI gate watches.
          </li>
          <li>
            <strong>MRR</strong>: how high the first good result (grade 2 or more) sits.
          </li>
          <li>
            <strong>Recall@20</strong>: the share of good results that make the top 20, which is
            all the reranker ever sees.
          </li>
        </ul>
        <p>
          Every run records the git commit, prompt version, model ID and embedding model, plus
          p50/p95 latency and cost per 1,000 searches.
        </p>
      </section>

      <section className="space-y-2">
        <h2>The CI gate</h2>
        <p>
          On every pull request CI loads the snapshot into a fresh Postgres, runs the keyword,
          vector and hybrid evals, and fails if nDCG@10 drops more than 0.02 below the committed
          baseline. The AI rerank needs an API key, so it runs where one is configured, never on
          pull requests from forks.
        </p>
      </section>

      <section className="space-y-2">
        <h2>Where these numbers can mislead</h2>
        <ul className="list-disc space-y-1 pl-5">
          <li>
            <strong>The labels were drafted by an AI model</strong>, not by shoppers, then
            spot-checked. A model may grade the way a model ranks, which would flatter the AI
            rerank. Treat rerank gains as an upper bound until a human re-labels a sample.
          </li>
          <li>
            <strong>60 queries is small.</strong> Differences under about 0.02 nDCG@10 are within
            noise, which is why the gate tolerates them.
          </li>
          <li>
            <strong>Open Food Facts data is crowd-sourced.</strong> Missing or wrong nutrition and
            allergen fields affect both the ranking and the grades.
          </li>
          <li>
            <strong>Pooling favours the systems that were pooled.</strong> A new retriever can find
            good products nobody graded; check the unjudged share before trusting a drop.
          </li>
        </ul>
      </section>

      <p className="text-sm">
        Queries, labels and the runner are in{" "}
        <a className="underline" href={`${REPO}/tree/main/evals`}>
          evals/
        </a>
        .
      </p>
    </article>
  );
}
