"use client";

import { useReducedMotion } from "motion/react";
import { useSite } from "@/lib/store";
import { SITE_TOKEN } from "@/lib/site";
import { CopyGlyph } from "./vendor/arc/copy-glyph";
import { useCopyFeedback } from "./vendor/arc/use-copy-feedback";

/** An icon on its own, or an icon with words when `label` is given. */
export function CopyButton({ text, label, what }: { text: string; label?: string; what?: string }) {
  const { fill } = useSite();
  const reduced = useReducedMotion() ?? false;
  const { state, copy } = useCopyFeedback(1800);
  const said = state === "copied" ? "Copied" : state === "error" ? "Couldn’t copy" : label;
  return (
    <button
      type="button"
      className="copy"
      data-label={label ? true : undefined}
      onClick={() => void copy(fill(text))}
      aria-label={[label ?? "Copy", what].filter(Boolean).join(": ")}
      title={label ? undefined : "Copy"}
    >
      <CopyGlyph state={state} reduced={reduced} />
      {label && <span>{said}</span>}
      <span className="sr-only" role="status">{state === "idle" ? "" : said ?? (state === "copied" ? "Copied" : "Couldn’t copy")}</span>
    </button>
  );
}

/** Command text with the visitor's site filled in and marked. */
export function CommandText({ cmd }: { cmd: string }) {
  const { site } = useSite();
  return cmd.split(SITE_TOKEN).map((part, i) => (
    <span key={i}>
      {i > 0 && <mark>{site}</mark>}
      {part.split(/(--[\w-]+)/).map((text, j) => (j % 2 ? <span key={j} className="flag">{text}</span> : text))}
    </span>
  ));
}

export function CommandBar({ cmd, large }: { cmd: string; large?: boolean }) {
  return (
    <div className={large ? "bar bar-large" : "bar"}>
      <code>
        <CommandText cmd={cmd} />
      </code>
      <CopyButton text={cmd} label={large ? "Copy" : undefined} what={cmd.replaceAll(SITE_TOKEN, "your site")} />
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
