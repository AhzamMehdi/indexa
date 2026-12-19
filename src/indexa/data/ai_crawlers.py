"""robots.txt tokens of crawlers that feed AI search, assistants and model training.

``purpose`` describes what the operator documents the token for:

- ``search``: indexes pages so they can be surfaced or cited in AI search answers.
- ``user``: fetches a page when a person asks an assistant to.
- ``training``: collects content for model training (or controls that use).

Operators change these over time; keep this list sourced from their published
crawler documentation and update it in its own pull request.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AICrawler:
    token: str
    operator: str
    purpose: str  # "search" | "user" | "training"
    note: str = ""


AI_CRAWLERS: tuple[AICrawler, ...] = (
    AICrawler("OAI-SearchBot", "OpenAI", "search", "Surfaces sites in ChatGPT search results."),
    AICrawler("ChatGPT-User", "OpenAI", "user", "Fetches pages for user requests in ChatGPT."),
    AICrawler("GPTBot", "OpenAI", "training", "Collects content for model training."),
    AICrawler("Claude-SearchBot", "Anthropic", "search", "Indexes content to improve Claude's search results."),
    AICrawler("Claude-User", "Anthropic", "user", "Fetches pages when Claude users ask it to."),
    AICrawler("ClaudeBot", "Anthropic", "training", "Collects content for model training."),
    AICrawler("PerplexityBot", "Perplexity", "search", "Indexes sites for Perplexity search results."),
    AICrawler("Perplexity-User", "Perplexity", "user", "Fetches pages for user questions."),
    AICrawler(
        "Google-Extended",
        "Google",
        "training",
        "Controls use of content for Gemini training and grounding; does not affect Google Search.",
    ),
    AICrawler("Applebot-Extended", "Apple", "training", "Controls use of content for Apple's AI model training."),
    AICrawler("CCBot", "Common Crawl", "training", "Builds the open Common Crawl dataset used to train many models."),
    AICrawler("Bytespider", "ByteDance", "training", "Collects content for model training."),
    AICrawler("meta-externalagent", "Meta", "training", "Collects content for AI training and products."),
)

# Search engine crawlers whose indexes also feed AI answers (AI Overviews, Copilot).
SEARCH_CRAWLERS: tuple[AICrawler, ...] = (
    AICrawler("Googlebot", "Google", "search", "Google Search, including AI Overviews."),
    AICrawler("Bingbot", "Microsoft", "search", "Bing search, which also grounds Microsoft Copilot answers."),
)
