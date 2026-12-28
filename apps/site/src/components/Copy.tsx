"use client";

import { useEffect, useRef, useState } from "react";
import { useSite } from "@/lib/store";
import { SITE_TOKEN } from "@/lib/site";

export function CopyButton({ text, label = "Copy", what }: { text: string; label?: string; what?: string }) {
  const { fill } = useSite();
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  async function copy() {
    let next: typeof state = "copied";
    try {
      await navigator.clipboard.writeText(fill(text));
    } catch {
      next = "failed";
    }
    setState(next);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), 2000);
  }

  return (
    <button type="button" className="copy" data-state={state} onClick={copy} aria-label={what ? `${label}: ${what}` : undefined}>
      <span aria-live="polite">
        {state === "copied" ? "Copied" : state === "failed" ? "Select it and press Ctrl+C" : label}
      </span>
    </button>
  );
}

/** Command text with the visitor's site filled in and marked. */
export function CommandText({ cmd }: { cmd: string }) {
  const { site } = useSite();
  return cmd.split(SITE_TOKEN).map((part, i) => (
    <span key={i}>
      {i > 0 && <mark>{site}</mark>}
      {part}
    </span>
  ));
}

export function CommandBar({ cmd, large }: { cmd: string; large?: boolean }) {
  return (
    <div className={large ? "bar bar-large" : "bar"}>
      <code>
        <CommandText cmd={cmd} />
      </code>
      <CopyButton text={cmd} what={cmd.replaceAll(SITE_TOKEN, "your site")} />
    </div>
  );
}

/** Several lines copied together. */
export function CodeBlock({ lines, title, wrap }: { lines: string[]; title?: string; wrap?: boolean }) {
  const text = lines.join("\n");
  const code = (
    <pre className={wrap ? "wrap" : undefined} tabIndex={0}>
      <code>
        <CommandText cmd={text} />
      </code>
    </pre>
  );
  if (!title) {
    return (
      <div className="block block-plain">
        {code}
        <CopyButton text={text} what={lines.join(", ")} />
      </div>
    );
  }
  return (
    <div className="block">
      <div className="block-head">
        <span>{title}</span>
        <CopyButton text={text} what={title} />
      </div>
      {code}
    </div>
  );
}
