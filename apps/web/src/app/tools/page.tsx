import type { Metadata } from "next";
import { Suspense } from "react";
import { ToolCard } from "@/components/ToolCard";
import { ToolFilter } from "@/components/ToolFilter";
import { pageMetadata } from "@/lib/site";
import { TOOLS } from "@/lib/tools";

export const metadata: Metadata = pageMetadata({
  title: "All tools",
  description: "Every free SEO and AI visibility tool in one list: site audits, robots.txt, sitemaps, AI crawler access, structured data and more.",
  path: "/tools",
});

export default function ToolsPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold">All tools</h1>
      {/* The filter reads ?q= from the URL, so it renders in the browser; the
          fallback is the full list, which is what crawlers and no-JS visitors get. */}
      <Suspense
        fallback={
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {TOOLS.map((tool) => (
              <ToolCard key={tool.slug} tool={tool} />
            ))}
          </div>
        }
      >
        <ToolFilter />
      </Suspense>
    </div>
  );
}
