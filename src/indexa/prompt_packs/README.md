# Prompt packs

The questions Indexa asks AI engines when it measures AI visibility. Each pack is a YAML file; the format is
documented in `src/indexa/visibility/packs.py`, and `indexa visibility packs` lists the ones installed.

Prompt packs are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), separately from
Indexa's code.

## Writing good packs

- Ask the way a person would ask an assistant, not the way they'd type a search query.
- Most prompts should not name the brand: those measure whether the brand comes up at all. Prompts that
  use `{brand}` measure how it's described, and are reported separately.
- Paired languages share an intent ID, so a Hindi answer is compared with the English answer to the same
  question. A translation must ask the same thing, not a looser version of it.
- Translations start as `review: {status: draft}`. Mark a pack `reviewed` only after a fluent speaker has
  checked every prompt for meaning and natural phrasing (Hindi adjectives agree with the noun's gender, for
  example, so "अच्छा" may need to be "अच्छी" for your category).
- Give per-language values where a word differs: `--var city=Pune --var city@hi=पुणे`.
