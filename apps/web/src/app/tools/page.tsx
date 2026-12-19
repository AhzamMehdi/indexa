import type { Metadata } from "next";
import { Suspense } from "react";
import { ToolCard } from "@/components/ToolCard";
import { ToolFilter } from "@/components/ToolFilter";
import { TOOLS } from "@/lib/tools";

export const metadata: Metadata = { title: "All tools" };

export default function ToolsPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold">All tools</h1>
      {/* The filter reads ?q= from the URL, so it renders in the browser; the
          fallback is the full list. */}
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
