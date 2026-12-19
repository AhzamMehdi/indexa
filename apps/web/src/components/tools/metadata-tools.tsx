"use client";

import { useState } from "react";
import { CopyBlock } from "@/components/CopyBlock";
import { Field, Panel, inputClass } from "@/components/ui";

// Same guide ranges as the audit rules metadata.title.length and
// metadata.description.length (src/indexa/audit/rules/metadata.py).
const TITLE = { min: 15, max: 60 };
const DESCRIPTION = { min: 50, max: 160 };

export function escapeAttr(value: string): string {
  return value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function Counter({ length, range }: { length: number; range: { min: number; max: number } }) {
  const ok = length >= range.min && length <= range.max;
  return (
    <span className={ok ? "text-emerald-700" : "text-amber-700"}>
      {length} characters (guide: {range.min}–{range.max})
    </span>
  );
}

function truncate(text: string, max: number) {
  return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
}

export function SerpPreview() {
  const [title, setTitle] = useState("Accounting software for small shops | Example Co");
  const [description, setDescription] = useState(
    "Send GST invoices, track stock and see your cash flow in one place. Free for your first 50 invoices a month.",
  );
  const [url, setUrl] = useState("https://example.com/accounting");

  let display = url;
  try {
    const parsed = new URL(url);
    display = [parsed.hostname, ...parsed.pathname.split("/").filter(Boolean)].join(" › ");
  } catch {
    // show what was typed
  }

  const tags = [
    `<title>${escapeAttr(title)}</title>`,
    `<meta name="description" content="${escapeAttr(description)}">`,
    url ? `<link rel="canonical" href="${escapeAttr(url)}">` : "",
  ]
    .filter(Boolean)
    .join("\n");

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-4">
        <Field label="Title" hint={<Counter length={title.length} range={TITLE} />}>
          <input value={title} onChange={(e) => setTitle(e.target.value)} className={inputClass} />
        </Field>
        <Field label="Meta description" hint={<Counter length={description.length} range={DESCRIPTION} />}>
          <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} className={inputClass} />
        </Field>
        <Field label="Page URL">
          <input value={url} onChange={(e) => setUrl(e.target.value)} className={inputClass} />
        </Field>
      </div>
      <div className="space-y-4">
        <Panel title="Preview">
          <div className="max-w-xl font-sans">
            <p className="truncate text-sm text-neutral-600 dark:text-neutral-400">{display}</p>
            <p className="text-xl text-blue-800 dark:text-blue-300">{truncate(title || "Untitled page", 60)}</p>
            <p className="text-sm text-neutral-700 dark:text-neutral-300">{truncate(description, 160)}</p>
          </div>
          <p className="mt-3 text-xs text-neutral-500">
            An approximation: search engines truncate by pixel width, not characters, and may rewrite titles and
            snippets.
          </p>
        </Panel>
        <CopyBlock label="Tags for <head>" text={tags} />
      </div>
    </div>
  );
}

export function OpenGraphGenerator() {
  const [title, setTitle] = useState("Accounting software for small shops");
  const [description, setDescription] = useState("GST invoices, stock and cash flow in one place.");
  const [url, setUrl] = useState("https://example.com/");
  const [image, setImage] = useState("https://example.com/share.png");
  const [siteName, setSiteName] = useState("Example Co");
  const [type, setType] = useState("website");
  const [card, setCard] = useState("summary_large_image");

  const tags = [
    ["og:title", title],
    ["og:description", description],
    ["og:url", url],
    ["og:image", image],
    ["og:site_name", siteName],
    ["og:type", type],
  ]
    .filter(([, value]) => value.trim())
    .map(([property, value]) => `<meta property="${property}" content="${escapeAttr(value)}">`)
    .concat(`<meta name="twitter:card" content="${card}">`)
    .join("\n");

  let host = "";
  try {
    host = new URL(url).hostname;
  } catch {
    host = url;
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-4">
        <Field label="Title">
          <input value={title} onChange={(e) => setTitle(e.target.value)} className={inputClass} />
        </Field>
        <Field label="Description">
          <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={2} className={inputClass} />
        </Field>
        <Field label="Page URL">
          <input value={url} onChange={(e) => setUrl(e.target.value)} className={inputClass} />
        </Field>
        <Field label="Image URL" hint="1200×630 px works well on most platforms.">
          <input value={image} onChange={(e) => setImage(e.target.value)} className={inputClass} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Site name">
            <input value={siteName} onChange={(e) => setSiteName(e.target.value)} className={inputClass} />
          </Field>
          <Field label="Type">
            <select value={type} onChange={(e) => setType(e.target.value)} className={inputClass}>
              <option value="website">website</option>
              <option value="article">article</option>
              <option value="product">product</option>
            </select>
          </Field>
          <Field label="Twitter card">
            <select value={card} onChange={(e) => setCard(e.target.value)} className={inputClass}>
              <option value="summary_large_image">large image</option>
              <option value="summary">summary</option>
            </select>
          </Field>
        </div>
      </div>
      <div className="space-y-4">
        <Panel title="Share card preview">
          <div className="overflow-hidden rounded-lg border border-neutral-200 dark:border-neutral-700">
            {image && (
              // eslint-disable-next-line @next/next/no-img-element -- arbitrary user-supplied preview URL
              <img src={image} alt="" className="aspect-[1200/630] w-full bg-neutral-100 object-cover dark:bg-neutral-800" />
            )}
            <div className="space-y-1 p-3">
              <p className="text-xs uppercase text-neutral-500">{host}</p>
              <p className="font-semibold">{title}</p>
              <p className="text-sm text-neutral-600 dark:text-neutral-400">{description}</p>
            </div>
          </div>
          <p className="mt-2 text-xs text-neutral-500">Each platform crops and styles cards differently.</p>
        </Panel>
        <CopyBlock label="Tags for <head>" text={tags} />
      </div>
    </div>
  );
}
