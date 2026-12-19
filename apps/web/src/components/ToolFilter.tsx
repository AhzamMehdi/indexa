"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { ToolCard } from "@/components/ToolCard";
import { inputClass } from "@/components/ui";
import { CATEGORIES, TOOLS, categoryName } from "@/lib/tools";

export function ToolFilter() {
  const params = useSearchParams();
  const router = useRouter();
  const [query, setQuery] = useState(params.get("q") ?? "");
  const [category, setCategory] = useState("all");

  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = TOOLS.filter((tool) => {
    if (category !== "all" && tool.category !== category) return false;
    const haystack = `${tool.name} ${tool.summary} ${categoryName(tool.category)}`.toLowerCase();
    return terms.every((term) => haystack.includes(term));
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row">
        <input
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            router.replace(event.target.value ? `/tools?q=${encodeURIComponent(event.target.value)}` : "/tools", {
              scroll: false,
            });
          }}
          type="search"
          placeholder="Filter tools"
          aria-label="Filter tools"
          className={inputClass}
        />
        <select value={category} onChange={(event) => setCategory(event.target.value)} className={`${inputClass} sm:w-56`}>
          <option value="all">All categories</option>
          {CATEGORIES.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </div>
      <p className="text-sm text-neutral-500">
        {matches.length} of {TOOLS.length} tools
      </p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {matches.map((tool) => (
          <ToolCard key={tool.slug} tool={tool} />
        ))}
      </div>
    </div>
  );
}
