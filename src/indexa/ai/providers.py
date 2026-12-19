"""Providers a user can connect, and how each one is authenticated."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    kind: str  # "ai" or "service"
    env_vars: tuple[str, ...]  # checked in order; an environment variable wins over a stored key
    key_url: str  # where to create a key (or install the software)
    note: str
    needs_key: bool = True
    sign_in: str | None = None  # "ant" (Anthropic CLI sign-in) or "openrouter" (browser OAuth)


PROVIDERS: dict[str, Provider] = {
    p.id: p
    for p in (
        Provider(
            "anthropic",
            "Anthropic (Claude)",
            "ai",
            ("ANTHROPIC_API_KEY",),
            "https://platform.claude.com/keys/api-keys",
            "Claude models. Sign in with the Anthropic CLI (ant auth login) or paste an API key. "
            "Usage is billed to your Claude Console organization, not a claude.ai plan.",
            sign_in="ant",
        ),
        Provider(
            "openai",
            "OpenAI",
            "ai",
            ("OPENAI_API_KEY",),
            "https://platform.openai.com/api-keys",
            "GPT models. Usage is billed to your OpenAI API account.",
        ),
        Provider(
            "gemini",
            "Google Gemini",
            "ai",
            ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
            "https://aistudio.google.com/apikey",
            "Gemini models, with a key from Google AI Studio.",
        ),
        Provider(
            "openrouter",
            "OpenRouter",
            "ai",
            ("OPENROUTER_API_KEY",),
            "https://openrouter.ai/settings/keys",
            "One account for models from many companies. Sign in with your browser, or paste a key.",
            sign_in="openrouter",
        ),
        Provider(
            "ollama",
            "Ollama (local models)",
            "ai",
            (),
            "https://ollama.com/download",
            "Models running on your own computer: free and private, no key needed. Start Ollama and Indexa finds it.",
            needs_key=False,
        ),
        Provider(
            "pagespeed",
            "Google PageSpeed Insights",
            "service",
            ("PAGESPEED_API_KEY",),
            "https://developers.google.com/speed/docs/insights/v5/get-started",
            "Powers the Core Web Vitals tool. Without your own key, Google's shared quota is often used up.",
        ),
    )
}


def get_provider(provider_id: str) -> Provider:
    try:
        return PROVIDERS[provider_id]
    except KeyError:
        raise KeyError(f"unknown provider {provider_id!r} (choose from {', '.join(PROVIDERS)})") from None
