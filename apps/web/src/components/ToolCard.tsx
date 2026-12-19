import Link from "next/link";
import { FavoriteButton } from "@/components/FavoriteButton";
import { Badge } from "@/components/ui";
import { RUNS_IN, type Tool } from "@/lib/tools";

export function ToolCard({ tool }: { tool: Tool }) {
  return (
    <div className="relative flex flex-col gap-2 rounded-lg border border-neutral-200 bg-white p-4 transition hover:border-neutral-400 dark:border-neutral-800 dark:bg-neutral-900 dark:hover:border-neutral-600">
      <div className="flex items-start justify-between gap-2">
        <Link href={`/tools/${tool.slug}`} className="font-semibold after:absolute after:inset-0">
          {tool.name}
        </Link>
        <div className="relative z-10">
          <FavoriteButton slug={tool.slug} />
        </div>
      </div>
      <p className="text-sm text-neutral-600 dark:text-neutral-400">{tool.summary}</p>
      <div className="mt-auto">
        <Badge>{RUNS_IN[tool.runsIn].short}</Badge>
      </div>
    </div>
  );
}
