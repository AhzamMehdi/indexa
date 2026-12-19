// Shapes returned by the indexa API. The audit report follows
// src/indexa/schemas/audit-report.v1.json in the Python package.

export type Severity = "error" | "warning" | "notice";

export type Finding = {
  fingerprint: string;
  rule_id: string;
  severity: Severity;
  category: string;
  title: string;
  message: string;
  url: string | null;
  evidence: Record<string, unknown>;
  recommendation: string;
};

export type CrawlerRow = {
  agent: string;
  operator: string;
  purpose: "search" | "user" | "training" | null;
  note?: string;
  allowed: boolean | null;
  matched_rule: string | null;
  line?: number | null;
};

export type PageSummary = {
  url: string;
  status: number | null;
  redirect_target: string | null;
  blocked_by_robots: boolean;
  in_sitemap: boolean;
  indexable: boolean;
  title: string | null;
  meta_description: string | null;
  h1: string | null;
  canonical: string | null;
  lang: string | null;
  word_count: number | null;
  schema_types: string[];
  inlinks: number;
  error: string | null;
};

export type AuditReport = {
  schema_version: string;
  report_type: "website-audit";
  tool: { name: string; version: string };
  provenance: { started_at: string; duration_ms: number | null; settings: { max_pages: number } };
  site: { site_id: string; host: string; start_url: string };
  summary: {
    pages_crawled: number;
    html_pages: number;
    indexable_pages: number;
    blocked_by_robots: number;
    truncated: boolean;
    findings: { total: number; error: number; warning: number; notice: number };
  };
  robots: { url: string | null; outcome: string | null; status: number | null; search_crawlers: CrawlerRow[]; ai_crawlers: CrawlerRow[] };
  sitemaps: { url: string; source: string; status: number | null; kind: string; url_count: number; error: string | null }[];
  llms_txt: { url: string | null; found: boolean; status: number | null };
  pages: PageSummary[];
  findings: Finding[];
};

export type RobotsGroup = { agents: string[]; rules: { directive: string; line: number }[]; crawl_delay: number | null };

export type RobotsResult = {
  url?: string;
  checked_url: string;
  outcome?: "ok" | "missing" | "unreachable";
  status?: number | null;
  error?: string | null;
  text?: string | null;
  groups: RobotsGroup[];
  sitemaps: string[];
  invalid_lines: number[];
  crawlers: CrawlerRow[];
};
