import type { ResultItem } from "@/lib/api";
import { nutritionLine, offProductUrl } from "@/lib/format";

export function ResultCard({ item }: { item: ResultItem }) {
  const nutrition = nutritionLine(item.nutrition);
  return (
    <li className="flex gap-4 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <div className="flex h-20 w-20 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-stone-100">
        {item.image_url ? (
          // eslint-disable-next-line @next/next/no-img-element -- third-party images, no optimiser
          <img
            src={item.image_url}
            alt=""
            loading="lazy"
            referrerPolicy="no-referrer"
            className="h-full w-full object-contain"
          />
        ) : (
          <span aria-hidden className="px-1 text-center text-[11px] leading-tight text-stone-400">
            No photo
          </span>
        )}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span className="text-xs font-medium text-stone-400 tabular-nums">#{item.rank}</span>
          <h3 className="font-medium leading-snug text-stone-900">
            <a href={offProductUrl(item.id)} target="_blank" rel="noopener noreferrer" className="hover:underline">
              {item.name}
            </a>
          </h3>
        </div>
        <p className="text-sm text-stone-500">
          {[item.brand, item.quantity].filter(Boolean).join(" · ") || item.shelf}
        </p>
        {item.reason ? (
          <p className="mt-2 rounded-md bg-brand-50 px-2.5 py-1.5 text-sm text-brand-900" data-testid="reason">
            <span className="font-medium">Why it matches: </span>
            {item.reason}
          </p>
        ) : null}
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
          {item.nutriscore ? (
            <span className="rounded bg-stone-100 px-1.5 py-0.5 font-medium uppercase text-stone-700">
              Nutri-Score {item.nutriscore}
            </span>
          ) : null}
          {item.labels.slice(0, 3).map((label) => (
            <span key={label} className="rounded bg-stone-100 px-1.5 py-0.5 text-stone-600">
              {label}
            </span>
          ))}
          {nutrition ? <span className="text-stone-500">{nutrition} per 100 g</span> : null}
        </div>
        {item.allergens.length > 0 ? (
          <p className="mt-1 text-xs text-amber-800">Contains: {item.allergens.join(", ")}</p>
        ) : null}
      </div>
    </li>
  );
}
