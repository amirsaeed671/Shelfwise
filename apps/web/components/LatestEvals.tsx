"use client";

import { useEffect, useState } from "react";
import { getMetrics, type MetricsResponse } from "@/lib/api";
import { EvalTable } from "./EvalTable";

export function LatestEvals() {
  const [evals, setEvals] = useState<MetricsResponse["evals"] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    getMetrics(1)
      .then((m) => setEvals(m.evals))
      .catch(() => setFailed(true));
  }, []);
  if (failed) return <p className="text-sm text-stone-500">Couldn&apos;t load the latest results.</p>;
  if (!evals) return <p className="text-sm text-stone-500">Loading results…</p>;
  return <EvalTable latest={evals.latest} baseline={evals.baseline?.modes} />;
}
