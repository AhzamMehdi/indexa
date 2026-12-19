"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { buttonClass, secondaryButtonClass } from "@/components/ui";

const SHORTCUTS = [
  { slug: "page-check", label: "Check one page" },
  { slug: "ai-crawler-checker", label: "AI crawler access" },
  { slug: "robots-checker", label: "robots.txt" },
  { slug: "sitemap-validator", label: "Sitemap" },
  { slug: "schema-validator", label: "Structured data" },
];

// The homepage's single input: paste a URL, pick what to run.
export function UrlLauncher() {
  const router = useRouter();
  const [url, setUrl] = useState("");

  function go(slug: string) {
    const value = url.trim();
    router.push(value ? `/tools/${slug}?url=${encodeURIComponent(value)}` : `/tools/${slug}`);
  }

  return (
    <div className="rounded-xl border-2 border-dashed border-neutral-300 bg-white p-5 dark:border-neutral-700 dark:bg-neutral-900">
      <form
        className="flex flex-col gap-3 sm:flex-row"
        onSubmit={(event) => {
          event.preventDefault();
          go("website-audit");
        }}
      >
        <input
          value={url}
          onChange={(event) => setUrl(event.target.value)}
          type="text"
          inputMode="url"
          autoComplete="url"
          placeholder="Paste a website URL, e.g. example.com"
          aria-label="Website URL"
          className="flex-1 rounded-md border border-neutral-300 px-4 py-3 text-base outline-none focus:border-neutral-900 dark:border-neutral-700 dark:bg-neutral-950"
        />
        <button type="submit" className={`${buttonClass} py-3`}>
          Audit website
        </button>
      </form>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <span className="text-neutral-500">Or run:</span>
        {SHORTCUTS.map((shortcut) => (
          <button key={shortcut.slug} type="button" className={secondaryButtonClass} onClick={() => go(shortcut.slug)}>
            {shortcut.label}
          </button>
        ))}
      </div>
    </div>
  );
}
