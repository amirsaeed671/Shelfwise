import { SearchPage } from "@/components/SearchPage";
import { isMode } from "@/lib/api";

export default async function Home({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const q = typeof params.q === "string" ? params.q.slice(0, 200) : "";
  const mode = isMode(params.mode) ? params.mode : "rerank";
  return <SearchPage initialQuery={q} initialMode={mode} />;
}
