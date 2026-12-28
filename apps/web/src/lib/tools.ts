// The tool catalogue. Adding a tool = an entry here + a component in
// src/components/tools/ registered in src/components/tools/index.tsx.

export type CategoryId = "audit" | "crawling" | "ai" | "metadata" | "structured-data" | "performance";

export type Category = { id: CategoryId; name: string; description: string };

export type RunsIn = "live" | "api" | "browser" | "ai" | "fixes";

/** Privacy labels: short for cards, long for the tool page. */
export const RUNS_IN: Record<RunsIn, { short: string; long: string }> = {
  live: {
    short: "Visits the site",
    long: "Your computer fetches the URL you enter, as a search engine would. Results stay on your computer",
  },
  api: { short: "Offline", long: "Checked by Indexa on your computer. Nothing is fetched or sent anywhere" },
  browser: { short: "Offline", long: "Runs in this page. Nothing is sent anywhere" },
  fixes: {
    short: "Uses your AI",
    long: "Your computer visits the site, then sends what it found to the AI provider you've connected, billed to your account with them after you see the cost. Without one, it lists the audit's own recommendations for free. Results stay on your computer",
  },
  ai: {
    short: "Uses your AI",
    long: "Asks the AI providers you've connected, billed to your accounts with them after you see the cost, or lets you paste answers from the AI apps for free. Answers stay on your computer",
  },
};

export type Tool = {
  slug: string;
  name: string;
  summary: string;
  category: CategoryId;
  /** Where the work happens, shown to users as a privacy label: see RUNS_IN. */
  runsIn: RunsIn;
  popular?: boolean;
};

export const CATEGORIES: Category[] = [
  { id: "audit", name: "Site audit", description: "Crawl a site or a single page and see what to fix." },
  { id: "crawling", name: "Crawling & indexing", description: "robots.txt and sitemaps: what crawlers may reach and find." },
  { id: "ai", name: "AI visibility", description: "Whether AI assistants can read your content, and how often they mention and cite you." },
  { id: "metadata", name: "Titles & snippets", description: "How your pages look in search results and when shared." },
  { id: "structured-data", name: "Structured data", description: "JSON-LD that states facts about your pages and brand." },
  { id: "performance", name: "Performance", description: "Core Web Vitals from real users and lab tests." },
];

export const TOOLS: Tool[] = [
  {
    slug: "ai-fixes",
    name: "AI fixes",
    summary: "Turn audit findings into specific fixes for your platform, and draft JSON-LD, llms.txt or a content brief from your own pages.",
    category: "audit",
    runsIn: "fixes",
    popular: true,
  },
  {
    slug: "ai-visibility-tracker",
    name: "AI visibility tracker",
    summary: "Ask ChatGPT, Claude, Gemini and Perplexity your customers' questions and measure how often they mention and cite you.",
    category: "ai",
    runsIn: "ai",
    popular: true,
  },
  {
    slug: "citation-experiments",
    name: "Citation experiments",
    summary: "Change some pages, keep similar ones as controls, and measure whether AI answers cite the changed pages more.",
    category: "ai",
    runsIn: "api",
  },
  {
    slug: "website-audit",
    name: "Website audit",
    summary: "Crawl your site and get every technical, content and AI-readiness issue in one report.",
    category: "audit",
    runsIn: "live",
    popular: true,
  },
  {
    slug: "page-check",
    name: "Single page check",
    summary: "Check one URL's title, description, headings, canonical, structured data and more.",
    category: "audit",
    runsIn: "live",
    popular: true,
  },
  {
    slug: "robots-checker",
    name: "robots.txt checker",
    summary: "Read a site's robots.txt and see which search and AI crawlers it blocks.",
    category: "crawling",
    runsIn: "live",
    popular: true,
  },
  {
    slug: "robots-tester",
    name: "robots.txt tester",
    summary: "Paste robots.txt rules and test whether a URL is allowed for any crawler.",
    category: "crawling",
    runsIn: "api",
  },
  {
    slug: "sitemap-validator",
    name: "Sitemap validator",
    summary: "Find a site's sitemaps, follow sitemap indexes and check they are valid.",
    category: "crawling",
    runsIn: "live",
  },
  {
    slug: "ai-crawler-checker",
    name: "AI crawler access",
    summary: "See whether ChatGPT, Claude, Perplexity, Gemini and other AI crawlers can reach your pages.",
    category: "ai",
    runsIn: "live",
    popular: true,
  },
  {
    slug: "llms-txt-validator",
    name: "llms.txt validator",
    summary: "Check whether a site has an llms.txt and whether it follows the proposed format.",
    category: "ai",
    runsIn: "live",
  },
  {
    slug: "llms-txt-generator",
    name: "llms.txt generator",
    summary: "Write an llms.txt that points language models at your most useful pages.",
    category: "ai",
    runsIn: "browser",
  },
  {
    slug: "ai-robots-generator",
    name: "AI crawler rules generator",
    summary: "Choose which AI crawlers to allow or block and get the robots.txt rules.",
    category: "ai",
    runsIn: "browser",
  },
  {
    slug: "serp-preview",
    name: "Search snippet preview",
    summary: "Preview your title and description as a search result and get the meta tags.",
    category: "metadata",
    runsIn: "browser",
    popular: true,
  },
  {
    slug: "open-graph-generator",
    name: "Open Graph generator",
    summary: "Create Open Graph and Twitter card tags and preview the share card.",
    category: "metadata",
    runsIn: "browser",
  },
  {
    slug: "schema-validator",
    name: "Structured data checker",
    summary: "Check JSON-LD from a URL or pasted code for errors and missing required properties.",
    category: "structured-data",
    runsIn: "live",
    popular: true,
  },
  {
    slug: "schema-generator",
    name: "Structured data generator",
    summary: "Generate Organization, LocalBusiness or FAQ JSON-LD for your site.",
    category: "structured-data",
    runsIn: "browser",
  },
  {
    slug: "core-web-vitals",
    name: "Core Web Vitals",
    summary: "Real-user LCP, INP and CLS plus Lighthouse lab results from PageSpeed Insights.",
    category: "performance",
    runsIn: "live",
  },
];

export function getTool(slug: string): Tool | undefined {
  return TOOLS.find((tool) => tool.slug === slug);
}

export function toolsIn(category: CategoryId): Tool[] {
  return TOOLS.filter((tool) => tool.category === category);
}

export function categoryName(id: CategoryId): string {
  return CATEGORIES.find((c) => c.id === id)?.name ?? id;
}
