"use client";

import Link from "next/link";
import { Panel, secondaryButtonClass } from "@/components/ui";
import { useFavorites, useRecents } from "@/lib/storage";
import { getTool } from "@/lib/tools";

export function FavoritesPanel() {
  const [favorites] = useFavorites();
  const tools = favorites.map(getTool).filter((tool) => tool !== undefined);
  return (
    <Panel title="Your tools">
      {tools.length === 0 ? (
        <p className="text-sm text-neutral-500">Star a tool (☆) to pin it here. Stored in this browser only.</p>
      ) : (
        <ul className="space-y-1 text-sm">
          {tools.map((tool) => (
            <li key={tool.slug}>
              <Link href={`/tools/${tool.slug}`} className="hover:underline">
                {tool.name}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export function RecentsPanel() {
  const [recents, clear] = useRecents();
  return (
    <Panel
      title="Recent checks"
      actions={
        recents.length > 0 && (
          <button type="button" className={secondaryButtonClass} onClick={clear}>
            Clear
          </button>
        )
      }
    >
      {recents.length === 0 ? (
        <p className="text-sm text-neutral-500">URLs you check appear here. Stored in this browser only.</p>
      ) : (
        <ul className="space-y-1 text-sm">
          {recents.map((recent) => (
            <li key={`${recent.tool}:${recent.url}`} className="flex gap-2">
              <Link href={`/tools/${recent.tool}?url=${encodeURIComponent(recent.url)}`} className="truncate hover:underline">
                {recent.url}
              </Link>
              <span className="shrink-0 text-neutral-400">{getTool(recent.tool)?.name ?? recent.tool}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
