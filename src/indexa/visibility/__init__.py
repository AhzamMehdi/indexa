"""AI visibility: how often AI assistants mention and cite a brand (PRD module 02).

Prompts from a prompt pack are sent to AI engines (through the user's own
provider connections), several times each. Every answer is stored as its own
sample; mentions and citations are extracted from the stored answers, and
rates are reported with their uncertainty rather than as a score.

Results describe answers from provider APIs in the measured sample. Consumer
apps (ChatGPT, Claude.ai, Gemini, Perplexity) may answer differently, and no
result describes what a model "knows".
"""

DISCLAIMER = (
    "Measured through provider APIs, so the consumer apps (ChatGPT, Claude.ai, Gemini, Perplexity) may answer "
    "differently. AI answers vary between runs: rates describe this sample only, with 95% intervals showing how "
    "uncertain they are."
)
