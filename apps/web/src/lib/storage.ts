"use client";

// Favourites and recent checks live in localStorage only; nothing is sent to a server.
// useSyncExternalStore renders an empty list on the server and during hydration,
// then the stored value, so prerendered HTML never mismatches.

import { useCallback, useSyncExternalStore } from "react";

const FAVORITES = "indexa:favorites";
const RECENTS = "indexa:recents";
const MAX_RECENTS = 12;

const listeners = new Set<() => void>();
const cache = new Map<string, { raw: string | null; value: unknown }>();
const EMPTY: never[] = [];

function read<T>(key: string): T[] {
  const raw = window.localStorage.getItem(key);
  const hit = cache.get(key);
  if (hit && hit.raw === raw) return hit.value as T[];
  let value: T[] = EMPTY;
  try {
    const parsed = raw ? JSON.parse(raw) : null;
    if (Array.isArray(parsed)) value = parsed;
  } catch {
    // ignore corrupt storage
  }
  cache.set(key, { raw, value });
  return value;
}

function write<T>(key: string, value: T[]) {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // storage full or disabled: favourites just won't persist
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

function useStoredList<T>(key: string): T[] {
  return useSyncExternalStore(
    subscribe,
    () => read<T>(key),
    () => EMPTY,
  );
}

export function useFavorites(): [string[], (slug: string) => void] {
  const favorites = useStoredList<string>(FAVORITES);
  const toggle = useCallback((slug: string) => {
    const current = read<string>(FAVORITES);
    write(FAVORITES, current.includes(slug) ? current.filter((s) => s !== slug) : [...current, slug]);
  }, []);
  return [favorites, toggle];
}

export type RecentCheck = { tool: string; url: string; at: string };

export function useRecents(): [RecentCheck[], () => void] {
  const recents = useStoredList<RecentCheck>(RECENTS);
  const clear = useCallback(() => write(RECENTS, []), []);
  return [recents, clear];
}

export function addRecent(tool: string, url: string) {
  const entry: RecentCheck = { tool, url, at: new Date().toISOString() };
  const rest = read<RecentCheck>(RECENTS).filter((r) => !(r.tool === tool && r.url === url));
  write(RECENTS, [entry, ...rest].slice(0, MAX_RECENTS));
}
