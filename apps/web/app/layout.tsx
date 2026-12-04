import type { Metadata, Viewport } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Shelfwise", template: "%s · Shelfwise" },
  description:
    "Search snacks, drinks and supplements in plain English. Hybrid retrieval with an AI rerank, measured by open evals.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1 };

const NAV = [
  { href: "/", label: "Search" },
  { href: "/metrics", label: "Metrics" },
  { href: "/about-the-evals", label: "About the evals" },
];

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="flex min-h-dvh flex-col">
        <header className="border-b border-stone-200 bg-white">
          <nav
            aria-label="Main"
            className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3"
          >
            <Link href="/" className="mr-auto text-lg font-semibold tracking-tight text-brand-900">
              Shelfwise
            </Link>
            {NAV.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className="text-sm text-stone-600 hover:text-brand-700"
              >
                {item.label}
              </Link>
            ))}
          </nav>
        </header>
        <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-6 sm:py-10">{children}</main>
        <footer className="border-t border-stone-200 bg-white">
          <div className="mx-auto max-w-5xl space-y-1 px-4 py-5 text-xs text-stone-500">
            <p>
              Product data from{" "}
              <a className="underline" href="https://world.openfoodfacts.org">
                Open Food Facts
              </a>
              , available under the{" "}
              <a className="underline" href="https://opendatacommons.org/licenses/odbl/1-0/">
                Open Database License (ODbL)
              </a>
              . Individual contents under the Database Contents License; images under CC BY-SA.
            </p>
            <p>
              Not medical or nutrition advice. Check the label before you buy, especially for
              allergies.
            </p>
          </div>
        </footer>
      </body>
    </html>
  );
}
