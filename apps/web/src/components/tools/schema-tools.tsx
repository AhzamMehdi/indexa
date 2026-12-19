"use client";

import { useCallback, useMemo, useState } from "react";
import { CopyBlock } from "@/components/CopyBlock";
import { UrlForm, rememberUrl, useRun } from "@/components/tools/shared";
import { Badge, ErrorNote, Field, Loading, Panel, buttonClass, inputClass, secondaryButtonClass } from "@/components/ui";
import { api } from "@/lib/api";
import { addRecent } from "@/lib/storage";

type Block = {
  valid: boolean;
  error: string | null;
  types: string[];
  has_context: boolean | null;
  missing_required: { type: string; property: string }[];
  data?: unknown;
};
type SchemaResult = { source: "url" | "pasted"; url: string | null; has_microdata?: boolean; blocks: Block[] };

function SchemaResults({ result }: { result: SchemaResult }) {
  if (result.blocks.length === 0) {
    return (
      <Panel>
        <p className="text-sm">
          No JSON-LD found{result.has_microdata ? " (the page does use microdata, which this tool doesn't check yet)" : ""}.
          Use the structured data generator to create some.
        </p>
      </Panel>
    );
  }
  return (
    <div className="space-y-4">
      {result.blocks.map((block, index) => (
        <Panel
          key={index}
          title={
            <span className="flex flex-wrap items-center gap-2">
              Block {index + 1}
              {block.valid ? (
                block.types.map((type) => <Badge key={type}>{type}</Badge>)
              ) : (
                <Badge tone="error">invalid JSON</Badge>
              )}
            </span>
          }
        >
          {!block.valid && <p className="text-sm text-red-700">{block.error}</p>}
          {block.valid && (
            <ul className="space-y-1 text-sm">
              {block.has_context === false && (
                <li className="text-amber-700">No schema.org @context, so the block isn&apos;t read as schema.org vocabulary.</li>
              )}
              {block.missing_required.map((m) => (
                <li key={`${m.type}.${m.property}`} className="text-amber-700">
                  {m.type} is missing <code>{m.property}</code>, which Google requires for this rich result.
                </li>
              ))}
              {block.has_context !== false && block.missing_required.length === 0 && (
                <li className="text-emerald-700">No errors or missing required properties found.</li>
              )}
            </ul>
          )}
          {block.valid && block.data !== undefined && (
            <details className="mt-3">
              <summary className="cursor-pointer text-sm text-neutral-500">Show JSON</summary>
              <pre className="mt-2 max-h-80 overflow-auto rounded bg-neutral-950 p-3 text-xs text-neutral-100">
                {JSON.stringify(block.data, null, 2)}
              </pre>
            </details>
          )}
        </Panel>
      ))}
      <p className="text-xs text-neutral-500">
        Checks JSON syntax, @context, and the properties Google documents as required for Product, Recipe, Event,
        LocalBusiness, FAQPage, BreadcrumbList and VideoObject rich results. It isn&apos;t a full schema.org validator.
      </p>
    </div>
  );
}

export function SchemaValidator() {
  const [mode, setMode] = useState<"url" | "paste">("url");
  const [code, setCode] = useState("");
  const [state, run] = useRun<SchemaResult>();
  const submitUrl = useCallback(
    (url: string) => {
      rememberUrl(url);
      run(async () => {
        const result = await api<SchemaResult>("/tools/schema", { url });
        addRecent("schema-validator", url);
        return result;
      });
    },
    [run],
  );

  return (
    <div className="space-y-6">
      <div className="flex gap-2" role="tablist">
        {(["url", "paste"] as const).map((m) => (
          <button
            key={m}
            type="button"
            role="tab"
            aria-selected={mode === m}
            onClick={() => setMode(m)}
            className={mode === m ? buttonClass : secondaryButtonClass}
          >
            {m === "url" ? "Check a URL" : "Paste JSON-LD"}
          </button>
        ))}
      </div>
      {mode === "url" ? (
        <UrlForm onSubmit={submitUrl} busy={state.status === "loading"} action="Check structured data" />
      ) : (
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            const json = code.replace(/^\s*<script[^>]*>/i, "").replace(/<\/script>\s*$/i, "");
            run(() => api<SchemaResult>("/tools/schema", { jsonld: json }));
          }}
        >
          <textarea
            value={code}
            onChange={(e) => setCode(e.target.value)}
            rows={10}
            placeholder='{"@context": "https://schema.org", "@type": "Organization", ...}'
            className={`${inputClass} font-mono`}
            aria-label="JSON-LD"
            required
          />
          <button type="submit" className={buttonClass} disabled={state.status === "loading"}>
            Check JSON-LD
          </button>
        </form>
      )}
      {state.status === "loading" && <Loading label="Checking…" />}
      {state.status === "error" && <ErrorNote message={state.error} />}
      {state.status === "done" && <SchemaResults result={state.data} />}
    </div>
  );
}

type SchemaKind = "Organization" | "LocalBusiness" | "FAQPage";

export function SchemaGenerator() {
  const [kind, setKind] = useState<SchemaKind>("Organization");
  const [org, setOrg] = useState({
    name: "Example Co",
    url: "https://example.com/",
    logo: "https://example.com/logo.png",
    description: "",
    email: "",
    telephone: "",
    sameAs: "https://www.linkedin.com/company/example\nhttps://www.instagram.com/example",
    street: "",
    city: "",
    region: "",
    postalCode: "",
    country: "IN",
  });
  const [faq, setFaq] = useState([{ q: "Do you deliver outside Delhi NCR?", a: "Yes, we ship across India." }]);

  const jsonld = useMemo(() => {
    const clean = (o: Record<string, unknown>) =>
      Object.fromEntries(Object.entries(o).filter(([, v]) => v !== "" && !(Array.isArray(v) && v.length === 0)));
    if (kind === "FAQPage") {
      return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        mainEntity: faq
          .filter((item) => item.q.trim() && item.a.trim())
          .map((item) => ({ "@type": "Question", name: item.q.trim(), acceptedAnswer: { "@type": "Answer", text: item.a.trim() } })),
      };
    }
    const address =
      kind === "LocalBusiness"
        ? clean({
            "@type": "PostalAddress",
            streetAddress: org.street,
            addressLocality: org.city,
            addressRegion: org.region,
            postalCode: org.postalCode,
            addressCountry: org.country,
          })
        : "";
    return clean({
      "@context": "https://schema.org",
      "@type": kind,
      name: org.name,
      url: org.url,
      logo: org.logo,
      description: org.description,
      email: org.email,
      telephone: org.telephone,
      sameAs: org.sameAs.split("\n").map((s) => s.trim()).filter(Boolean),
      address,
    });
  }, [kind, org, faq]);

  const output = `<script type="application/ld+json">\n${JSON.stringify(jsonld, null, 2)}\n</script>`;
  const field = (key: keyof typeof org, label: string, hint?: string) => (
    <Field label={label} hint={hint}>
      <input value={org[key]} onChange={(e) => setOrg((o) => ({ ...o, [key]: e.target.value }))} className={inputClass} />
    </Field>
  );

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-4">
        <Field label="Type">
          <select value={kind} onChange={(e) => setKind(e.target.value as SchemaKind)} className={inputClass}>
            <option value="Organization">Organization: your brand or company</option>
            <option value="LocalBusiness">LocalBusiness: a shop, office or service area</option>
            <option value="FAQPage">FAQPage: questions and answers on a page</option>
          </select>
        </Field>
        {kind === "FAQPage" ? (
          <div className="space-y-3">
            {faq.map((item, index) => (
              <div key={index} className="space-y-2 rounded-md border border-neutral-200 p-3 dark:border-neutral-800">
                <input
                  value={item.q}
                  onChange={(e) => setFaq((f) => f.map((x, i) => (i === index ? { ...x, q: e.target.value } : x)))}
                  placeholder="Question"
                  className={inputClass}
                  aria-label="Question"
                />
                <textarea
                  value={item.a}
                  onChange={(e) => setFaq((f) => f.map((x, i) => (i === index ? { ...x, a: e.target.value } : x)))}
                  placeholder="Answer"
                  rows={2}
                  className={inputClass}
                  aria-label="Answer"
                />
                <button type="button" className={secondaryButtonClass} onClick={() => setFaq((f) => f.filter((_, i) => i !== index))}>
                  Remove
                </button>
              </div>
            ))}
            <button type="button" className={secondaryButtonClass} onClick={() => setFaq((f) => [...f, { q: "", a: "" }])}>
              Add question
            </button>
            <p className="text-xs text-neutral-500">Only mark up questions and answers that are visible on the page.</p>
          </div>
        ) : (
          <div className="space-y-3">
            {field("name", "Name")}
            {field("url", "Website URL")}
            {field("logo", "Logo URL")}
            {field("description", "Short description")}
            <div className="grid gap-3 sm:grid-cols-2">
              {field("email", "Email")}
              {field("telephone", "Phone", "International format, e.g. +91 98…")}
            </div>
            <Field label="Official profiles (sameAs)" hint="One URL per line. These links help connect your brand across the web.">
              <textarea
                value={org.sameAs}
                onChange={(e) => setOrg((o) => ({ ...o, sameAs: e.target.value }))}
                rows={3}
                className={`${inputClass} font-mono`}
              />
            </Field>
            {kind === "LocalBusiness" && (
              <div className="grid gap-3 sm:grid-cols-2">
                {field("street", "Street address")}
                {field("city", "City")}
                {field("region", "State / region")}
                {field("postalCode", "PIN / postal code")}
                {field("country", "Country code")}
              </div>
            )}
          </div>
        )}
      </div>
      <div className="space-y-3">
        <CopyBlock label="Paste into your page's HTML" text={output} />
        <p className="text-sm text-neutral-500">
          To check it, paste the result into the structured data checker. Only describe facts that are true and
          shown on your site.
        </p>
      </div>
    </div>
  );
}
