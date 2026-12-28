"use client";

import type { ComponentType } from "react";
import { AiCrawlerChecker, AiRobotsGenerator, LlmsTxtGenerator, LlmsTxtValidator } from "@/components/tools/ai-tools";
import { PageCheck, WebsiteAudit } from "@/components/tools/audit-tools";
import { RobotsChecker, RobotsTester, SitemapValidator } from "@/components/tools/crawling-tools";
import { OpenGraphGenerator, SerpPreview } from "@/components/tools/metadata-tools";
import { CoreWebVitals } from "@/components/tools/performance-tools";
import { SchemaGenerator, SchemaValidator } from "@/components/tools/schema-tools";
import { CitationExperiments } from "@/components/tools/experiment-tools";
import { AiFixes } from "@/components/tools/skills-tools";
import { AiVisibilityTracker } from "@/components/tools/visibility-tools";

// slug (from src/lib/tools.ts) -> component
const COMPONENTS: Record<string, ComponentType> = {
  "ai-fixes": AiFixes,
  "ai-visibility-tracker": AiVisibilityTracker,
  "citation-experiments": CitationExperiments,
  "website-audit": WebsiteAudit,
  "page-check": PageCheck,
  "robots-checker": RobotsChecker,
  "robots-tester": RobotsTester,
  "sitemap-validator": SitemapValidator,
  "ai-crawler-checker": AiCrawlerChecker,
  "llms-txt-validator": LlmsTxtValidator,
  "llms-txt-generator": LlmsTxtGenerator,
  "ai-robots-generator": AiRobotsGenerator,
  "serp-preview": SerpPreview,
  "open-graph-generator": OpenGraphGenerator,
  "schema-validator": SchemaValidator,
  "schema-generator": SchemaGenerator,
  "core-web-vitals": CoreWebVitals,
};

export function ToolRunner({ slug }: { slug: string }) {
  const Component = COMPONENTS[slug];
  return Component ? <Component /> : <p>This tool isn&apos;t available yet.</p>;
}
