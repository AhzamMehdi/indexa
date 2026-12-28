export const SITE_NAME = "Indexa";
export const SITE_DESCRIPTION =
  "Indexa is an open-source command-line tool that shows how search engines and AI assistants read your website. Copy a command and run it.";

export const REPO_URL = "https://github.com/AhzamMehdi/indexa";

/** Where this site is published. Set NEXT_PUBLIC_SITE_URL when building for a real domain. */
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3100").replace(/\/$/, "");

/** The folder the site lives in, such as "/indexa" on GitHub Pages. Next adds it to its own links; plain ones need it. */
export const BASE_PATH = new URL(SITE_URL).pathname.replace(/\/$/, "");

/** Stands in for the visitor's own site in every command. */
export const SITE_TOKEN = "{site}";
export const EXAMPLE_SITE = "example.com";

export const NAV = [
  { href: "/install/", label: "Install" },
  { href: "/commands/", label: "Commands" },
  { href: "/ai-apps/", label: "AI apps" },
  { href: "/checks/", label: "Checks" },
];
