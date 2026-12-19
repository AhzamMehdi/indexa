"use client";

import { useFavorites } from "@/lib/storage";

export function FavoriteButton({ slug }: { slug: string }) {
  const [favorites, toggle] = useFavorites();
  const active = favorites.includes(slug);
  return (
    <button
      type="button"
      onClick={() => toggle(slug)}
      aria-pressed={active}
      aria-label={active ? "Remove from your tools" : "Add to your tools"}
      title={active ? "Remove from your tools" : "Add to your tools"}
      className={`rounded px-1 text-lg leading-none ${active ? "text-amber-500" : "text-neutral-300 hover:text-neutral-500"}`}
    >
      {active ? "★" : "☆"}
    </button>
  );
}
