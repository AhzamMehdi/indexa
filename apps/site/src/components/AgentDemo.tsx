"use client";

import { CommandText, CopyButton } from "./Copy";
import { ToolCallCard } from "./vendor/affectui/tool-call-card";

// Real results of these two calls, the first one shortened.
const AUDIT_RESULT = `Website audit of https://example.com/
Pages: 1 crawled, 1 indexable
Findings: 0 errors, 3 warnings, 8 notices

[WARNING] Page has no H1 (headings.h1.missing): 1 found
  Fix: Add one <h1> that states the page's main topic.

[WARNING] Page has no meta description (metadata.description.missing): 1 found
  Fix: Add a <meta name="description"> that summarises the page in one or two sentences.`;

const RULE_RESULT = {
  id: "metadata.description.missing",
  severity: "warning",
  recommendation: 'Add a <meta name="description"> that summarises the page in one or two sentences.',
};

export const ASK = "Use Indexa to audit {site} and fix what it finds in this project.";

export function AgentDemo() {
  return (
    <figure className="agent">
      <div className="agent-ask">
        <p><CommandText cmd={ASK} /></p>
        <CopyButton text={ASK} what="prompt" />
      </div>
      <ToolCallCard
        name="audit_website"
        summary="0 errors, 3 warnings, 8 notices"
        status="success"
        duration={2640}
        args={{ url: "example.com", max_pages: 50 }}
        result={AUDIT_RESULT}
        defaultOpen
      />
      <ToolCallCard
        name="explain_rule"
        summary="Page has no meta description"
        status="success"
        args={{ rule_id: "metadata.description.missing" }}
        result={RULE_RESULT}
      />
      <figcaption>Two of Indexa’s tools, run on example.com. Results shortened.</figcaption>
    </figure>
  );
}
