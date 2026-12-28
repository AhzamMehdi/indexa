import { COMMANDS, commandName } from "@/lib/commands";
import { REPO_URL, SITE_DESCRIPTION, SITE_URL } from "@/lib/site";

export const dynamic = "force-static";

export function GET() {
  const text = `# Indexa

> ${SITE_DESCRIPTION}

## Guides

- [Install](${SITE_URL}/install/): requirements and commands for macOS, Linux and Windows
- [Use in AI coding apps](${SITE_URL}/ai-apps/): link Claude Code, Codex, Cursor or Gemini CLI over MCP
- [Checks](${SITE_URL}/checks/): every audit rule, why it matters and how to fix it
- [Source code](${REPO_URL})

## Commands

${COMMANDS.map((c) => `- [${commandName(c)}](${SITE_URL}/commands/${c.slug}/): ${c.summary}`).join("\n")}
`;
  return new Response(text, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
