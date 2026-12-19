import { SITE_DESCRIPTION, SITE_NAME, SITE_URL } from "@/lib/site";
import { CATEGORIES, toolsIn } from "@/lib/tools";

// llms.txt (https://llmstxt.org/), generated from the tool catalogue so it never drifts.
export function GET() {
  const sections = CATEGORIES.map((category) => {
    const links = toolsIn(category.id).map((tool) => `- [${tool.name}](${SITE_URL}/tools/${tool.slug}): ${tool.summary}`);
    return `## ${category.name}\n\n${links.join("\n")}`;
  });
  const body = [
    `# ${SITE_NAME}`,
    `> ${SITE_DESCRIPTION}`,
    "Every check is a deterministic rule with a stable ID and evidence. Tools that check a live URL fetch it from the server; generators run in the browser. The same engine is available as an open-source command-line tool (AGPL-3.0).",
    ...sections,
    `## Optional\n\n- [About and privacy](${SITE_URL}/about): how URLs are handled and how to self-host`,
  ].join("\n\n");
  return new Response(`${body}\n`, { headers: { "content-type": "text/plain; charset=utf-8" } });
}
