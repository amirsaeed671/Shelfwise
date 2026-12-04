import type { Metadata } from "next";
import { MetricsView } from "@/components/MetricsView";

export const metadata: Metadata = { title: "Metrics" };

export default function MetricsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Metrics</h1>
        <p className="mt-1 text-sm text-stone-600">
          Latency, cost and fallbacks from real searches (query text is kept 30 days, IPs never),
          plus the latest offline eval run.
        </p>
      </div>
      <MetricsView />
    </div>
  );
}
