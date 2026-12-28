"use client";

// Small per-visitor choices (their site, their OS), kept in localStorage and
// shared by every component on the page.
import { useSyncExternalStore } from "react";
import type { Os } from "./install";
import { EXAMPLE_SITE, SITE_TOKEN } from "./site";

const listeners = new Set<() => void>();
const memory = new Map<string, string>();

function read(key: string): string | null {
  if (memory.has(key)) return memory.get(key)!;
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // storage is blocked: keep the choice for this visit only
  }
}

function write(key: string, value: string) {
  memory.set(key, value);
  try {
    localStorage.setItem(key, value);
  } catch {}
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** "https://Acme.com/about" -> "acme.com"; null when it isn't a public domain. */
export function parseSite(input: string): string | null {
  const host = input.trim().toLowerCase().replace(/^[a-z]+:\/\//, "").replace(/[/?#].*$/, "");
  return /^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+([a-z]{2,}|xn--[a-z0-9-]+)$/.test(host) ? host : null;
}

export function useSite() {
  const typed = useSyncExternalStore(subscribe, () => read("indexa-site") ?? "", () => "");
  const site = parseSite(typed) ?? EXAMPLE_SITE;
  return {
    typed,
    site,
    invalid: typed.trim() !== "" && parseSite(typed) === null,
    setSite: (value: string) => write("indexa-site", value),
    fill: (text: string) => text.replaceAll(SITE_TOKEN, site),
  };
}

const detectOs = (): Os => (/Windows/i.test(navigator.userAgent) ? "windows" : "unix");

export function useOs(): [Os, (os: Os) => void] {
  const os = useSyncExternalStore(
    subscribe,
    () => (read("indexa-os") as Os | null) ?? detectOs(),
    () => "unix" as Os,
  );
  return [os, (value) => write("indexa-os", value)];
}
