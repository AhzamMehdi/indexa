"""AI skills: one task for an AI model, run on data Indexa has already fetched (V0-019 to V0-021).

A skill is a folder with ``skill.yaml`` (what it needs, what it returns) and
``instructions.md`` (what the model is asked to do). Indexa gathers the inputs
itself (by crawling and auditing a site, or from a saved AI visibility run),
sends them to the person's own AI provider with no tools or web access, and
accepts the reply only if it matches the skill's JSON schema and every
evidence reference points to data that was actually sent.

* :mod:`indexa.skills.spec`: loading and checking skill definitions.
* :mod:`indexa.skills.inputs`: the fetchers that gather a skill's inputs.
* :mod:`indexa.skills.validate`: checking a model's reply (V0-020).
* :mod:`indexa.skills.runner`: prompts, estimates, running and history.
* :mod:`indexa.skills.render`: results as Markdown or text.
"""
