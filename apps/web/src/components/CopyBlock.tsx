"use client";

import { useState } from "react";
import { secondaryButtonClass } from "@/components/ui";

export function CopyBlock({ text, label, filename }: { text: string; label?: string; filename?: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  function download() {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    const link = Object.assign(document.createElement("a"), { href: url, download: filename });
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        {label && <span className="text-sm font-medium">{label}</span>}
        <div className="ml-auto flex gap-2">
          <button type="button" className={secondaryButtonClass} onClick={copy}>
            {copied ? "Copied" : "Copy"}
          </button>
          {filename && (
            <button type="button" className={secondaryButtonClass} onClick={download}>
              Download
            </button>
          )}
        </div>
      </div>
      <pre className="max-h-96 overflow-auto rounded-md bg-neutral-950 p-3 text-xs leading-relaxed text-neutral-100">
        <code>{text}</code>
      </pre>
    </div>
  );
}
